# capestart — bone lesion dataset via CapeStart

## Goal
Finalise at least 100 bone-metastasis CTs in `/t/datasets/bonescv/images/` and `/t/datasets/bonescv/lms/` and list them in `/t/datasets/bonescv/manifest.txt`. Only finalised `/t/datasets/bonescv` cases count. `/t/datasets/bonespublic` never counts.
Serves: Barts test-set screening goal (April/May 2027).

## Rules (operator)
- Follow the layout and review cycle in `/home/ub/code/capestart/AGENTS.md`. The shared folder contains `/s/insync/capestart/bones/images/`, `/s/insync/capestart/bones/segmentations/{case_id}/`, `/s/insync/capestart/bones/feedback_ub/` and the sheet. Tutorials are at `/s/insync/capestart/tutorials`. `/s/insync/capestart` and the shared sheet are read-only for the agent.
- Operator review is required for all CapeStart sends. Prepare outbound packs (copies for `/s/insync/capestart/bones/feedback_ub/`, sheet `ub_notes` and an email draft to Finney) only after the operator replies `go <batch>`.
- Only the runner's folder/sheet scan or an operator reply can set a case state.
- Acceptance requires a segmentation map. Record `Accepted` or `Revise` in `ub_notes`.
- CapeStart returns full segmentations (`<case>.seg.nrrd`) only. Boxes exist only in legacy batches 1–2.
- CapeStart mail, chasers, weekly update: `/home/ub/code/capestart/.spec/MAIL.md`.
- A map that changes after `Accepted` returns to `rad_review` until accepted again.
- Tutorials: made by the tutorials workflow (`/home/ub/code/agent/agent/workflows/tutorials/WORKFLOW.md`), which CapeStart uses for its annotator tutorials, for now bone annotation in Slicer. Drafts go in `/s/screencasts/drafts/<tutorial>/`; a final goes only to the folder the operator names for it; naming `/s/insync/capestart/tutorials` is the operator's approval to write there.
- Cases marked `UB` are finished by the operator. Shared-sheet values follow `/home/ub/code/capestart/.spec/SPREADSHEETS.md` § Shared CapeStart sheet for everyone.
- The 80 CTs shared 2026-11-13 are the rest of the CapeStart batch. Whether CapeStart continues is decided on cost after 30-50 more returned cases.

## Milestones
| id | milestone | owner | depends | due | check |
|----|-----------|-------|---------|-----|-------|
| A1 | Case-state scan writes `/s/agent_rw/always_on/wf-capestart/cases.tsv`, one row per case with its state | ai | – | | `/home/ub/code/capestart/case_states.py` exits 0 and every case in `/s/insync/capestart/bones/images`, `/s/insync/capestart/bones/segmentations` and `/t/datasets/bonescv/manifest.txt` has a row |
| A2 | Batch 2 reviewed (18 nnInteractive maps, `/s/agent_rw/tmp/capestart_bone_nninteractive_20261122/queue/seg_batch2/REVIEW.md`) | human | – | | reply:batch2-ok |
| A3 | Batch 2 return pack in place | ai prepares, human go | A2 | | All 18 `<case>.seg.nrrd` present in `/s/insync/capestart/bones/feedback_ub` and reply:sent |
| A4 | Batch 3 returned by CapeStart (24 cases shared 2026-12-03, `/t/datasets/bonescv/spreadsheets/capestart_bone_batch_24_2026-12-03.xlsx`) | human (CapeStart) | – | | Each batch-3 case has `/s/insync/capestart/bones/segmentations/<case>/<case>.seg.nrrd` |
| A5 | Radiologist review keeps pace | human | A1 | every: week | `/s/agent_rw/always_on/wf-capestart/cases.tsv` shows no case in `rad_review` longer than 3 days |
| A6 | Next batch proposed when cases with CapeStart (`annotated` blank or `CS`, not returned) fall below 10 | ai proposes, human approves | A1 | every: week | Proposal folder under `/s/agent_rw/assets/capestart/proposal/bones/` and reply:ok |
| A8 | Bone annotation in Slicer tutorial: draft from the operator's screencasts, final placed | ai drafts, human records and approves | – | | `/s/screencasts/drafts/bone_annotation_slicer/` holds the draft and reply:final <folder> |
| A9 | Bbox→full segmentation: every `box_only` case converted and checked | ai converts, human checks | A1 | | `/s/agent_rw/always_on/wf-capestart/cases.tsv` has no case in `box_only` or `map_draft` |
| A7 | 100 cases finalised | human | A5 | | `test $(wc -l < /t/datasets/bonescv/manifest.txt) -ge 100` |

## Case states
States and moves: `/home/ub/code/capestart/.spec/CASE_STATES.md`.

## Open questions
None.
