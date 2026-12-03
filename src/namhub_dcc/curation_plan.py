"""Plan curation tasks from a Landscape RecordSet.

``plan_curation_tasks`` reads the rows of a Landscape and writes a CSV for
``create-curation-tasks``. It creates nothing in Synapse.

For each dataset (a ``DatasetGroup`` value), the plan has:

* one file row for each Landscape row that has a NAMhub file schema, in the
  folder ``<dataset>/<NNN-x> <Schema>``;
* one record row for each fixed record schema, in the folder
  ``<dataset>/records/<kind>_records``.
"""

import csv
import io
import json
import logging

import pandas as pd
import requests

log = logging.getLogger(__name__)

SCHEMA_ORG = "NAMhub"
CSV_COLUMNS = [
    "folder_name", "schema_uri", "record_or_file", "upsert_keys", "task_name",
    "curation_task_name", "instructions", "landscape_id",
]
RECORD_INSTRUCTIONS = "Please complete all required fields."

# Record schemas: the folder each lives in, and its upsert keys.
RECORD_SCHEMAS = {
    "Biospecimen": {"folder": "biospecimen_records", "upsert_keys": ["StudyId", "BiospecimenId"]},
    "Individual": {"folder": "individual_records", "upsert_keys": ["StudyId", "IndividualId"]},
    "Model": {"folder": "model_records", "upsert_keys": ["ModelId"]},
    "Exposure": {"folder": "exposure_records", "upsert_keys": ["StudyId", "BiospecimenId", "ExposureOrder"]},
    "Treatment": {"folder": "treatment_records", "upsert_keys": ["StudyId", "IndividualId", "TherapeuticAgent"]},
    "Diagnosis": {"folder": "diagnosis_records", "upsert_keys": ["StudyId", "IndividualId", "Diagnosis"]},
    "IBDDiagnosis": {"folder": "diagnosis_records", "upsert_keys": ["StudyId", "IndividualId", "Diagnosis"]},
}
# The record schemas that the plan writes a row for.
PLAN_RECORD_SCHEMAS = ["Biospecimen", "Individual", "Model", "Exposure", "Treatment", "Diagnosis"]
RECORDS_FOLDER = "records"
# NAMhub schemas that are neither file schemas nor record schemas.
NON_FILE_SCHEMAS = {
    "Landscape", "Datasets", "Grants", "NAMs", "People", "Publications", "Studies", "NAMPortalDataset",
}

# Landscape rows -> file schemas. Processing levels map to schema levels.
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


def read_landscape(syn, record_set_id):
    """Read a Landscape RecordSet's CSV straight from Synapse, all columns as strings.

    This downloads through a pre-signed URL instead of ``RecordSet.get``.
    The synapseclient file cache can return a stale local copy, for example
    the empty template, which makes existing rows look empty.
    """
    url = syn.restGET(f"/entity/{record_set_id}/file?redirect=false")
    response = requests.get(url, timeout=120)
    response.raise_for_status()
    return pd.read_csv(io.StringIO(response.content.decode("utf-8-sig")), dtype=str).fillna("")


def list_schema_names(syn, organization=SCHEMA_ORG):
    """Return the names of every schema registered under an organization."""
    names, body = [], {"organizationName": organization}
    while True:
        page = syn.restPOST("/schema/list", body=json.dumps(body))
        names += [s["schemaName"] for s in page.get("page", [])]
        if not page.get("nextPageToken"):
            return names
        body["nextPageToken"] = page["nextPageToken"]


def file_schemas(syn):
    """Return the names of the registered NAMhub file schemas."""
    return set(list_schema_names(syn)) - NON_FILE_SCHEMAS - set(RECORD_SCHEMAS)


def landscape_row_schema(assay, level, schemas):
    """File schema for a Landscape row, or None if NAMhub has none yet."""
    if level in ("Auxiliary", "Metadata"):
        return "SupportingFile"
    prefix, suffix = ASSAY_SCHEMA_PREFIX.get(assay), LEVEL_SUFFIX.get(level)
    schema = f"{prefix}{suffix}" if prefix and suffix else None
    return schema if schema in schemas else None


def row_folder_name(landscape_id, schema):
    """``ABC-Alpha-001-a`` + ``Schema`` -> ``001-a Schema``."""
    *_, number, letter = landscape_id.rsplit("-", 2)
    return f"{number}-{letter} {schema}"


def plan_rows(landscape, schemas, datasets=None):
    """Return ``(csv_rows, counts)`` for the datasets in a Landscape DataFrame.

    ``datasets`` is a list of ``DatasetGroup`` names. Default: every one.
    Raise ValueError if a requested dataset has no rows.
    """
    if datasets is None:
        datasets = sorted(d for d in landscape["DatasetGroup"].unique() if d)
    empty = [d for d in datasets if d not in set(landscape["DatasetGroup"])]
    if empty:
        raise ValueError(f"no Landscape rows for dataset(s): {', '.join(empty)}")

    out, counts = [], {"file": 0, "record": 0, "skipped": 0}
    for dataset in datasets:
        rows = landscape[landscape["DatasetGroup"] == dataset].sort_values("LandscapeId")
        for _, row in rows.iterrows():
            landscape_id = row["LandscapeId"]
            schema = landscape_row_schema(row["DatasetAssay"], row["DatasetProcessingLevel"], schemas)
            if schema is None:
                log.warning(
                    "No NAMhub file schema for %s (assay %r, level %r); no row written",
                    landscape_id, row["DatasetAssay"], row["DatasetProcessingLevel"],
                )
                counts["skipped"] += 1
                continue
            folder = row_folder_name(landscape_id, schema)
            out.append({
                "folder_name": f"{dataset}/{folder}",
                "schema_uri": f"{SCHEMA_ORG}-{schema}",
                "record_or_file": "file",
                "upsert_keys": "",
                "task_name": "",
                "curation_task_name": f"{landscape_id}: {schema}",
                "instructions": (
                    f"**Landscape row {landscape_id}:** upload its files to the folder `{folder}`."
                    "\n\nPlease complete all required fields."
                ),
                "landscape_id": landscape_id,
            })
            counts["file"] += 1
        for schema in PLAN_RECORD_SCHEMAS:
            spec = RECORD_SCHEMAS[schema]
            out.append({
                "folder_name": f"{dataset}/{RECORDS_FOLDER}/{spec['folder']}",
                "schema_uri": f"{SCHEMA_ORG}-{schema}",
                "record_or_file": "record",
                "upsert_keys": ";".join(spec["upsert_keys"]),
                "task_name": "",
                "curation_task_name": f"{dataset}: {schema}",
                "instructions": RECORD_INSTRUCTIONS,
                "landscape_id": "",
            })
            counts["record"] += 1
    return out, counts


def write_csv(rows, path):
    """Write the plan as a CSV for ``create-curation-tasks``."""
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(CSV_COLUMNS)
        for row in rows:
            writer.writerow([row[c] for c in CSV_COLUMNS])


def plan_curation_tasks(syn, landscape_record_set_id, out_path, datasets=None):
    """Read the Landscape, write the plan CSV and return the counts."""
    landscape = read_landscape(syn, landscape_record_set_id)
    rows, counts = plan_rows(landscape, file_schemas(syn), datasets)
    write_csv(rows, out_path)
    log.info(
        "%d file row(s), %d record row(s), %d Landscape row(s) skipped. CSV: %s",
        counts["file"], counts["record"], counts["skipped"], out_path,
    )
    return counts
