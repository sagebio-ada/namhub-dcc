# `write-project-wiki`

[← Back to docs index](../index.md)

Writes a guide page to a TDC project's wiki. The page tells the TDC where each
dataset's files go and where its metadata is entered. It is built from the
same plan CSV as [`create-curation-tasks`](create-curation-tasks.md), so you
can see it with `--dry-run` before anything is created.

## Usage

```bash
namhub-dcc write-project-wiki \
    --project-id syn23456789 \
    --csv plan.csv \
    --landscape syn12345678 \
    --dry-run --out guide.md
```

Run with `--dry-run` first. It prints the page (or writes it to `--out`) and
says which wiki page it would create or update. It changes nothing.

## Options

| Option | Required | Default | Description |
| --- | --- | --- | --- |
| `--project-id` | Yes | — | Synapse ID of the project. |
| `--csv` | Yes | — | The plan CSV, as given to `create-curation-tasks`. |
| `--landscape` | No | — | Synapse ID of the Landscape RecordSet. Adds each row's `DatasetName` and `UploadByDate`, and a note on the rows that have no folder yet. |
| `--prefill` | No | — | CSV of pre-fill sources. See [Pre-fill sources](#pre-fill-sources). |
| `--parent-id` | No | the `Data` folder | Synapse ID of the container of the folders, as for `create-curation-tasks`. |
| `--title` | No | `Data and metadata guide` | Title of the wiki page. |
| `--out` | No | — | Also write the page's Markdown to this file. |
| `--dry-run` | No | off | Show the page and what would be done. Change nothing. |
| `--auth-token` | No | — | Synapse personal access token. Falls back to `SYNAPSE_AUTH_TOKEN` or `~/.synapseConfig`. |

## The page

The page has these parts:

1. **How to contribute.** Upload files to the folders; enter metadata in the
   curation tasks, with the Synapse Team they are assigned to; fill the
   records in the fill order (see below); complete the required fields and
   the optional fields the TDC has information for.
2. **Datasets and folders.** One row per Landscape row with a folder: the
   `LandscapeId`, dataset name, `UploadByDate`, folder, schema and curation
   task. A placeholder folder shows its schema as "(schema to come)". A file
   folder with no task yet says the task is added when the folder has files.
   With `--landscape`, a note gives the number of Landscape rows that have no
   folder yet and why: folders are made only for the data that is coming
   next (see [plan-curation-tasks](plan-curation-tasks.md)).
   If the DCC added rows to the Landscape, a table "Landscape rows added by
   the DCC" lists them: the row, dataset, folder, what it holds and why it
   was added. See [Rows added by the DCC](#rows-added-by-the-dcc).
3. **Datasets already in this project.** Only if the project has Dataset
   entities at its top level, such as the GEO datasets the DCC curated. It
   says what a Dataset is: a curated collection that lists files living in
   the folders above, not copies of them. One row per Dataset: its link,
   `Title`, source (`Repository` and `AlternateName`, for example "GEO
   GSE195688"), number of files, and the folders that hold them, with the
   number of files in each. These are read from Synapse on each run.
4. **Metadata.** One row per record type, in the fill order: when to fill
   it (1 to 4, "Any time" or "After Individual"), its folder, RecordSet,
   primary key (the upsert keys), curation task and the number of records
   already in the RecordSet.
5. **How the metadata was pre-filled.** The sources of the records and file
   metadata that were filled in before the project was shared.

Folders, RecordSets and tasks that exist are linked. Those that are not
created yet are shown as plain names, and the page says so.

## Rows added by the DCC

When the DCC adds a row to a TDC's Landscape, for example for data it has
already curated from GEO, it ends the row's `Comments` with a note that
starts `Added by the NAMHub DCC` and says when and why:

```
Raw paired-end RNA-seq reads (FASTQ, linked from ENA) for GSE195688. Added by
the NAMHub DCC on 2026-12-17: these raw reads were already curated from GEO
and ENA by the DCC, but the Landscape listed only the processed files of
GSE195688, so they had no folder.
```

With `--landscape`, the page lists every row with this note. The text before
the note is shown as what the row holds, and the note as why it was added.

## Pre-fill sources

The sources of each record type or Landscape row come from `--prefill`, or
else from the "Filled in from" part of its task's instructions. If neither
has any and the RecordSets are empty, the page says nothing has been
pre-filled yet. A record type with records but no sources is listed as "Not
recorded".

The `--prefill` CSV has two columns:

| Column | Description |
| --- | --- |
| `metadata` | A record type (`Model`, `Biospecimen`, ...) or a `LandscapeId` for the metadata of that row's files. |
| `sources` | Where the values came from, for example `GEO GSE293390 and the paper (doi:10.1038/s41551-025-01428-2)`. |

## Where the page goes

The page is a subpage of the project's root wiki page, named `--title`. A
later run finds the page by its title and replaces its text, so run the
command again after `create-curation-tasks` to update the links. If the
project has no wiki, the page becomes the root page. No other wiki page is
changed.
