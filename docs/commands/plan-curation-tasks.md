# `plan-curation-tasks`

[← Back to docs index](../index.md)

Reads a Landscape RecordSet and writes a CSV for
[`create-curation-tasks`](create-curation-tasks.md). This command creates
nothing in Synapse.

## Usage

```bash
namhub-dcc plan-curation-tasks \
    --landscape syn12345678 \
    --out plan.csv
```

Then check the CSV and run:

```bash
namhub-dcc create-curation-tasks \
    --project-id syn23456789 \
    --csv plan.csv \
    --dry-run
```

## Options

| Option | Required | Default | Description |
| --- | --- | --- | --- |
| `--landscape` | Yes | — | Synapse ID of the Landscape RecordSet. |
| `--dataset` | No | every dataset | Name of a dataset (a `DatasetGroup` value). Repeat the option for more datasets. |
| `--out` | Yes | — | Path of the CSV file to write. |
| `--auth-token` | No | — | Synapse personal access token. Falls back to `SYNAPSE_AUTH_TOKEN` or `~/.synapseConfig`. |

## What the command does

1. It reads the Landscape RecordSet through a pre-signed URL. This avoids a
   stale copy in the local cache.
2. It lists the registered `NAMhub` schemas. The file schemas are all schemas
   that are not record schemas and not in a fixed list of other schemas
   (for example `Landscape`, `Datasets` and `Studies`).
3. For each dataset, it reads the Landscape rows in order of `LandscapeId`.

For each Landscape row, the file schema comes from `DatasetAssay` and
`DatasetProcessingLevel`. For example, `single-cell RNA-seq` at `Level 1` gives
`SingleCellRNASeqLevel1`. Rows with the level `Auxiliary` or `Metadata` use
`SupportingFile`. If NAMhub has no registered schema for a row, the command
logs a warning with the `LandscapeId`, assay and level, and writes no row.

The command stops with an error, and writes no CSV, if:

- the Landscape does not have the columns `LandscapeId`, `DatasetGroup`,
  `DatasetAssay` and `DatasetProcessingLevel`,
- a `LandscapeId` that gets a file row does not end in `-<NNN>-<letter>`, or
- a dataset that you give with `--dataset` has no rows.

## Output

For each dataset, the CSV has one `file` row for each Landscape row that has a
schema, and one `record` row for each of these record schemas:

| Schema | Folder | Upsert keys |
| --- | --- | --- |
| `Biospecimen` | `biospecimen_records` | `StudyId;BiospecimenId` |
| `Individual` | `individual_records` | `StudyId;IndividualId` |
| `Model` | `model_records` | `ModelId` |
| `Exposure` | `exposure_records` | `StudyId;BiospecimenId;ExposureOrder` |
| `Treatment` | `treatment_records` | `StudyId;IndividualId;TherapeuticAgent` |
| `Diagnosis` | `diagnosis_records` | `StudyId;IndividualId;Diagnosis` |

The columns are `folder_name`, `schema_uri`, `record_or_file`, `upsert_keys`,
`task_name`, `curation_task_name`, `instructions` and `landscape_id`. The
`task_name` column is blank. The schema IDs have no version, so Synapse uses
the latest version.

| Row | `folder_name` | `curation_task_name` |
| --- | --- | --- |
| file | `ABC-Alpha-001/001-a SingleCellRNASeqLevel1` | `ABC-Alpha-001-a: SingleCellRNASeqLevel1` |
| record | `ABC-Alpha-001/records/biospecimen_records` | `ABC-Alpha-001: Biospecimen` |

In `001-a`, `001` and `a` are the last two parts of the `LandscapeId`. The
`instructions` of a file row tell the curator which Landscape row the files
belong to. The `landscape_id` of a file row is the `LandscapeId`.

At the end, the command logs the number of file rows, record rows and skipped
Landscape rows, and the path of the CSV. The command stops with an error if a
`--dataset` has no rows in the Landscape.
