# `create-curator-task`

[← Back to docs index](../index.md)

Creates NAMHub curator tasks in Synapse. It has four modes:

| Mode | Creates |
| --- | --- |
| `landscape` | A TDC's Landscape RecordSet and its CurationTask, bound to the newest `NAMhub-Landscape` schema. |
| `record` | A `NAMhub_<Schema>_RecordSet` (Biospecimen, Individual, Model, Exposure, Treatment, Diagnosis, ...) and its CurationTask. |
| `file` | A file schema binding on a data folder, an EntityView over its files, and a file-based CurationTask. |
| `dataset` | With `--landscape`, a data folder per Landscape row; then every `file` and `record` task for one dataset folder. |

Every mode binds the **newest registered NAMhub schema version** unless
`--schema-version` is given, and is safe to re-run:

- Tasks are matched by name within the project and updated, not duplicated.
  An existing task keeps its instructions unless `--instructions` is given.
- RecordSets are matched by name within their folder and **keep their
  existing rows** (re-ordered to the schema's columns; columns the schema no
  longer has are dropped with a warning).
- Views are matched by name and reused.

## Dataset folder layout

`dataset` mode works on the layout of the NAMhub 4.1.0 test structure
(ComplementARIE-NAMHub-Admin › TEST-content › namhub-4.1.0-test). It creates
the data folders (with `--landscape`), views and tasks. It does **not** yet
create the `records/` folders or the Dataset entity; create those first.

```
<dataset folder>/                         named by the Landscape DatasetGroup, e.g. TAMU-ChemicalToxicology-005
├── <dataset>                             Dataset, bound to NAMPortalDataset
├── <NNN-x> <FileSchema>/                 one per Landscape row, e.g. "005-a BulkRNASeqLevel1" → file task
├── <NNN-x> <FileSchema> files            EntityView (created beside the folder)
└── records/
    ├── biospecimen_records/              → record task on NAMhub_Biospecimen_RecordSet
    ├── individual_records/               → Individual
    ├── model_records/                    → Model
    └── exposure_records/                 → Exposure (also treatment_records, diagnosis_records)
```

**Data folders map one-to-one to Landscape rows.** With `--landscape`, the
command reads the rows whose `DatasetGroup` is the dataset folder's name and
creates a folder `<NNN-x> <FileSchema>` for each, choosing the schema from the
row's assay and processing level (e.g. single-cell RNA-seq at Level 3 →
`SingleCellRNASeqLevel3and4`; Auxiliary and Metadata rows → `SupportingFile`).
Rows whose assay has no NAMhub file schema yet are reported and skipped. Each
data folder gets a `LandscapeId` annotation, its file task is named
`<LandscapeId>: <FileSchema>`, and a new task's instructions start with the
row it collects. Files that are only usable together, such as a 10x MEX
matrix with its barcodes and features, should be one Landscape row.

A child folder is treated as a data folder when its name is a NAMhub file
schema, optionally after a row ID (`001-a SingleCellRNASeqLevel1`). A folder under `records/` is matched by its name, or by the
`NAMhub_<Schema>_RecordSet` it already contains. Task names default to
`<dataset folder>: <Schema>` for record tasks and `<LandscapeId>: <Schema>` for
file tasks (or `<dataset folder>: <Schema>` when a folder isn't tied to a row).

## Usage

```bash
# Landscape for a TDC
namhub-dcc create-curator-task landscape \
    --folder-id syn76265540 --tdc TAMU --program ChemicalToxicology

# Everything for one dataset folder: a data folder per Landscape row, then every task
namhub-dcc create-curator-task dataset --folder-id syn78860749 --landscape syn78860630 --dry-run
namhub-dcc create-curator-task dataset --folder-id syn78860749 --landscape syn78860630

# Single tasks
namhub-dcc create-curator-task record --folder-id syn78860772 --schema Biospecimen
namhub-dcc create-curator-task file --folder-id syn78860754   # schema = folder name
```

## Options

Shared by every mode:

| Option | Description |
| --- | --- |
| `--folder-id` | **Required.** Landscape: folder for the RecordSet. Record: folder for the RecordSet. File: the data folder. Dataset: the dataset folder. |
| `--schema-version` | Schema version to bind, e.g. `4.1.0`. Default: newest registered. |
| `--assignee` | Synapse user or team ID to assign the task(s) to. |
| `--auth-token` | Synapse personal access token. Falls back to `SYNAPSE_AUTH_TOKEN` or `~/.synapseConfig`. |
| `--task-name` | Not in `dataset` mode. CurationTask name (unique per project). |
| `--instructions` | Not in `dataset` mode. Instructions shown to the curator. |

Mode-specific:

| Mode | Option | Description |
| --- | --- | --- |
| `landscape` | `--tdc`, `--program` | **Required.** Used in names: RecordSet `Data Landscape - <program> - <tdc>`, task `Complete Data Landscape - <program> - <tdc>`. Rows are keyed on `LandscapeId` (`<TDC>-<Program>-<NNN>-<letter>`). |
| `landscape` | `--record-set-name` | Override the RecordSet name. |
| `record` | `--schema` | **Required.** Record schema name. |
| `record` | `--upsert-key` | Upsert key column, repeatable. Default: the schema's standard keys (e.g. `StudyId` + `BiospecimenId`). |
| `file` | `--schema` | File schema name. Default: the schema in the folder's name. |
| `file` | `--view-in-folder` | Put the view inside the data folder instead of beside it. |
| `dataset` | `--landscape` | Landscape RecordSet ID. Creates a data folder for each of the dataset's Landscape rows first. |
| `dataset` | `--dry-run` | List the folders and tasks without creating them. |

## Python API

```python
import synapseclient
from namhub_dcc.curator import (
    create_dataset_tasks, create_file_task, create_landscape_task, create_record_task,
)

syn = synapseclient.Synapse()
syn.login()

create_landscape_task("syn76265540", tdc="TAMU", program="ChemicalToxicology", synapse_client=syn)
for result in create_dataset_tasks("syn78860749", synapse_client=syn):
    print(result.kind, result.task_name, result.task_id)
```

Each function returns a `TaskResult` (`kind`, `task_name`, `task_id`,
`schema_uri`, `target_id`, `view_id`).

## Notes

- **Overlaps with other commands.** `landscape` mode overlaps
  `create-landscape-task` (whose newest-schema default is being fixed in
  #4), and `record`/`file` modes overlap the CSV-driven
  `create-curation-tasks` in #6. This command adds the Landscape-driven folder
  layout; how the commands are combined is still to be decided.
- Existing tasks are looked up through the `/curation/task/list` REST
  endpoint, because `CurationTask.list` in synapseclient 4.13 fails on tasks
  made before `taskProperties` existed.
- `create_record_based_metadata_task` in `synapseclient` overwrites a
  RecordSet with an empty template; this command reads the rows first and
  writes them back afterwards.
- RecordSet rows are read through a pre-signed URL, not `RecordSet.get`.
  synapseclient's file cache can return a stale local copy (such as the empty
  template the helper just uploaded), which made existing rows look empty and
  skipped the write-back.
- `file` mode builds the view's columns with a private `synapseclient`
  helper (`_create_columns_from_json_schema`), so a future `synapseclient`
  release could break it.

## Source

[`src/namhub_dcc/curator.py`](../../src/namhub_dcc/curator.py) ·
[`src/namhub_dcc/schemas.py`](../../src/namhub_dcc/schemas.py) ·
[`src/namhub_dcc/commands/create_curator_task.py`](../../src/namhub_dcc/commands/create_curator_task.py)
