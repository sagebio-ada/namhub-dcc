# From Landscape to curation tasks

[← Back to docs index](../index.md)

This walkthrough follows one dataset from a TDC's Landscape entry to curation
tasks, using the EXAMPLE project
[syn73675040](https://www.synapse.org/Synapse:syn73675040) and the public GEO
series [GSE293390](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE293390)
(single-cell RNA-seq of a bioengineered leukemia chip treated with CAR T
cells). The structure copies the NAMhub 4.1.0 test structure in
ComplementARIE-NAMHub-Admin › TEST-content › namhub-4.1.0-test
([syn78844397](https://www.synapse.org/Synapse:syn78844397)).

Every entity below uses NAMhub **4.1.0** schemas.

## Steps

| Step | What happens | Tool |
| --- | --- | --- |
| 1. Landscape submission | The TDC lists its datasets, one row per file type | `create-curator-task landscape` |
| 2. Folder structure | A dataset folder per `DatasetGroup`, and a data folder per Landscape row | `create-folders-from-recordset`, then `create-curator-task dataset --landscape` |
| 3. Data ingest | Files go into the data folder for their Landscape row | Synapse upload, or copy/link |
| 4. RecordSets | Sample-level metadata (Biospecimen, Individual, Model, Exposure) | RecordSets under `records/` |
| 5. Curator tasks | A file task per data folder and a record task per RecordSet | `create-curator-task dataset` |

## 1. Landscape submission

```bash
namhub-dcc create-curator-task landscape \
    --folder-id syn76265540 --tdc EXAMPLE --program LeukemiaOnChip \
    --record-set-name "Data Landscape v3 - LeukemiaOnChip - EXAMPLE"
```

This creates (or, on a re-run, updates) the RecordSet
[syn78860630](https://www.synapse.org/Synapse:syn78860630) bound to
`NAMhub-Landscape-4.1.0`, and task 8671. Names and IDs follow the TAMU v3
Landscape ([syn78692372](https://www.synapse.org/Synapse:syn78692372)):

- `LandscapeId` is `<TDC>-<Program>-<NNN>-<letter>`, one row per file type.
- `DatasetGroup` is `<TDC>-<Program>-<NNN>` and is shared by a dataset's rows.

| LandscapeId | Dataset | Assay | Format | Level | Samples | File ratio |
| --- | --- | --- | --- | --- | --- | --- |
| EXAMPLE-LeukemiaOnChip-001-a | GSE293390_RAW | single-cell RNA-seq | sra | Level 1 | 2 | 1 file per sample |
| EXAMPLE-LeukemiaOnChip-001-b | GSE293390_RAW | single-cell RNA-seq | mtx | Level 3 | 2 | 3 files per sample |
| EXAMPLE-LeukemiaOnChip-002-a | TEST bulk RNA-seq (fictional) | RNA-seq | fastq | Level 1 | 24 | 2 files per sample |
| EXAMPLE-LeukemiaOnChip-002-b | TEST bulk RNA-seq (fictional) | RNA-seq | csv | Level 3 | 24 | 24 samples per file |

Dataset 002 is made up, so that the folder structure shows more than one
dataset. It has no files.

**One row per set of files that are only usable together.** 001-b is a 10x
MEX count matrix: `matrix.mtx` with its `barcodes.tsv` and `features.tsv`.
These are one row (3 files per sample), not one row per format, so the three
files land in the same folder. A Cell Ranger `.h5` holds the same data in one
file.

## 2. Folder structure

```bash
# A dataset folder per DatasetGroup
namhub-dcc create-folders-from-recordset \
    --record-set-id syn78860630 --name-column DatasetGroup --parent-id syn73675097

# A data folder per Landscape row, then every task (step 5)
namhub-dcc create-curator-task dataset --folder-id syn78860749 --landscape syn78860630
```

Each Landscape row gets a data folder `<NNN-x> <Schema>`. The schema comes from
the row's assay and processing level, so it is clear which folder each row's
files go in:

| Landscape row | Data folder | File schema |
| --- | --- | --- |
| 001-a | `001-a SingleCellRNASeqLevel1` | `NAMhub-SingleCellRNASeqLevel1-4.1.0` |
| 001-b | `001-b SingleCellRNASeqLevel3and4` | `NAMhub-SingleCellRNASeqLevel3and4-4.1.0` |
| 002-a | `002-a BulkRNASeqLevel1` | `NAMhub-BulkRNASeqLevel1-4.1.0` |
| 002-b | `002-b BulkRNASeqLevel3and4` | `NAMhub-BulkRNASeqLevel3and4-4.1.0` |

Count matrices are Level 3 in NAMhub; Level 2 is aligned reads (BAM/CRAM).
Assays with no NAMhub file schema yet (imaging, ELISA, mass spectrometry, ...)
get no data folder; the command reports them.

The layout of dataset 001
([syn78860749](https://www.synapse.org/Synapse:syn78860749)):

```
Data/EXAMPLE-LeukemiaOnChip-001/
├── EXAMPLE-LeukemiaOnChip-001               Dataset, NAMPortalDataset-4.1.0, 8 files
├── 001-a SingleCellRNASeqLevel1/            2 SRA runs
├── 001-a SingleCellRNASeqLevel1 files       view
├── 001-b SingleCellRNASeqLevel3and4/        6 files: matrix, barcodes, features × 2 samples
├── 001-b SingleCellRNASeqLevel3and4 files   view
└── records/
    ├── biospecimen_records/   NAMhub_Biospecimen_RecordSet   2 rows
    ├── individual_records/    NAMhub_Individual_RecordSet    1 row
    ├── model_records/         NAMhub_Model_RecordSet         1 row
    └── exposure_records/      NAMhub_Exposure_RecordSet      2 rows
```

The `records/` folders, their RecordSets and the Dataset entity were created
by script for this example; `create-curator-task` doesn't create them yet.

## 3. Data ingest

The files are copies of entities already in the project (the originals in
`Data/GSE293390_RAW` and `Data/test` are untouched):

- **001-a:** the two SRA runs (SRR32923577, SRR32923576), linked from the SRA
  open-data bucket.
- **001-b:** the Cell Ranger matrices from GEO.

Their annotations were filled in to match the 4.1.0 file schemas, from GEO and
SRA run info (each run's GSM, SRX and BioSample were checked). Each Level 3
file's `ParentFileId` points to its Level 1 file. All 8 files pass validation.

## 4. RecordSets

| RecordSet | Rows | Source |
| --- | --- | --- |
| Biospecimen | 2 (GSM8881333 on-chip, GSM8881334 off-chip) | GEO sample records |
| Individual | 1 (REH, the B-ALL cell line's donor) | the cell line named in GEO |
| Model | 1 (the bioengineered bone marrow leukemia chip) | the paper (doi:10.1038/s41551-025-01428-2) |
| Exposure | 2 (CAR T cell co-culture, day 7 for 2 days) | GEO extraction protocol |

## 5. Curator tasks

```bash
namhub-dcc create-curator-task dataset --folder-id syn78860749 --landscape syn78860630 --dry-run
namhub-dcc create-curator-task dataset --folder-id syn78860749 --landscape syn78860630
```

| Task | Name |
| --- | --- |
| 8671 | Complete Data Landscape v3 - LeukemiaOnChip - EXAMPLE |
| 8672 | EXAMPLE-LeukemiaOnChip-001-a: SingleCellRNASeqLevel1 |
| 8673 | EXAMPLE-LeukemiaOnChip-001-b: SingleCellRNASeqLevel3and4 |
| 8674–8677 | EXAMPLE-LeukemiaOnChip-001: Biospecimen, Individual, Model, Exposure |
| 8678 | EXAMPLE-LeukemiaOnChip-002-a: BulkRNASeqLevel1 |
| 8679 | EXAMPLE-LeukemiaOnChip-002-b: BulkRNASeqLevel3and4 |
| 8680–8683 | EXAMPLE-LeukemiaOnChip-002: Biospecimen, Individual, Model, Exposure |

A file task's instructions start with the Landscape row it collects. Running
the command again updates these tasks in place and keeps every RecordSet's rows.

## Placeholder values

4.1.0 has no valid value for some of this dataset's metadata. These
placeholders are used until a schema release adds the values
([nam-hub-models#26](https://github.com/sagebio-ada/nam-hub-models/pull/26)
proposes them):

| Field | Placeholder | Actual |
| --- | --- | --- |
| `Tissue` (files, Biospecimen) | `Not reported` | bone marrow |
| `ReadIndicator` (SRA files) | `R1` | both reads in one file (`R1&R2`) |
| `CellType` (Biospecimen) | `Other` | B cell (REH) |

Other values to confirm: REH's `CellosaurusId` (CVCL_1650), `Sex=Unknown`,
the off-chip sample's `BiospecimenType=Other`, and `WorkflowVersion` (Cell
Ranger's version isn't reported on GEO).

## Not cleaned up

These earlier entities in the project are not part of this structure and
have not been deleted: the old Landscape (syn76265683, task 6808), task 6811
and its view syn76269943, `Data/GSE293390_RAW`, `Data/test`, and the Dataset
syn73697493.
