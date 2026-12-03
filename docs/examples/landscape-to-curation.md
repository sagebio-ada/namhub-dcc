# From Landscape to curation tasks

[← Back to docs index](../index.md)

This walkthrough follows one dataset from a Landscape to curation tasks. All
names and IDs in it are fictional. The TDC is `ABC`, the program is `Alpha`,
and the dataset is `ABC-Alpha-001`.

There are two steps:

| Step | Command | What it does |
| --- | --- | --- |
| 1. Plan | `plan-curation-tasks` | Reads the Landscape. Writes a CSV. Creates nothing in Synapse. |
| 2. Create | `create-curation-tasks` | Reads the CSV. Creates the folders, RecordSets, file views and curation tasks. |

## The Landscape

The Landscape is a RecordSet (`syn12345678`) bound to a `NAMhub-Landscape`
schema. The TDC adds one row for each set of files. These columns are used:

- `LandscapeId` is `<TDC>-<Program>-<NNN>-<letter>`.
- `DatasetGroup` is `<TDC>-<Program>-<NNN>`. The rows of one dataset share it.
- `DatasetAssay` and `DatasetProcessingLevel` give the file schema.

| LandscapeId | DatasetGroup | DatasetAssay | DatasetProcessingLevel |
| --- | --- | --- | --- |
| ABC-Alpha-001-a | ABC-Alpha-001 | single-cell RNA-seq | Level 1 |
| ABC-Alpha-001-b | ABC-Alpha-001 | single-cell RNA-seq | Level 3 |
| ABC-Alpha-001-c | ABC-Alpha-001 | imaging | Level 1 |

Files that are only usable together are one Landscape row. For example, a
count matrix with its barcodes and features is one row.

## Step 1: plan

```bash
namhub-dcc plan-curation-tasks \
    --landscape syn12345678 \
    --dataset ABC-Alpha-001 \
    --out plan.csv
```

Row `001-c` has no NAMhub file schema for imaging. The command logs a warning
and writes no row for it. The command writes 2 file rows and 6 record rows.

The file rows are:

| folder_name | curation_task_name |
| --- | --- |
| `ABC-Alpha-001/001-a SingleCellRNASeqLevel1` | `ABC-Alpha-001-a: SingleCellRNASeqLevel1` |
| `ABC-Alpha-001/001-b SingleCellRNASeqLevel3and4` | `ABC-Alpha-001-b: SingleCellRNASeqLevel3and4` |

The record rows are for the schemas Biospecimen, Individual, Model, Exposure,
Treatment and Diagnosis. They are in folders such as
`ABC-Alpha-001/records/biospecimen_records`. Their tasks are named
`ABC-Alpha-001: Biospecimen`, and so on.

Open `plan.csv` and check it. You can change it before step 2. For example,
you can remove the rows that you do not need.

## Step 2: create

Run the command with `--dry-run` first:

```bash
namhub-dcc create-curation-tasks \
    --project-id syn23456789 \
    --csv plan.csv \
    --dry-run
```

It shows, for each row, if the task is new or will be updated, and which
folders are new. Then run it without `--dry-run`:

```bash
namhub-dcc create-curation-tasks \
    --project-id syn23456789 \
    --csv plan.csv
```

The layout in the project is:

```
ABC-Alpha-001/
├── 001-a SingleCellRNASeqLevel1/            file task, annotation LandscapeId = ABC-Alpha-001-a
├── 001-b SingleCellRNASeqLevel3and4/        file task, annotation LandscapeId = ABC-Alpha-001-b
└── records/
    ├── biospecimen_records/   NAMhub_Biospecimen_RecordSet
    ├── individual_records/    NAMhub_Individual_RecordSet
    ├── model_records/         NAMhub_Model_RecordSet
    ├── exposure_records/      NAMhub_Exposure_RecordSet
    ├── treatment_records/     NAMhub_Treatment_RecordSet
    └── diagnosis_records/     NAMhub_Diagnosis_RecordSet
```

The command also creates a file view `NAMhub_<Schema>_FileView` for each file
folder. The instructions of a file task name the Landscape row and its folder.

## Run the commands again

You can run both commands again, for example after the TDC adds Landscape
rows.

- Existing tasks are updated in place. They keep their instructions and their
  authorization mode.
- A RecordSet that already exists is kept. Its rows and upsert keys do not
  change.
- Only the new folders, RecordSets and tasks are created.
