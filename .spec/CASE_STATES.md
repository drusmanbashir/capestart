# Case states and moves

Main stream (all new cases; CapeStart returns full segmentations):
- `candidate` = blank `annotated` field in the case row in `/t/datasets/bonescv/spreadsheets/bone_mets_moderate_burden.xls`.
- `proposed` = CT in a folder under `/s/agent_rw/assets/capestart/proposal/bones/` awaiting approval.
- `with_operator` = `annotated` = `UB` in the shared sheet, no verdict: the operator segments the case.
- `with_capestart` = `annotated` blank (pending) or `CS`, CT in `/s/insync/capestart/bones/images/`, no returned `/s/insync/capestart/bones/segmentations/<case>/<case>.seg.nrrd` and no map in `/s/insync/capestart/bones/feedback_ub/`.
- `capestart_review` = `/s/insync/capestart/bones/feedback_ub/<case>.seg.nrrd` sent for CapeStart to review and correct (after a `Revise`, or a legacy map entering the stream), not yet returned.
- `rad_review` = CapeStart's `/s/insync/capestart/bones/segmentations/<case>/<case>.seg.nrrd` returned, no verdict.
- `final` = case in `/t/datasets/bonescv/manifest.txt`.
- `Accepted` → filed → `final`; `Revise` → map to `/s/insync/capestart/bones/feedback_ub/` → `capestart_review`.

Bbox→full segmentation workflow (cases whose lesions exist only as boxes; closes when empty):
- `box_only` = the case has lesion boxes (CapeStart `.mrk.json` in `/s/insync/capestart/bones/segmentations/<case>/`, or boxes in `/t/datasets/bonescv`) and no full segmentation.
- `map_draft` = full segmentation made from the boxes by `/home/ub/code/annotation_tools/tools/lesion_prompts` (nnInteractive, one label per box), awaiting the operator's check (batch 2: `/s/agent_rw/tmp/capestart_bone_nninteractive_20261122/queue/seg_batch2/`).
- Operator check `Accepted` → map placed in `/t/datasets/bonescv/lms/`, case added to `/t/datasets/bonescv/manifest.txt`, the dataset spreadsheet marks the case done → `final`. The shared sheet's `ub_notes` follows the go-gated outbound pack.
- Operator check `needs CapeStart` → map placed in `/s/insync/capestart/bones/feedback_ub/` → main stream at `capestart_review`.

## Case moves (what changes where)
SRC = `/t/datasets/bonescv/spreadsheets/bone_mets_moderate_burden.xls` (source sheet), shared = tab `cases` of `/s/insync/capestart/bones/bone_mets_moderate_burden_100.gdsheet`, OF = `/s/insync/capestart/bones`, DS = `/t/datasets/bonescv`. Writes to OF and the shared sheet happen only after the operator's `go <batch>`. The operator sometimes makes an update himself: check first, fill only what is missing.

| move | trigger | files, folders and sheet cells that change |
|---|---|---|
| new case → `proposed` | agent, when A6 fires | proposal folder `/s/agent_rw/assets/capestart/proposal/bones/<yyyy-mm-dd>/` (CT JPGs + proposal sheet); no sheet edits |
| `proposed` → `with_capestart` | operator approves | CT copied to `OF/images/<case>.nii.gz`; shared row added (`path`, `annotated`=`CS`, `date_added`, `report_*`); batch copy `DS/spreadsheets/capestart_bone_batch_<n>_<yyyy-mm-dd>.xlsx`; SRC `annotated`=`capestart` |
| `proposed` → `with_operator` | operator takes the case | as above, but shared `annotated`=`UB`; SRC `annotated`=`other` |
| `with_capestart` → `rad_review` | CapeStart returns | CapeStart writes `OF/segmentations/<case>/<case>.seg.nrrd`; the agent edits nothing |
| `rad_review` → `capestart_review` | operator: Revise | shared `ub_notes`=`Revise …`; outcome row in `DS/spreadsheets/<batch sheet>_review.xlsx`; feedback assets in `OF/feedback_ub/` |
| `rad_review` → `final` | operator: Accepted | shared `ub_notes`=`Accepted …`; review sheet row; image `DS/images/<case>.nii.gz`, label `DS/lms/<case>.nii.gz`, segmentation kept in `DS/segmentations/` with `OF/segmentations/<case>/` moved beside it; case ID appended to `DS/manifest.txt`; case removed from `OF/images/`; SRC `ub_notes`=`Accepted` |
| `map_draft` → `final` (bbox→full segmentation) | operator: Accepted | label `DS/lms/<case>.nii.gz`; case ID appended to `DS/manifest.txt`; SRC `ub_notes`=`Accepted`; shared `ub_notes`=`Accepted …` in the next outbound pack |
| `map_draft` → `capestart_review` (bbox→full segmentation) | operator: needs CapeStart | map to `OF/feedback_ub/<case>.seg.nrrd`; shared `ub_notes`=`Revise …` |

Rows are never deleted from SRC or the shared sheet. A case is counted only once it is in `DS/manifest.txt` with its label in `DS/lms/`.
