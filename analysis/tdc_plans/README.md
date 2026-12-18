# CCHMC and BWH plans

The plan and pre-fill CSVs used for the CCHMC (syn74568018) and BWH
(syn74568095) projects. They are kept here because they differ from what
`plan-curation-tasks` writes, so they can't be made again from the Landscape
alone. The other five TDCs use the plans that `plan-curation-tasks` writes.

| File | Used by |
|---|---|
| `CCHMC_plan.csv`, `BWH_plan.csv` | `create-curation-tasks --csv` and `write-project-wiki --csv` |
| `CCHMC_prefill.csv`, `BWH_prefill.csv` | `write-project-wiki --prefill` |

## How the plans differ from `plan-curation-tasks`

The DCC curated GEO datasets for these two TDCs (CCHMC: GSE274451; BWH:
GSE195688 and GSE267139) and copied their files and records into the
projects. The plans were changed to match:

- **CCHMC `001-multiome-a`:** the planner maps this Landscape row to a
  `SingleCellRNASeqLevel3and4` folder, because `DatasetAssay` takes one value
  and the row lists single-nucleus RNA-seq. The file is a multiome Seurat
  object, with RNA and ATAC from the same nuclei, so the plan uses the folder
  `001-multiome-a MultiomeLevel3and4` and the `MultiomeLevel3and4` schema.
- **Pre-fill note:** the file rows whose folders already hold the DCC's
  files (5 for CCHMC, 4 for BWH) have this added to their instructions:
  "The DCC has already added the files in this folder and filled in their
  metadata. Please check every value and correct anything that is wrong.
  Filled in from: GEO and ENA".
- **BWH Diagnosis and Treatment rows:** their schema IDs have a version
  (`NAMhub-Diagnosis-4.1.0`, `NAMhub-Treatment-4.1.0`). The planner leaves the
  version out, so Synapse uses the latest version.

Both plans also include the Landscape rows the DCC added for these datasets.
Each such row says why it was added in its `Comments`, and the project wiki
page lists them.

## Pre-fill CSVs

Each pre-fill CSV lists the record types whose RecordSets hold records copied
from the DCC's curation, with "GEO and ENA" as the source. The file metadata
sources come from the "Filled in from" line in the file task instructions.

## Running the commands again

```bash
namhub-dcc create-curation-tasks --project-id syn74568018 --csv analysis/tdc_plans/CCHMC_plan.csv --dry-run
namhub-dcc write-project-wiki --project-id syn74568018 --csv analysis/tdc_plans/CCHMC_plan.csv \
    --landscape syn78575507 --prefill analysis/tdc_plans/CCHMC_prefill.csv --dry-run

namhub-dcc create-curation-tasks --project-id syn74568095 --csv analysis/tdc_plans/BWH_plan.csv --dry-run
namhub-dcc write-project-wiki --project-id syn74568095 --csv analysis/tdc_plans/BWH_plan.csv \
    --landscape syn78509347 --prefill analysis/tdc_plans/BWH_prefill.csv --dry-run
```

When a Landscape gets new rows, make a new plan with `plan-curation-tasks`
and carry these changes over to it.
