
# Rules
Typically two spreadsheets in same folder:
Pending: Main spreadsheet (PENDING annotations)
Annotated: One spreadsheet containing string "_annotated" inside 


# Columns
case_id
path : full path to nifti file / dicom (folder)
annotated: (empty)/capestart/other  - only exists in Pending spreadsheet
Note: annotated is kept empty by moving annotated cases into the Annotated spreadsheet





# Size
Max 1000 rows per CSV. A larger table is written as numbered parts (`<name>_1.csv`, `<name>_2.csv`, ...).

# Shared CapeStart sheet
The sheet in OF (bones: tab `cases` of `/s/insync/capestart/bones/bone_mets_moderate_burden_100.gdsheet`). Binds everyone who writes it: CapeStart, the operator, agent sessions. The scan reads it by header name and never guesses. A cell that breaks a rule is raised in the brief (row, column, value, rule) and that value is not used; the case's state from its files still updates. This also catches past mistakes.

| Column | Written by | Allowed values | Read as |
|---|---|---|---|
| `path` | operator, when sharing | `images/<case_id>.nii.gz`; unique; never edited after sharing | case ID |
| `annotated` | CapeStart sets `CS` when they return; operator sets `UB` | blank (pending), `CS` (CapeStart has annotated) or `UB` (operator finishes the case) | `UB` → `with_operator`; `CS` with no return folder, or a return folder with a blank cell, is raised |
| `ub_notes` | operator | blank, or the current verdict as the first word: `Accepted` or `Revise` (any case), then free text | verdict = first word only; a cell holding "accept" or "revis" elsewhere is reported |
| `capestart_notes` | CapeStart | free text | not parsed |
| `report_morphology` | agent session, at proposal | `lytic`, `blastic`, `mixed`, `unspecified` | not parsed |
| `report_burden`, `report_evidence` | agent session, at proposal | free text | not parsed |
| `date_added` | operator, when sharing | `YYYY-MM-DD`, the day the CT went into `images/`; blank only for rows shared before 2026-12-03 | batch date |

- Return status comes from the files in `segmentations/` and `feedback_ub/`, never from the sheet.
- One row per case. Rows are never deleted; an accepted case keeps its row with `Accepted`.
- A new verdict replaces the first word; history is kept by the scan, not in the cell.
- No new, renamed or merged columns without the operator.
