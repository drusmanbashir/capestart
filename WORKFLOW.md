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

## Case states
States and moves: `/home/ub/code/capestart/.spec/CASE_STATES.md`.

## Open questions
None.
