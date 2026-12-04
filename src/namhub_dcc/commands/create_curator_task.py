"""Create NAMHub curator tasks: a TDC's Landscape task, the TDC's shared
record sets and tasks (NAMs, Model, Individual, Biospecimen, Exposure, ...),
file tasks for schema-bound data folders, or every file task for a dataset
folder at once.

Schemas are the newest registered NAMhub versions unless --schema-version is
given. Re-running updates existing tasks (matched by name) and keeps any rows
already in a RecordSet.
"""

import logging

from namhub_dcc.auth import login
from namhub_dcc.curator import (
    DEFAULT_RECORD_SCHEMAS,
    RECORD_SCHEMAS,
    create_dataset_tasks,
    create_file_task,
    create_landscape_task,
    create_record_task,
    create_records_tasks,
    plan_dataset_tasks,
    plan_records_tasks,
    plan_row_folders,
)

log = logging.getLogger(__name__)

COMMAND_NAME = "create-curator-task"


def _common(parser, folder_help, task_options=True):
    parser.add_argument("--folder-id", required=True, help=folder_help)
    if task_options:
        parser.add_argument("--task-name", default=None, help="Name for the CurationTask "
                            "(unique per project; an existing task with this name is updated).")
        parser.add_argument("--instructions", default=None, help="Instructions shown to the "
                            "curator. On re-run, an existing task keeps its instructions unless this is given.")
    parser.add_argument("--schema-version", default=None,
                        help="Schema version to bind, e.g. 4.1.0. Default: newest registered version.")
    parser.add_argument("--assignee", default=None,
                        help="Synapse user or team ID to assign the task(s) to.")
    parser.add_argument("--auth-token", default=None, help="Synapse personal access token. "
                        "Falls back to SYNAPSE_AUTH_TOKEN or ~/.synapseConfig.")


def add_parser(subparsers):
    parser = subparsers.add_parser(
        COMMAND_NAME, help="Create NAMHub curator tasks (landscape, records, record, file, dataset).",
        description=__doc__,
    )
    kinds = parser.add_subparsers(dest="kind", required=True)

    p = kinds.add_parser("landscape", help="Create a TDC's Landscape RecordSet and task.")
    _common(p, "Synapse ID of the folder to create the Landscape RecordSet in.")
    p.add_argument("--tdc", required=True, help="TDC code used in names and LandscapeIds, e.g. TAMU.")
    p.add_argument("--program", required=True, help="Program name, e.g. ChemicalToxicology.")
    p.add_argument("--record-set-name", default=None,
                   help="Default: 'Data Landscape - <program> - <tdc>'.")
    p.set_defaults(func=run_landscape)

    p = kinds.add_parser("records", help="Create a TDC's shared record sets and tasks in one folder.")
    _common(p, "Synapse ID of the TDC's shared records folder, e.g. Data/records.", task_options=False)
    p.add_argument("--tdc", required=True, help="TDC code, used in names: <TDC>_<Schema>_RecordSet.")
    p.add_argument("--schema", action="append", default=None, dest="schemas",
                   help=f"Record schema (repeatable). Default: {', '.join(DEFAULT_RECORD_SCHEMAS)}, "
                   "plus any other <TDC>_<Schema>_RecordSet already in the folder.")
    p.add_argument("--dry-run", action="store_true", help="List the record sets without creating them.")
    p.set_defaults(func=run_records)

    p = kinds.add_parser("record", help="Create one of a TDC's record sets (Biospecimen, ...) and its task.")
    _common(p, "Synapse ID of the folder to create the RecordSet in, e.g. Data/records.")
    p.add_argument("--tdc", required=True, help="TDC code, used in names: <TDC>_<Schema>_RecordSet.")
    p.add_argument("--schema", required=True,
                   help=f"Record schema name, e.g. {', '.join(RECORD_SCHEMAS)}.")
    p.add_argument("--upsert-key", action="append", default=None, dest="upsert_keys",
                   help="Upsert key column (repeatable). Default: the schema's standard keys.")
    p.set_defaults(func=run_record)

    p = kinds.add_parser("file", help="Bind a file schema to a data folder and create its view and task.")
    _common(p, "Synapse ID of the data folder to bind the file schema to.")
    p.add_argument("--schema", default=None,
                   help="File schema name, e.g. SingleCellRNASeqLevel1. Default: the folder's name.")
    p.add_argument("--view-in-folder", action="store_true",
                   help="Put the view inside the data folder instead of beside it.")
    p.set_defaults(func=run_file)

    p = kinds.add_parser("dataset", help="Create every file task for a dataset folder.")
    _common(p, "Synapse ID of the dataset folder to build every file task for.", task_options=False)
    p.add_argument("--landscape", default=None, metavar="RECORD_SET_ID",
                   help="Landscape RecordSet. First creates a data folder '<NNN-x> <Schema>' for "
                   "each of the dataset's Landscape rows (matched on DatasetGroup = the folder's name).")
    p.add_argument("--dry-run", action="store_true", help="List the folders and tasks without creating them.")
    p.set_defaults(func=run_dataset)
    return parser


def _report(result):
    log.info("%s task %r (%s) -> %s on %s%s", result.kind, result.task_name, result.task_id,
             result.schema_uri, result.target_id,
             f", view {result.view_id}" if result.view_id else "")


def run_landscape(args):
    syn = login(args.auth_token)
    _report(create_landscape_task(
        args.folder_id, args.tdc, args.program, args.record_set_name, args.task_name,
        args.instructions, args.schema_version, args.assignee, synapse_client=syn,
    ))


def run_records(args):
    syn = login(args.auth_token)
    if args.dry_run:
        for item in plan_records_tasks(args.folder_id, args.tdc, args.schemas, synapse_client=syn):
            log.info("[dry-run] %s -> %s (%s)", item["schema"], item["record_set_name"],
                     item["record_set_id"] or "new")
        return
    results = create_records_tasks(args.folder_id, args.tdc, args.schemas, args.schema_version,
                                   args.assignee, synapse_client=syn)
    for result in results:
        _report(result)
    log.info("Done. %d task(s) created or updated.", len(results))


def run_record(args):
    syn = login(args.auth_token)
    _report(create_record_task(
        args.folder_id, args.schema, args.tdc, args.task_name, args.instructions, args.upsert_keys,
        args.schema_version, args.assignee, synapse_client=syn,
    ))


def run_file(args):
    syn = login(args.auth_token)
    _report(create_file_task(
        args.folder_id, args.schema, args.task_name, args.instructions, args.schema_version,
        args.view_in_folder, args.assignee, synapse_client=syn,
    ))


def run_dataset(args):
    syn = login(args.auth_token)
    if args.dry_run:
        if args.landscape:
            for row in plan_row_folders(args.folder_id, args.landscape, synapse_client=syn):
                if row["schema"] is None:
                    log.warning("[dry-run] %s (%s, %s): no NAMhub file schema yet",
                                row["landscape_id"], row["assay"], row["level"])
                else:
                    log.info("[dry-run] %s -> folder %r (%s)", row["landscape_id"], row["folder_name"],
                             row["folder_id"] or "new")
        for item in plan_dataset_tasks(args.folder_id, synapse_client=syn):
            log.info("[dry-run] %s task for %s on folder %s", item["kind"], item["schema"], item["folder_id"])
        return
    results = create_dataset_tasks(args.folder_id, args.schema_version, args.assignee, args.landscape,
                                   synapse_client=syn)
    for result in results:
        _report(result)
    log.info("Done. %d task(s) created or updated.", len(results))
