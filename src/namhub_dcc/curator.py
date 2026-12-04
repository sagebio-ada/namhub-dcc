"""Create NAMHub curator tasks in Synapse.

Three kinds of task:

* **Landscape task** - a RecordSet bound to the newest ``NAMhub-Landscape``
  schema, where a TDC declares the datasets it will upload.
* **Record task** - a RecordSet bound to a record schema (``NAMs``,
  ``Model``, ``Individual``, ``Biospecimen``, ...). There is one set of
  records per TDC, ``<TDC>_<Schema>_RecordSet``, in a shared ``records``
  folder, so every dataset references the same NAMs, models and samples.
* **File task** - a data folder bound to a file schema
  (``SingleCellRNASeqLevel1``, ...), plus an EntityView over its files.

Layout::

    Data/
        records/
            <TDC>_<Schema>_RecordSet     -> record task "<TDC>: <Schema>"  (create_records_tasks)
        <dataset>/
            <NNN-x> <FileSchema>/        -> file task, view "<folder> files" beside it  (create_dataset_tasks)

All functions are safe to re-run: tasks are matched by name within the
project and updated, RecordSets are matched by name within their folder and
keep their existing rows, and views are reused by name.
"""

import io
import json
import logging
import os
import re
import tempfile
from dataclasses import dataclass

import pandas as pd
import requests
from synapseclient import Synapse
from synapseclient.extensions.curator import create_record_based_metadata_task
from synapseclient.extensions.curator.utils import project_id_from_entity_id
from synapseclient.models import EntityView, Folder, RecordSet, ViewTypeMask
from synapseclient.models.curation import CurationTask, FileBasedMetadataTaskProperties

from namhub_dcc.schemas import SCHEMA_ORG, list_schema_names, schema_uri

log = logging.getLogger(__name__)

AUTHORIZATION_MODE = "SOURCE_BENEFACTOR"
DEFAULT_INSTRUCTIONS = "Please complete all required fields."

LANDSCAPE_SCHEMA = "Landscape"
LANDSCAPE_INSTRUCTIONS = "Please complete all required fields in the Landscape."
LANDSCAPE_UPSERT_KEY = "LandscapeId"
LANDSCAPE_COLUMN_ORDER = [
    "LandscapeId", "DatasetName", "DatasetGroup", "DerivedFrom", "DatasetDescription",
    "DatasetAssay", "DatasetSpecies", "DatasetFileFormat", "DatasetCategory",
    "DatasetProcessingLevel", "ContextOfUse", "ApplicableStandards",
    "ExpectedNumberOfSamples", "FileRatio", "FileRatioUnit", "UploadByDate",
    "DataContributionLead", "StudyName", "StudyAim", "Comments",
]

# Record schemas and their upsert keys.
RECORD_SCHEMAS: dict[str, list[str]] = {
    "NAMs": ["NamId"],
    "Model": ["ModelId"],
    "Individual": ["StudyId", "IndividualId"],
    "Biospecimen": ["StudyId", "BiospecimenId"],
    "Exposure": ["StudyId", "BiospecimenId", "ExposureOrder"],
    "Treatment": ["StudyId", "IndividualId", "TherapeuticAgent"],
    "Diagnosis": ["StudyId", "IndividualId", "Diagnosis"],
    "IBDDiagnosis": ["StudyId", "IndividualId", "Diagnosis"],
}
# Record sets every TDC gets by default.
DEFAULT_RECORD_SCHEMAS = ["NAMs", "Model", "Individual", "Biospecimen", "Exposure"]
# NAMhub schemas that are neither file nor record schemas.
NON_FILE_SCHEMAS = {
    "Landscape", "Datasets", "Grants", "People", "Publications", "Studies", "NAMPortalDataset",
}


@dataclass
class TaskResult:
    kind: str
    task_name: str
    task_id: int | None
    schema_uri: str
    target_id: str  # RecordSet ID for record tasks, data folder ID for file tasks
    view_id: str | None = None


def record_set_name(tdc: str, schema: str) -> str:
    return f"{tdc}_{schema}_RecordSet"


# How each record type is referenced, for RecordSet descriptions.
_RECORD_REFERENCE = {
    "NAMs": "add each NAM once and reference it by NamId from the datasets that use it",
    "Model": "add each model once and reference it by ModelId from the datasets and files that use it",
    "Individual": "add each individual once and reference it by IndividualId from the datasets and files that use it",
    "Biospecimen": "add each biospecimen once and reference it by BiospecimenId from the files that use it",
    "Exposure": "each exposure is linked to its biospecimen by BiospecimenId",
}


def record_set_description(tdc: str, schema: str) -> str:
    reference = _RECORD_REFERENCE.get(schema, "add each record once and reference it by ID")
    return f"{schema} records for all datasets in the {tdc} TDC project. Shared by every dataset: {reference}."


def _entity_name(syn: Synapse, entity_id: str) -> str:
    return syn.get(entity_id, downloadFile=False).name


def _parent_id(syn: Synapse, entity_id: str) -> str:
    return syn.get(entity_id, downloadFile=False).parentId


def _existing_task(syn: Synapse, project_id: str, task_name: str) -> dict | None:
    """Return the project's curation task named ``task_name`` (REST JSON), or None.

    Reads ``/curation/task/list`` directly: ``CurationTask.list`` in
    synapseclient 4.13 raises an error on tasks made before ``taskProperties``
    existed (see sagebio-ada/namhub-dcc#6).
    """
    body = {"projectId": project_id}
    while True:
        page = syn.restPOST("/curation/task/list", body=json.dumps(body))
        for task in page.get("page", []):
            if task.get("dataType") == task_name:
                return task
        if not page.get("nextPageToken"):
            return None
        body["nextPageToken"] = page["nextPageToken"]


def _read_rows(syn: Synapse, record_set_id: str, version: int | None = None) -> pd.DataFrame:
    """Read a RecordSet's CSV straight from Synapse.

    Downloads through a pre-signed URL instead of ``RecordSet.get``, because
    synapseclient's file cache can hand back a stale local copy (e.g. the
    empty template the curator helper uploaded), which would make existing
    rows look empty.
    """
    path = f"/entity/{record_set_id}" + (f"/version/{version}" if version else "") + "/file"
    url = syn.restGET(f"{path}?redirect=false")
    response = requests.get(url, timeout=120)
    response.raise_for_status()
    return pd.read_csv(io.StringIO(response.content.decode("utf-8-sig")), dtype=str)


def _upsert_record_set(
    syn: Synapse,
    folder_id: str,
    name: str,
    description: str,
    task_name: str,
    upsert_keys: list[str],
    instructions: str | None,
    uri: str,
    column_order: list[str] | None = None,
    assignee_principal_id: str | None = None,
) -> RecordSet:
    """Create or update a RecordSet + record task, keeping any existing rows.

    ``create_record_based_metadata_task`` always stores an empty template as a
    new RecordSet version, so rows already in the RecordSet are read first and
    written back afterwards (re-ordered to the schema's columns).
    """
    project_id = project_id_from_entity_id(entity_id=folder_id, synapse_client=syn)
    existing_id = syn.findEntityId(name, folder_id)
    existing_rows = _read_rows(syn, existing_id) if existing_id else pd.DataFrame()
    existing_task = _existing_task(syn, project_id, task_name)

    record_set, _ = create_record_based_metadata_task(
        synapse_client=syn,
        folder_id=folder_id,
        record_set_name=name,
        record_set_description=description,
        curation_task_name=task_name,
        upsert_keys=upsert_keys,
        # Keep a task's instructions on re-run unless new ones are given.
        instructions=instructions or (existing_task["instructions"] if existing_task else DEFAULT_INSTRUCTIONS),
        schema_uri=uri,
        authorization_mode=AUTHORIZATION_MODE,
        assignee_principal_id=assignee_principal_id,
        column_order=column_order,
        create_grid=False,
    )

    if not existing_rows.empty:
        columns = _read_rows(syn, record_set.id).columns.tolist()
        dropped = [c for c in existing_rows.columns if c not in columns]
        if dropped:
            log.warning("Dropping columns not in %s from %s: %s", uri, name, dropped)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, f"{name}.csv")
            existing_rows.reindex(columns=columns).to_csv(path, index=False)
            restored = RecordSet(id=record_set.id).get(synapse_client=syn)
            restored.path = path
            restored.store(synapse_client=syn)
        log.info("Kept %d existing row(s) in %s", len(existing_rows), name)
    return record_set


def _task_id(syn: Synapse, folder_id: str, task_name: str) -> int | None:
    project_id = project_id_from_entity_id(entity_id=folder_id, synapse_client=syn)
    task = _existing_task(syn, project_id, task_name)
    return task["taskId"] if task else None


def create_landscape_task(
    folder_id: str,
    tdc: str,
    program: str,
    record_set_name: str | None = None,
    task_name: str | None = None,
    instructions: str | None = None,
    schema_version: str | None = None,
    assignee_principal_id: str | None = None,
    *,
    synapse_client: Synapse,
) -> TaskResult:
    """Create (or update) a TDC's Landscape RecordSet and task.

    Uses the newest registered ``NAMhub-Landscape`` schema unless
    ``schema_version`` is given. Names follow the TAMU convention:
    RecordSet ``Data Landscape - <program> - <tdc>``, task
    ``Complete Data Landscape - <program> - <tdc>``. Rows are keyed on
    ``LandscapeId`` (``<TDC>-<Program>-<NNN>-<letter>``).
    """
    syn = synapse_client
    uri = schema_uri(LANDSCAPE_SCHEMA, schema_version)
    name = record_set_name or f"Data Landscape - {program} - {tdc}"
    task_name = task_name or f"Complete {name}"
    rs = _upsert_record_set(
        syn, folder_id, name, task_name, task_name, [LANDSCAPE_UPSERT_KEY],
        instructions or LANDSCAPE_INSTRUCTIONS, uri, LANDSCAPE_COLUMN_ORDER, assignee_principal_id,
    )
    return TaskResult("landscape", task_name, _task_id(syn, folder_id, task_name), uri, rs.id)


def create_record_task(
    folder_id: str,
    schema: str,
    tdc: str,
    task_name: str | None = None,
    instructions: str | None = None,
    upsert_keys: list[str] | None = None,
    schema_version: str | None = None,
    assignee_principal_id: str | None = None,
    *,
    synapse_client: Synapse,
) -> TaskResult:
    """Create (or update) a TDC's ``<tdc>_<schema>_RecordSet`` in ``folder_id`` and its task.

    The task is named ``<tdc>: <schema>`` by default.
    """
    syn = synapse_client
    if upsert_keys is None:
        if schema not in RECORD_SCHEMAS:
            raise ValueError(f"No default upsert keys for {schema!r}; pass upsert_keys.")
        upsert_keys = RECORD_SCHEMAS[schema]
    uri = schema_uri(schema, schema_version)
    task_name = task_name or f"{tdc}: {schema}"
    rs = _upsert_record_set(
        syn, folder_id, record_set_name(tdc, schema), record_set_description(tdc, schema),
        task_name, upsert_keys, instructions, uri, None, assignee_principal_id,
    )
    return TaskResult("record", task_name, _task_id(syn, folder_id, task_name), uri, rs.id)


def plan_records_tasks(
    records_folder_id: str, tdc: str, schemas: list[str] | None = None, *, synapse_client: Synapse
) -> list[dict]:
    """The record sets a TDC's shared records folder needs.

    ``schemas`` defaults to ``DEFAULT_RECORD_SCHEMAS`` plus any other
    ``<tdc>_<Schema>_RecordSet`` already in the folder.
    """
    syn = synapse_client
    schemas = list(schemas or DEFAULT_RECORD_SCHEMAS)
    existing = {c["name"]: c["id"] for c in syn.getChildren(records_folder_id, includeTypes=["recordset"])}
    prefix, suffix = f"{tdc}_", "_RecordSet"
    for name in existing:
        schema = name[len(prefix):-len(suffix)] if name.startswith(prefix) and name.endswith(suffix) else None
        if schema and schema not in schemas:
            schemas.append(schema)
    return [{"schema": s, "record_set_name": record_set_name(tdc, s),
             "record_set_id": existing.get(record_set_name(tdc, s))} for s in schemas]


def create_records_tasks(
    records_folder_id: str,
    tdc: str,
    schemas: list[str] | None = None,
    schema_version: str | None = None,
    assignee_principal_id: str | None = None,
    *,
    synapse_client: Synapse,
) -> list[TaskResult]:
    """Create or update every record set and task in a TDC's shared records folder."""
    return [
        create_record_task(records_folder_id, item["schema"], tdc, schema_version=schema_version,
                           assignee_principal_id=assignee_principal_id, synapse_client=synapse_client)
        for item in plan_records_tasks(records_folder_id, tdc, schemas, synapse_client=synapse_client)
    ]


def _schema_columns(syn: Synapse, folder: Folder):
    # Private helper in synapseclient: builds view columns from a JSON schema.
    from synapseclient.extensions.curator.file_based_metadata_task import (
        _create_columns_from_json_schema,
    )
    from synapseclient.models import JSONSchema

    info = folder.get_schema(synapse_client=syn).json_schema_version_info
    body = JSONSchema(info.schema_name, info.organization_name).get_body(
        version=info.semantic_version, synapse_client=syn
    )
    return _create_columns_from_json_schema(body)


# Landscape rows -> file schemas. Processing levels map to schema levels;
# Auxiliary and Metadata rows go to SupportingFile.
ASSAY_SCHEMA_PREFIX = {
    "single-cell RNA-seq": "SingleCellRNASeq",
    "single-nucleus RNA-seq": "SingleCellRNASeq",
    "single cell ATAC-seq": "SingleCellATACSeq",
    "single-nucleus ATAC-seq": "SingleCellATACSeq",
    "RNA-seq": "BulkRNASeq",
    "ATAC-seq": "BulkATACSeq",
}
LEVEL_SUFFIX = {"Level 1": "Level1", "Level 2": "Level2", "Level 3": "Level3and4", "Level 4": "Level3and4"}
LANDSCAPE_ID_ANNOTATION = "LandscapeId"
_ROW_FOLDER = re.compile(r"^(?:(?P<row>\S+) )?(?P<schema>[A-Za-z0-9]+)$")


def landscape_row_schema(assay: str, level: str, file_schemas: set) -> str | None:
    """File schema for a Landscape row, or None if NAMhub has none yet."""
    if level in ("Auxiliary", "Metadata"):
        return "SupportingFile"
    prefix, suffix = ASSAY_SCHEMA_PREFIX.get(assay), LEVEL_SUFFIX.get(level)
    schema = f"{prefix}{suffix}" if prefix and suffix else None
    return schema if schema in file_schemas else None


def row_folder_name(landscape_id: str, schema: str) -> str:
    """``EXAMPLE-LeukemiaOnChip-001-a`` + schema -> ``001-a <schema>``."""
    *_, number, letter = landscape_id.rsplit("-", 2)
    return f"{number}-{letter} {schema}"


def _file_schemas() -> set:
    return set(list_schema_names(SCHEMA_ORG)) - NON_FILE_SCHEMAS - set(RECORD_SCHEMAS)


def _folder_landscape_id(syn: Synapse, folder: Folder, dataset: str) -> str | None:
    """The Landscape row a data folder holds: its annotation, else its name."""
    value = syn.get_annotations(folder.id).get(LANDSCAPE_ID_ANNOTATION)
    if value:
        return value[0]
    match = _ROW_FOLDER.match(folder.name)
    row = match and match.group("row")
    if row and "-" in row:
        number, letter = row.split("-", 1)
        if dataset.endswith(f"-{number}"):
            return f"{dataset}-{letter}"
    return None


def create_file_task(
    folder_id: str,
    schema: str | None = None,
    task_name: str | None = None,
    instructions: str | None = None,
    schema_version: str | None = None,
    view_in_folder: bool = False,
    assignee_principal_id: str | None = None,
    landscape_id: str | None = None,
    *,
    synapse_client: Synapse,
) -> TaskResult:
    """Bind a file schema to a data folder and create its view and task.

    Data folders are named ``<row> <schema>`` after the Landscape row they
    hold (e.g. ``001-a SingleCellRNASeqLevel1``), or just ``<schema>``.
    ``schema`` defaults to the schema in the folder's name. The Landscape row
    comes from ``landscape_id``, the folder's ``LandscapeId`` annotation, or
    the folder name, and is written to the annotation.

    The view ``<folder name> files`` goes beside the data folder, as in the
    template, unless ``view_in_folder`` is set. The task is named
    ``<LandscapeId>: <schema>``, or ``<dataset folder>: <schema>`` when the
    folder isn't tied to a Landscape row.
    """
    syn = synapse_client
    folder = Folder(id=folder_id).get(synapse_client=syn)
    match = _ROW_FOLDER.match(folder.name)
    schema = schema or (match.group("schema") if match else folder.name)
    uri = schema_uri(schema, schema_version)
    folder.bind_schema(json_schema_uri=uri, synapse_client=syn)

    dataset = _entity_name(syn, folder.parent_id)
    landscape_id = landscape_id or _folder_landscape_id(syn, folder, dataset)
    if landscape_id:
        annotations = syn.get_annotations(folder_id)
        if annotations.get(LANDSCAPE_ID_ANNOTATION) != [landscape_id]:
            annotations[LANDSCAPE_ID_ANNOTATION] = [landscape_id]
            syn.set_annotations(annotations)

    view_parent = folder_id if view_in_folder else folder.parent_id
    view_name = f"{folder.name} files"
    view_id = syn.findEntityId(view_name, view_parent)
    if view_id is None:
        view_id = EntityView(
            name=view_name,
            parent_id=view_parent,
            scope_ids=[folder_id],
            view_type_mask=ViewTypeMask.FILE,
            columns=_schema_columns(syn, folder),
        ).store(synapse_client=syn).id
        log.info("Created view %r (%s)", view_name, view_id)

    project_id = project_id_from_entity_id(entity_id=folder_id, synapse_client=syn)
    task_name = task_name or f"{landscape_id or dataset}: {schema}"
    existing = _existing_task(syn, project_id, task_name)
    if not instructions and not existing:
        instructions = DEFAULT_INSTRUCTIONS
        if landscape_id:
            instructions = (f"**Landscape row {landscape_id}:** upload its files to the "
                            f"folder `{folder.name}`.\n\n{instructions}")
    task = CurationTask(
        data_type=task_name,
        project_id=project_id,
        instructions=instructions or existing["instructions"],
        assignee_principal_id=assignee_principal_id,
        task_properties=FileBasedMetadataTaskProperties(
            upload_folder_id=folder_id,
            file_view_id=view_id,
            suggested_authorization_mode=AUTHORIZATION_MODE,
        ),
    ).store(synapse_client=syn)
    return TaskResult("file", task_name, task.task_id, uri, folder_id, view_id)


def plan_row_folders(
    dataset_folder_id: str, landscape_record_set_id: str, *, synapse_client: Synapse
) -> list[dict]:
    """Data folders a dataset folder needs, one per Landscape row.

    The dataset folder is named by the rows' ``DatasetGroup``. Each row gets a
    folder ``<NNN-x> <Schema>`` for the file schema matching its assay and
    processing level. Rows with no NAMhub file schema yet are reported with
    ``schema`` None.
    """
    syn = synapse_client
    dataset = _entity_name(syn, dataset_folder_id)
    rows = _read_rows(syn, landscape_record_set_id)
    rows = rows[rows["DatasetGroup"] == dataset]
    file_schemas = _file_schemas()
    existing = {c["name"]: c["id"] for c in syn.getChildren(dataset_folder_id, includeTypes=["folder"])}
    plan = []
    for _, row in rows.sort_values("LandscapeId").iterrows():
        schema = landscape_row_schema(row["DatasetAssay"], row["DatasetProcessingLevel"], file_schemas)
        name = row_folder_name(row["LandscapeId"], schema) if schema else None
        plan.append({"landscape_id": row["LandscapeId"], "schema": schema, "folder_name": name,
                     "folder_id": existing.get(name), "assay": row["DatasetAssay"],
                     "level": row["DatasetProcessingLevel"], "format": row["DatasetFileFormat"]})
    return plan


def create_row_folders(
    dataset_folder_id: str, landscape_record_set_id: str, *, synapse_client: Synapse
) -> list[dict]:
    """Create the missing ``<NNN-x> <Schema>`` folders for a dataset's Landscape rows."""
    syn = synapse_client
    plan = plan_row_folders(dataset_folder_id, landscape_record_set_id, synapse_client=syn)
    for item in plan:
        if item["schema"] is None:
            log.warning("No NAMhub file schema for %s (%s, %s); no folder created",
                        item["landscape_id"], item["assay"], item["level"])
            continue
        if item["folder_id"] is None:
            item["folder_id"] = Folder(name=item["folder_name"], parent_id=dataset_folder_id).store(
                synapse_client=syn).id
            log.info("Created folder %r (%s)", item["folder_name"], item["folder_id"])
        annotations = syn.get_annotations(item["folder_id"])
        annotations[LANDSCAPE_ID_ANNOTATION] = [item["landscape_id"]]
        syn.set_annotations(annotations)
    return plan


def plan_dataset_tasks(dataset_folder_id: str, *, synapse_client: Synapse) -> list[dict]:
    """The file tasks a dataset folder needs: one per child folder named
    ``<schema>`` or ``<row> <schema>`` for a NAMhub file schema.

    Record tasks are per TDC, not per dataset; see ``create_records_tasks``.
    """
    file_schemas = _file_schemas()
    plan = []
    for child in synapse_client.getChildren(dataset_folder_id, includeTypes=["folder"]):
        match = _ROW_FOLDER.match(child["name"])
        if match and match.group("schema") in file_schemas:
            plan.append({"kind": "file", "schema": match.group("schema"), "folder_id": child["id"]})
    return plan


def create_dataset_tasks(
    dataset_folder_id: str,
    schema_version: str | None = None,
    assignee_principal_id: str | None = None,
    landscape_record_set_id: str | None = None,
    *,
    synapse_client: Synapse,
) -> list[TaskResult]:
    """Create or update every file task for one dataset folder.

    With ``landscape_record_set_id``, first creates a data folder for each of
    the dataset's Landscape rows (see ``create_row_folders``).
    """
    if landscape_record_set_id:
        create_row_folders(dataset_folder_id, landscape_record_set_id, synapse_client=synapse_client)
    return [
        create_file_task(item["folder_id"], item["schema"], schema_version=schema_version,
                         assignee_principal_id=assignee_principal_id, synapse_client=synapse_client)
        for item in plan_dataset_tasks(dataset_folder_id, synapse_client=synapse_client)
    ]
