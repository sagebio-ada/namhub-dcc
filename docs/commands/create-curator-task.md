# `create-curator-task`

[← Back to docs index](../index.md)

Creates NAMHub curator tasks in Synapse. It has five modes:

| Mode | Creates |
| --- | --- |
| `landscape` | A TDC's Landscape RecordSet and its CurationTask, bound to the newest `NAMhub-Landscape` schema. |
| `records` | A TDC's shared record sets, `<TDC>_<Schema>_RecordSet` (NAMs, Model, Individual, Biospecimen, Exposure by default), each with a CurationTask. |
| `record` | One of a TDC's record sets (any record schema, e.g. Treatment or Diagnosis) and its CurationTask. |
| `file` | A file schema binding on a data folder, an EntityView over its files, and a file-based CurationTask. |
| `dataset` | With `--landscape`, a data folder per Landscape row; then every `file` task for one dataset folder. |

Every mode binds the **newest registered NAMhub schema version** unless
`--schema-version` is given, and is safe to re-run:

- Tasks are matched by name within the project and updated, not duplicated.
  An existing task keeps its instructions unless `--instructions` is given.
- RecordSets are matched by name within their folder and **keep their
  existing rows** (re-ordered to the schema's columns; columns the schema no
  longer has are dropped with a warning).
- Views are matched by name and reused.

## Layout

There is **one set of records per TDC**, shared by all of its datasets, so a
NAM, model, individual or biospecimen is entered once and referenced by ID
(`NamId`, `ModelId`, `IndividualId`, `BiospecimenId`) from every dataset that
uses it. Each dataset folder holds only its Dataset entity and data folders.

```
Data/
├── records/                              shared by every dataset → `records` mode
│   ├── <TDC>_NAMs_RecordSet              task "<TDC>: NAMs"         (key NamId)
│   ├── <TDC>_Model_RecordSet             task "<TDC>: Model"        (key ModelId)
│   ├── <TDC>_Individual_RecordSet        task "<TDC>: Individual"   (keys StudyId, IndividualId)
│   ├── <TDC>_Biospecimen_RecordSet       task "<TDC>: Biospecimen"  (keys StudyId, BiospecimenId)
│   └── <TDC>_Exposure_RecordSet          task "<TDC>: Exposure"     (keys StudyId, BiospecimenId, ExposureOrder)
└── <dataset folder>/                     named by the Landscape DatasetGroup, e.g. TAMU-ChemicalToxicology-005
    ├── <dataset>                         Dataset, bound to NAMPortalDataset (create it yourself)
    ├── <NNN-x> <FileSchema>/             one per Landscape row, e.g. "005-a BulkRNASeqLevel1" → file task
    └── <NNN-x> <FileSchema> files        EntityView (created beside the folder)
```

This differs from the NAMhub 4.1.0 test structure in the Admin project, which
has `records/<type>_records/` inside each dataset.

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
schema, optionally after a row ID (`001-a SingleCellRNASeqLevel1`). File task
names default to `<LandscapeId>: <Schema>` (or `<dataset folder>: <Schema>`
when a folder isn't tied to a row). `records` mode also picks up any other
`<TDC>_<Schema>_RecordSet` already in the folder, such as a Treatment set.

## Usage

```bash
# Landscape for a TDC
namhub-dcc create-curator-task landscape \
    --folder-id syn76265540 --tdc TAMU --program ChemicalToxicology

# The TDC's shared record sets and tasks, in Data/records
namhub-dcc create-curator-task records --folder-id syn78871222 --tdc EXAMPLE --dry-run
namhub-dcc create-curator-task records --folder-id syn78871222 --tdc EXAMPLE

# Everything for one dataset folder: a data folder per Landscape row, then every file task
namhub-dcc create-curator-task dataset --folder-id syn78860749 --landscape syn78860630 --dry-run
namhub-dcc create-curator-task dataset --folder-id syn78860749 --landscape syn78860630

# Single tasks
namhub-dcc create-curator-task record --folder-id syn78871222 --tdc EXAMPLE --schema Treatment
namhub-dcc create-curator-task file --folder-id syn78860754   # schema = folder name
```

## Options

Shared by every mode:

| Option | Description |
| --- | --- |
| `--folder-id` | **Required.** Landscape: folder for the RecordSet. Records/record: the TDC's shared records folder. File: the data folder. Dataset: the dataset folder. |
| `--schema-version` | Schema version to bind, e.g. `4.1.0`. Default: newest registered. |
| `--assignee` | Synapse user or team ID to assign the task(s) to. |
| `--auth-token` | Synapse personal access token. Falls back to `SYNAPSE_AUTH_TOKEN` or `~/.synapseConfig`. |
| `--task-name` | Not in `records` or `dataset` mode. CurationTask name (unique per project). |
| `--instructions` | Not in `records` or `dataset` mode. Instructions shown to the curator. |

Mode-specific:

| Mode | Option | Description |
| --- | --- | --- |
| `landscape` | `--tdc`, `--program` | **Required.** Used in names: RecordSet `Data Landscape - <program> - <tdc>`, task `Complete Data Landscape - <program> - <tdc>`. Rows are keyed on `LandscapeId` (`<TDC>-<Program>-<NNN>-<letter>`). |
| `landscape` | `--record-set-name` | Override the RecordSet name. |
| `records`, `record` | `--tdc` | **Required.** TDC code, used in names: `<TDC>_<Schema>_RecordSet`, task `<TDC>: <Schema>`. |
| `records` | `--schema` | Record schema, repeatable. Default: NAMs, Model, Individual, Biospecimen, Exposure, plus any other `<TDC>_<Schema>_RecordSet` in the folder. |
| `records` | `--dry-run` | List the record sets without creating them. |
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
    create_dataset_tasks, create_file_task, create_landscape_task, create_records_tasks,
)

syn = synapseclient.Synapse()
syn.login()

create_landscape_task("syn76265540", tdc="TAMU", program="ChemicalToxicology", synapse_client=syn)
create_records_tasks("syn78871222", tdc="EXAMPLE", synapse_client=syn)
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
