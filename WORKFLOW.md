# capestart — bone lesion dataset via CapeStart
agent: wf-capestart

## Goal
Finalise at least 100 bone-metastasis CTs in `/t/datasets/bonescv/images/` and `/t/datasets/bonescv/lms/` and list them in `/t/datasets/bonescv/manifest.txt`. Only finalised `/t/datasets/bonescv` cases count. `/t/datasets/bonespublic` never counts.
Serves: Barts test-set screening goal (April/May 2027).

## Deadline
Parent goal April/May 2027 `<exact date>`. Bone n = 100 by `<date>`.

## Rules (operator)
- Follow the layout and review cycle in `/home/ub/code/capestart/AGENTS.md`. The shared folder contains `/s/insync/capestart/bones/images/`, `/s/insync/capestart/bones/segmentations/{case_id}/`, `/s/insync/capestart/bones/feedback_ub/` and the sheet. Tutorials are at `/s/insync/capestart/tutorials`. `/s/insync/capestart` and the shared sheet are read-only for the agent.
- Operator review is required for all CapeStart sends. Prepare outbound packs (copies for `/s/insync/capestart/bones/feedback_ub/`, sheet `ub_notes` and an email draft to Finney) only after the operator replies `go <batch>`.
- Only the runner's folder/sheet scan or an operator reply can set a case state.
- Acceptance requires a segmentation map. Record `Accepted` or `Revise` in `ub_notes`.
- CapeStart returns full segmentations (`<case>.seg.nrrd`) only. Boxes exist only in legacy batches 1–2.
- Brief only on change. Stay silent otherwise, except the pending-work reminder.
- Pending-work reminder: every 3 days, the brief lists the operator's pending work (cases in `rad_review`, `map_draft` and `with_operator`, and open UB tasks), each with how long it has waited.
- Email record: each wake reads the CapeStart threads in drusmanbashir@gmail.com (mail to or from `@capestart.com`), read-only. Every request or commitment in them becomes a task in `/s/agent_rw/always_on/wf-capestart/tasks.tsv` (opened, owner CS or UB, what, source message date and sender, chase date, status). A task is marked done only when a later email or a file in the shared folder settles it, and the brief quotes that evidence.
- Chasers: when a CapeStart task passes its chase date unanswered, the agent drafts a chaser in the same thread. Every email goes out only after the operator approves it, and only from drusmanbashir@gmail.com, never gorlani123@gmail.com.
- CapeStart sends a weekly progress update (cases done, hours) every Friday, the first on 2026-12-11. A missing update is a CapeStart task to chase.
- Chase dates: 2 working days after a due date passes; 5 working days after an undated promise; for a promise tied to an event ("after the first five cases"), 2 working days after the scan observes the event. Weekends do not count. A Friday deadline ends at midnight London time.
- A map that changes after `Accepted` returns to `rad_review` until accepted again.
- Tutorials: made by the tutorials workflow (`/home/ub/code/agent/agent/workflows/tutorials/WORKFLOW.md`), which CapeStart uses for its annotator tutorials, for now bone annotation in Slicer. Drafts go in `/s/screencasts/drafts/<tutorial>/`; a final goes only to the folder the operator names for it; naming `/s/insync/capestart/tutorials` is the operator's approval to write there.
- Brief: weekdays at the 10:00 wake, Telegram. Anything due on a weekend (reminder, chaser draft) goes in Monday's brief.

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
| A7 | 100 cases finalised | human | A5 | | `test $(wc -l < /t/datasets/bonescv/manifest.txt) -ge 100` |

## Lanes
A: A2 → A3 · B: A4 (independent). A5 is the only recurring human-time lane.

## Case states
Main stream (all new cases; CapeStart returns full segmentations):
- `candidate` = blank `annotated` field in the case row in `/t/datasets/bonescv/spreadsheets/bone_mets_moderate_burden.xls`.
- `proposed` = CT in a folder under `/s/agent_rw/assets/capestart/proposal/bones/` awaiting approval.
- `with_operator` = `annotated` = `UB` in the shared sheet, no verdict: the operator segments the case.
- `with_capestart` = `annotated` blank (pending) or `CS`, CT in `/s/insync/capestart/bones/images/`, no returned `/s/insync/capestart/bones/segmentations/<case>/<case>.seg.nrrd` and no map in `/s/insync/capestart/bones/feedback_ub/`.
- `capestart_review` = `/s/insync/capestart/bones/feedback_ub/<case>.seg.nrrd` sent for CapeStart to review and correct (after a `Revise`, or a legacy map entering the stream), not yet returned.
- `rad_review` = CapeStart's `/s/insync/capestart/bones/segmentations/<case>/<case>.seg.nrrd` returned, no verdict.
- `final` = case in `/t/datasets/bonescv/manifest.txt`.
- `Accepted` → filed → `final`; `Revise` → map to `/s/insync/capestart/bones/feedback_ub/` → `capestart_review`.

Legacy box stream (batches 1–2 only; closes when empty):
- `boxes_returned` = `/s/insync/capestart/bones/segmentations/<case>/` holds CapeStart boxes (`.mrk.json`), no map yet.
- `map_draft` = operator's nnInteractive map made from the boxes, awaiting the operator's check (batch 2: `/s/agent_rw/tmp/capestart_bone_nninteractive_20261122/queue/seg_batch2/`).
- When the checked map is placed in `/s/insync/capestart/bones/feedback_ub/`, the case joins the main stream at `capestart_review`.

## Open questions
- What are the exact deadline dates?

## Decisions
- 2026-12-05 · Count only finalised `/t/datasets/bonescv` cases. `/t/datasets/bonespublic` never counts. · operator chat
- 2026-12-05 · Shared-folder layout reconciled to `/home/ub/code/capestart/AGENTS.md`. Finney asked to keep to it. · operator chat
- 2026-12-05 · Operator review required for all CapeStart sends. · operator chat
- 2026-12-05 · Cases marked `UB` are finished by the operator. Shared-sheet values follow `/home/ub/code/capestart/.spec/SPREADSHEETS.md` § Shared CapeStart sheet for everyone. · operator chat
- 2026-12-06 · Pending operator work is reminded every 3 days; A5 limit = 3 days in `rad_review`. · operator chat
- 2026-12-06 · Next batch proposed below 10 cases with CapeStart; P1 dropped; weekly update Fridays from 2026-12-11; chasers after 2 working days (dated) or 5 (undated); brief weekdays 07:30 Telegram; unattended daily runs capped at 300k tokens. · operator chat
- 2026-12-06 · Harness bench dropped. Shadow period to 2027-01-07: codex Luna live, a free local model shadows each wake, codex Sol decides conflicts, ledger reviewed every 3 days until the models agree; goal is the free model running the workflow. · operator chat
- 2026-12-06 · Workflow helps create and organise tutorials (now bone annotation in Slicer): drafts in /s/screencasts/drafts/, finals in the folder the operator chooses. · operator chat
- 2026-12-06 · All agents wake daily at 10:00 and sleep when there is no new work; the brief goes out at that wake (replaces 07:30). · operator chat
- 2026-12-05 · The 80 CTs shared 2026-11-13 are the rest of the CapeStart batch. Whether CapeStart continues is decided on cost after 30–50 more returned cases. · operator chat

<!-- status:begin (runner-written) -->
<!-- status:end -->
