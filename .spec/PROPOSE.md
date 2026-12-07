# Proposing and sharing cases
Terms and folders (OF, DS, PROP, Best scans, Folder structure): `/home/ub/code/capestart/AGENTS.md`.

## 1. Case selection (spreadsheet-based)
- Read first: `.spec/SPREADSHEETS.md`, `DS/AGENTS.md`, and for bones `spine/AGENTS.md` (image burden scores).
- Select only from the pending sheet, never ad hoc.
- Pick low to medium burden (see Best scans). Skip rows marked heavy, rows with `annotated` filled, and cases already in `OF/images/` or in `DS/manifest.txt`.
- One scan per patient (Duplicates rule in `DS/AGENTS.md`).
- Put the proposal in PROP. JPGs: ideally a sagittal and a coronal. They may share one panel; size it to half the width and the full height of the LG monitor's resolution.
- Give me the full paths to the folder and the spreadsheet. Nothing is shared until I approve the list.

## 2. Sharing cases with Capestart
- Copy each approved scan to `OF/images/` and add it to the Capestart sheet in OF.
- Keep a copy of the batch sheet in `DS/spreadsheets/` (e.g. `capestart_bone_batch_<n>_<yyyy-mm-dd>.xlsx`).
- Shared cases are marked also in  the source dataset spreadsheet. For bonescv, that is /t/datasets/bonescv/spreadsheets/bone_mets_moderate_burden.xls
 - The annotated column is marked capestart for all cases in images/
