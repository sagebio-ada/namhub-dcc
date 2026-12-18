"""Write two guide pages to a project's wiki, from the plan CSV.

The Metadata guide tells the TDC how to contribute and where the metadata is
entered: a table of the metadata (record type, RecordSet, primary key and
curation task, in the order to fill them), and how the metadata was
pre-filled. The Data guide tells it where each dataset's files go: the
Dataset entities already in the project, a table of the datasets and their
storage folders, and the Landscape rows the DCC added.

The pages are built from the same CSV as create-curation-tasks, so they can be
shown with --dry-run before anything is created. Folders, RecordSets and tasks
that already exist are linked.

The pages are subpages of the project's wiki, "Metadata guide" and "Data
guide". A later run finds them by title and replaces their text. The Metadata
guide takes over the page earlier versions wrote, "Data and metadata guide",
renaming it, so links to it keep working. If the project has no wiki, the
Metadata guide becomes the root page. No other wiki page is changed.
"""

import argparse
import sys

# Imported as a module: project_wiki imports from this package, so its names
# are read only when the parser is built and the command runs.
from namhub_dcc import project_wiki
from namhub_dcc.auth import login

COMMAND_NAME = "write-project-wiki"


def add_parser(subparsers):
    parser = subparsers.add_parser(
        COMMAND_NAME,
        help="Write guides to a project's curation tasks and folders to its wiki.",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--project-id", required=True, help="Synapse ID of the project.")
    parser.add_argument(
        "--csv",
        required=True,
        help="The plan CSV, as given to create-curation-tasks.",
    )
    parser.add_argument(
        "--landscape",
        default=None,
        metavar="RECORD_SET_ID",
        help="Synapse ID of the Landscape RecordSet. Adds each row's dataset name and "
        "UploadByDate, and a note on the rows that have no folder yet.",
    )
    parser.add_argument(
        "--prefill",
        default=None,
        metavar="PATH",
        help="CSV with the columns metadata (a record type such as Model, or a "
        "LandscapeId) and sources (where the pre-filled values came from).",
    )
    parser.add_argument(
        "--parent-id",
        default=None,
        help="Synapse ID of the container of the folders. Default: the Data folder "
        "at the root of the project.",
    )
    parser.add_argument(
        "--out",
        default=None,
        metavar="DIR",
        help="Also write the pages' Markdown to metadata_guide.md and data_guide.md in this folder.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the pages and what would be done, without changing the wiki.",
    )
    parser.add_argument(
        "--auth-token",
        default=None,
        help="Synapse personal access token. If omitted, falls back to the "
        "SYNAPSE_AUTH_TOKEN environment variable or cached credentials.",
    )
    parser.set_defaults(func=run)
    return parser


def run(args):
    syn = login(args.auth_token)
    try:
        metadata, data = project_wiki.write_project_wiki(
            syn, args.project_id, args.csv, parent_id=args.parent_id, landscape_id=args.landscape,
            prefill_path=args.prefill, out_dir=args.out, dry_run=args.dry_run,
        )
    except (OSError, ValueError) as error:
        sys.exit(f"Error: {error}")
    if args.dry_run and not args.out:
        print(f"# {project_wiki.METADATA_TITLE}\n\n{metadata}\n# {project_wiki.DATA_TITLE}\n\n{data}")
