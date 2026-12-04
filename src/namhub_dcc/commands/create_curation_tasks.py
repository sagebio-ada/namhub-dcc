"""Create folders and Curator curation tasks in a Synapse project from a CSV.

Each CSV row names a folder, a registered JSON schema, and the task type:

- ``record``: a RecordSet bound to the schema, a CurationTask and a Grid.
- ``file``: the schema is bound to the folder, plus a file view of the
  folder, a CurationTask and a wiki that shows the view.

The folder name can be a path with ``/`` between folder names. The command
creates each folder on the path that does not exist.

If the CurationTask already exists, the command updates it and keeps its
instructions and authorization mode. It does not change an existing
RecordSet, its rows or its upsert keys.
"""

import argparse
import csv
import json
import logging
import sys
from collections import Counter

from synapseclient.extensions.curator import (
    create_file_based_metadata_task,
    create_record_based_metadata_task,
)
from synapseclient.models import Folder
from synapseclient.models.curation import CurationTask, RecordBasedMetadataTaskProperties

from namhub_dcc.auth import login

log = logging.getLogger(__name__)

COMMAND_NAME = "create-curation-tasks"
REQUIRED_COLUMNS = ("folder_name", "schema_uri", "record_or_file")
TASK_TYPES = ("record", "file")
DESCRIPTION_LIMIT = 1000  # maximum length of a Synapse entity description
AUTHORIZATION_MODE = "SOURCE_BENEFACTOR"
LANDSCAPE_ID_ANNOTATION = "LandscapeId"


def add_parser(subparsers):
    parser = subparsers.add_parser(
        COMMAND_NAME,
        help="Create folders and curation tasks in a Synapse project from a CSV.",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--project-id",
        required=True,
        help="Synapse ID of the project that holds the curation tasks.",
    )
    parser.add_argument(
        "--csv",
        required=True,
        help="CSV with the columns folder_name (a name or a path with '/'), "
        "schema_uri and record_or_file, plus upsert_keys (required for record "
        "rows; names separated by ';'). Optional columns: task_name, "
        "curation_task_name, instructions and landscape_id.",
    )
    parser.add_argument(
        "--parent-id",
        default=None,
        help="Synapse ID of the container for the folders. It must be in the "
        "project. Default: the project.",
    )
    parser.add_argument(
        "--auth-token",
        default=None,
        help="Synapse personal access token. If omitted, falls back to the "
        "SYNAPSE_AUTH_TOKEN environment variable or cached credentials.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Check the CSV and the schemas, and print what would be created "
        "or updated, without changing anything.",
    )
    parser.set_defaults(func=run)
    return parser


def entity_prefix(schema_uri):
    """Return ``<organization>_<name>`` for a URI such as ``NAMhub-Biospecimen-4.0.0``.

    The version is optional: ``NAMhub-Biospecimen`` also gives
    ``NAMhub_Biospecimen``.

    It is the start of the RecordSet, file view and CurationTask names when a
    row has no ``task_name``.
    """
    parts = schema_uri.split("-")
    if len(parts) not in (2, 3) or not all(parts):
        raise ValueError(
            f"schema_uri {schema_uri!r} is not <organization>-<name>[-<version>]"
        )
    return f"{parts[0]}_{parts[1]}"


def read_rows(path):
    """Read and check the CSV. Return a list of row dicts, or raise ValueError."""
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        missing = [c for c in REQUIRED_COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"CSV is missing the column(s): {', '.join(missing)}")
        rows = []
        for line, raw in enumerate(reader, start=2):
            row = {k: (v or "").strip() for k, v in raw.items() if k}
            row["record_or_file"] = row["record_or_file"].lower()
            row["upsert_keys"] = [k.strip() for k in row.get("upsert_keys", "").split(";") if k.strip()]
            if not row["folder_name"] or not row["schema_uri"]:
                raise ValueError(f"line {line}: folder_name and schema_uri must have a value")
            if row["record_or_file"] not in TASK_TYPES:
                raise ValueError(f"line {line}: record_or_file must be 'record' or 'file'")
            if row["record_or_file"] == "record" and not row["upsert_keys"]:
                raise ValueError(f"line {line}: a record row needs upsert_keys")
            segments = [part.strip() for part in row["folder_name"].split("/")]
            if not all(segments):
                raise ValueError(f"line {line}: folder_name {row['folder_name']!r} has an empty folder name")
            row["folder_path"] = segments
            row["folder_name"] = "/".join(segments)
            try:
                row["prefix"] = row.get("task_name") or entity_prefix(row["schema_uri"])
            except ValueError as error:
                raise ValueError(f"line {line}: {error}") from None
            row["full_task_name"] = row.get("curation_task_name") or f"{row['prefix']}_CurationTask"
            row["record_set_name"] = f"{row['prefix']}_RecordSet"
            # A file row uses its whole folder. Record rows can share a folder if their RecordSets differ.
            row["target"] = row["folder_name"]
            if row["record_or_file"] == "record":
                row["target"] += f"/{row['record_set_name']}"
            rows.append(row)
    for column, label in (
        ("target", "file folder or RecordSet"),
        ("full_task_name", "task name (set task_name or curation_task_name on those rows)"),
    ):
        repeated = sorted(v for v, n in Counter(r[column] for r in rows).items() if n > 1)
        if repeated:
            raise ValueError(f"repeated {label}: {', '.join(repeated)}")
    return rows


def existing_tasks(syn, project_id):
    """Return the curation tasks in the project as a dict of task name -> REST JSON.

    This reads the REST response directly, because ``CurationTask.list`` in
    synapseclient 4.13 raises an error on tasks made before ``taskProperties``.
    """
    tasks, body = {}, {"projectId": project_id}
    while True:
        response = syn.restPOST("/curation/task/list", body=json.dumps(body))
        for task in response.get("page", []):
            tasks[task["dataType"]] = task
        if not response.get("nextPageToken"):
            return tasks
        body["nextPageToken"] = response["nextPageToken"]


def find_child(syn, folders, name, parent_id):
    """Return the ID of ``name`` under ``parent_id``, or None.

    ``folders`` holds the answers already found, keyed by (parent ID, name),
    so rows that share folders do not look them up again.
    """
    key = (parent_id, name)
    if key not in folders:
        folders[key] = syn.findEntityId(name, parent_id)
    return folders[key]


def ensure_folder(syn, folders, parent_id, path):
    """Return the ID of the folder at ``path``. Create each folder that is missing."""
    current = parent_id
    for name in path:
        found = find_child(syn, folders, name, current)
        if found is None:
            found = Folder(name=name, parent_id=current).store(synapse_client=syn).id
            folders[(current, name)] = found
            log.info("created folder %r (%s)", name, found)
        current = found
    return current


def dry_run_row(syn, folders, row, parent_id, task):
    """Log what a row would do, without changing anything."""
    kind = row["record_or_file"]
    current = parent_id
    states = []
    for name in row["folder_path"]:
        found = find_child(syn, folders, name, current) if current else None
        states.append(f"{name} ({found or 'new'})")
        current = found
    action = "update" if task else "create"
    message = f"{row['folder_name']}: would {action} {kind} task {row['full_task_name']!r}; folders: {' / '.join(states)}"
    if kind == "record":
        if current is None:
            message += "; RecordSet: new (folder is new)"
        else:
            exists = syn.findEntityId(row["record_set_name"], current)
            message += f"; RecordSet: {'exists, kept' if exists else 'new'}"
        message += f"; keys={row['upsert_keys']}"
    log.info("%s", message)


def run(args):
    try:
        rows = read_rows(args.csv)
    except (OSError, ValueError) as error:
        sys.exit(f"CSV error: {error}")

    syn = login(args.auth_token)
    parent_id = args.parent_id or args.project_id

    # Check every schema before anything is created.
    descriptions = {}
    for uri in sorted({r["schema_uri"] for r in rows}):
        try:
            schema = syn.restGET(f"/schema/type/registered/{uri}")
        except Exception as error:  # noqa: BLE001 - report every unknown schema the same way
            sys.exit(f"Schema {uri} is not registered: {error}")
        descriptions[uri] = schema.get("description") or ""

    tasks = existing_tasks(syn, args.project_id)
    folders = {}

    for row in rows:
        uri, kind, prefix = row["schema_uri"], row["record_or_file"], row["prefix"]
        task_name = row["full_task_name"]
        task = tasks.get(task_name)
        if args.dry_run:
            dry_run_row(syn, folders, row, parent_id, task)
            continue
        folder_id = ensure_folder(syn, folders, parent_id, row["folder_path"])
        if row.get("landscape_id"):
            annotations = syn.get_annotations(folder_id)
            if annotations.get(LANDSCAPE_ID_ANNOTATION) != [row["landscape_id"]]:
                annotations[LANDSCAPE_ID_ANNOTATION] = [row["landscape_id"]]
                syn.set_annotations(annotations)

        # An existing task keeps its instructions and its authorization mode.
        # A change of authorization mode resets the task's grid session.
        if task:
            instructions = task["instructions"]
            mode = task.get("taskProperties", {}).get("suggestedAuthorizationMode")
        else:
            instructions = row.get("instructions") or f"{descriptions[uri]} Schema: {uri}.".lstrip()
            mode = AUTHORIZATION_MODE
        status = "updated" if task else "created"
        if kind == "record":
            record_set_name = row["record_set_name"]
            record_set_id = syn.findEntityId(record_set_name, folder_id)
            if record_set_id is None:
                record_set, task_obj, *_ = create_record_based_metadata_task(
                    synapse_client=syn,
                    project_id=args.project_id,
                    folder_id=folder_id,
                    record_set_name=record_set_name,
                    record_set_description=(descriptions[uri] or uri)[:DESCRIPTION_LIMIT],
                    curation_task_name=task_name,
                    upsert_keys=row["upsert_keys"],
                    instructions=instructions,
                    schema_uri=uri,
                    bind_schema_to_record_set=True,
                    authorization_mode=mode,
                )
                record_set_id, task_id = record_set.id, task_obj.task_id
            else:
                # create_record_based_metadata_task would overwrite the RecordSet
                # with an empty template, so store the task directly.
                task_obj = CurationTask(
                    data_type=task_name,
                    project_id=args.project_id,
                    instructions=instructions,
                    task_properties=RecordBasedMetadataTaskProperties(
                        record_set_id=record_set_id,
                        suggested_authorization_mode=mode,
                    ),
                ).store(synapse_client=syn)
                task_id = task_obj.task_id
                log.info(
                    "%s: kept existing RecordSet %s and its upsert keys",
                    row["folder_name"], record_set_id,
                )
            log.info(
                "%s: task %s: folder=%s recordset=%s task=%s",
                row["folder_name"], status, folder_id, record_set_id, task_id,
            )
        else:
            view_id, task_id = create_file_based_metadata_task(
                synapse_client=syn,
                folder_id=folder_id,
                curation_task_name=task_name,
                instructions=instructions,
                attach_wiki=True,
                entity_view_name=f"{prefix}_FileView",
                schema_uri=uri,
                authorization_mode=mode,
            )
            log.info(
                "%s: task %s: folder=%s fileview=%s task=%s",
                row["folder_name"], status, folder_id, view_id, task_id,
            )
