# wf-capestart build tasks

Tasks to make `/home/ub/code/capestart/WORKFLOW.md` runnable. Each task has
its issue table. Status: `open` (fix agreed, not done), `ruling` (operator
decides), `done`. The operator gives the final word on every `ruling` row and
on the task order.

Order: T1–T4 are design (doc only); T5–T7 code after T1–T4 are ruled; T8 is
the shared runner from `/home/ub/code/agent/spec/always_on_plan.md` (M1–M3).

## T1 Work log (bookkeeping)

Purpose: days in state per case (A5), and the date a case entered its state.

| ID | Issue | Evidence | Proposed fix | Status |
|---|---|---|---|---|
| T1.1 | What to build for state history | `/home/ub/code/capestart/WORKFLOW.md:39-40` `capestart_review` ends on "returned", which needs a return detected against the handoff; no returned map has ever existed | A: append-only `/s/agent_rw/always_on/wf-capestart/events.jsonl` (`ts, case_id, round, event, evidence, sha256, source`), `cases.tsv` rebuilt from it; at handoff record what already exists on the return side, detect a return by a new or changed file there; consume each verdict once per reviewed map; round increments per Revise; waiting time starts at actual handoff / B: `cases.tsv` with `state, since, updated`, rewritten in place; `since` blank on first run | ruling |
| T1.2 | First-run backfill must not invent waiting times | `/home/ub/code/capestart/handoffs/20261125T025923Z-capestart-nni-return.md:27` documents the send for the six batch-1 cases; other Insync mtimes are not handoff dates | date the six from the handoff; all others unknown; A: `source=backfill` is an allowed value, observation time kept apart from handoff time | open |

## T2 Case-state rules

| ID | Issue | Evidence | Proposed fix | Status |
|---|---|---|---|---|
| T2.1 | All 24 legacy folders hold boxes (.mrk.json + .mrml + .png); six batch-1 cases have maps in `feedback_ub`, the other 18 have maps in `seg_batch2`, so a boxes-first rule misassigns all 24 | `/s/insync/capestart/bones/segmentations/CV_00000317`; `/s/insync/capestart/bones/feedback_ub/`; `/s/agent_rw/tmp/capestart_bone_nninteractive_20261122/queue/seg_batch2/REVIEW.md:3`; `/home/ub/code/capestart/WORKFLOW.md:45-47` | rank `capestart_review` (map in feedback_ub; the six batch-1 cases) > `map_draft` (the 18 batch-2 cases) > `boxes_returned`; boxes_returned = ≥1 `.mrk.json` and no `<case>.seg.nrrd`, scene files allowed | open |
| T2.2 | Empty or misplaced return passes A4; one legacy ROI has size `[0,0,0]`; 0 of the 24 batch-3 IDs have a return folder yet a directory check could pass | `/s/insync/capestart/bones/segmentations/CV_00001990/L_1.mrk.json:15`; `/home/ub/code/capestart/WORKFLOW.md:25` | per ID in the batch workbook, require a readable non-empty `<case>.seg.nrrd`; boxes in a batch-3+ folder are flagged as off-rule (`WORKFLOW.md:16`); flag stray files separately; report missing IDs before any chaser | open |
| T2.3 | `map_draft` names the batch-2 maps' location, which is prunable scratch | `/s/agent_rw/tmp/capestart_bone_nninteractive_20261122/queue/seg_batch2/`; `/home/ub/code/capestart/WORKFLOW.md:46` | A: move the 18 maps to `/t/datasets/bonescv/segmentations/` and point `map_draft` there / B: keep them in scratch until placed in feedback_ub (stream closes when empty) | ruling |
| T2.4 | Proposed and shared overlap (all 24 of 2026-12-02); old proposal dirs could reopen a rejected case | `/s/agent_rw/assets/capestart/proposal/bones/2026-12-02/images`; `/home/ub/code/annotation_tools/handoffs/20261124T233351Z-capestart-nni-bonescv.md:26` | precedence final > shared > proposed; a proposal directory alone cannot reopen a rejected case or satisfy A6 | open |
| T2.5 | Accepted case has no state until filed | `/home/ub/code/capestart/run/file_case.py` only prints a reminder | state `accepted_awaiting_filing` | open |
| T2.7 | `/s/insync/capestart/bones/images` holds 128 CTs: 24 returned folders, 24 batch 3, and 80 shared 2026-11-13 (all in the sheet `cases` tab; 14 marked `CS` with no return folder, 4 `UB`, 62 blank) | `/s/insync/capestart/bones/images`; shared sheet `cases` tab | ruled 2026-12-05: the 80 are the rest of the CapeStart batch → `with_capestart`; the brief flags a `CS` mark with no return folder | done |
| T2.8 | CV_00000063, CV_00000417, CV_00001553, CV_00007473 are marked `UB`; three have operator maps in DS, one has none | `/t/datasets/bonescv/segmentations/`; shared sheet `annotated` | ruled 2026-12-05: `UB` = operator finishes the case → `with_operator` until a verdict | done |
| T2.9 | Proposal folder holds 20 CTs, 15 shared; the other 5 stay proposed forever | `/s/agent_rw/assets/capestart/proposal/bones/2026-11-24/images`; `/t/datasets/bonescv/AGENTS.md:41` | trash proposal CT copies after sharing; the 5 unshared get an explicit decision per CT | open |

## T3 Verdict source

| ID | Issue | Evidence | Proposed fix | Status |
|---|---|---|---|---|
| T3.1 | Two verdict homes: shared sheet `ub_notes` vs DS batch review workbook; the inspected workbook describes CT selection and its 20 IDs have zero overlap with the 18 batch-2 maps | `/home/ub/code/capestart/AGENTS.md:117`; `/t/datasets/bonescv/spreadsheets/capestart_bone_batch_20_2026-11-24_review.xlsx:2` | one home: shared sheet `ub_notes`, matched by case ID; the review record rule stays until the operator changes it | ruling |
| T3.2 | Verdict does not name the map version accepted (`CV_00011169` has distinct operator and feedback maps) | `/home/ub/code/capestart/AGENTS.md:127`; `/home/ub/code/capestart/run/file_case.py:38` | the filing tool prints path, mtime and sha256 of the map; the operator's `--apply` is the confirmation; no hash stored at scan time | open |
| T3.3 | `ub_notes` holds free text | `/home/ub/code/capestart/.spec/SPREADSHEETS.md` § Shared CapeStart sheet | per the sheet rules: first word `Accepted` / `Revise`, any case; misplaced verdict words reported | open |

## T4 Milestones and checks

| ID | Issue | Evidence | Proposed fix | Status |
|---|---|---|---|---|
| T4.1 | A3/A6 need files + a reply; runner allows one check; a blanket "all 18" overrides per-case review incl. flagged maps | `/home/ub/code/agent/spec/always_on_plan.md:86`; `/s/agent_rw/tmp/capestart_bone_nninteractive_20261122/queue/seg_batch2/REVIEW.md:20` | split into prepare (ai, file check) and place/approve (human, reply); record approved cases and map versions, take a batch-specific go, prepare privately, then verify placement and send | open |
| T4.2 | Generic reply (`ok`, `sent`) can close the wrong item; the mailbox accepts any sender | `/home/ub/code/capestart/WORKFLOW.md:23,24,27`; `/home/ub/code/agent/spec/always_on_agents.md:71` | unique one-word reply such as `reply:batch2-ok`, accepted only from the operator's reply channel; settle in T8 | open |
| T4.3 | A7 counts manifest lines; duplicates or missing labels count; the live count is 2 manifest IDs with matching CT + labels | `/t/datasets/bonescv/manifest.txt:1`; `/home/ub/code/capestart/WORKFLOW.md:28` | count distinct `bonescv_` IDs with both `images/` and `lms/` files | open |
| T4.4 | Unset `<N>`, chaser days, `<K>`, deadline make silence meaningless | `/home/ub/code/capestart/WORKFLOW.md:9,26,27,51-54` | operator sets the values; the brief reports a block once when it appears and once when it clears | ruling |
| T4.6 | No task produces an eligible A6 proposal; a blank `annotated` cell can coexist with exclusion notes | `/t/datasets/bonescv/AGENTS.md:39`; `/home/ub/code/capestart/AGENTS.md:103`; `/home/ub/code/capestart/WORKFLOW.md:27` | assign proposal preparation; apply the pending-sheet and one-patient rules; check the current batch's CTs, previews and sheet before approval | open |
| T4.7 | Who prepares draft maps from future box returns; A4 can pass on boxes while acceptance needs a map | `/home/ub/code/capestart/WORKFLOW.md:16,25` | ruled 2026-12-05: CapeStart returns full segmentations; boxes only in legacy batches 1–2, operator makes their maps | done |
| T4.8 | A7 can still ignore P1: 72 of the 110 public cases are myeloma and the FP/FN reference is undecided | `/t/datasets/bonespublic/HANDOFF.md:9`; `/home/ub/code/capestart/WORKFLOW.md:29,50` | operator rules the audit reference and eligible cases before the A7 count changes | ruling |

## T5 `run/case_states.py` (scan)

Not written. Builds the T1 state store from T2/T3 rules. Starts after T1–T4 are ruled.

| ID | Issue | Evidence | Proposed fix | Status |
|---|---|---|---|---|
| T5.1 | Verdict lives in a Google Sheet; the folder holds a 215-byte pointer; the existing reader looks for `Source Image`, this project specifies `path` | `/s/insync/capestart/bones/bone_mets_moderate_burden_100.gdsheet:1`; `/home/ub/code/capestart/spreadsheet_download.py:75`; `/home/ub/code/capestart/AGENTS.md:65` | confirm read access before T3 (token `/s/agent_rw/secrets/google/drusmanbashir/gmail_rw.json` has the spreadsheets scope); read the `cases` tab by header; on failure keep the last good scan and suppress dependent actions | open |
| T5.2 | `candidate` reads a legacy .xls; xlrd is not in the agent env; A1 omits candidates and proposal-only cases | `/home/ub/code/capestart/WORKFLOW.md:36` | drop `candidate` from the scan; define the full input ID set | open |
| T5.3 | Shared files use `CV_` IDs, manifest entries use `bonescv_`; a raw join gives missing or duplicate rows | `/home/ub/code/capestart/WORKFLOW.md:22,41`; `/t/datasets/bonescv/AGENTS.md:9` | normalise both prefixes before joining; one row per case; same result on an unchanged rescan | open |

## T6 `run/file_case.py` (database update)

Draft, unverified.

| ID | Issue | Evidence | Proposed fix | Status |
|---|---|---|---|---|
| T6.6 | Is a filing tool needed at all, or does the operator/session file by hand? Filing is outside the runner's write permissions either way | `/home/ub/code/agent/spec/always_on_agents.md:106` | operator decides; not a prerequisite for the scanner | ruling |
| T6.7 | Filing moves the shared folder and trashes the shared CT, but that tree is read-only for the agent | `/home/ub/code/capestart/WORKFLOW.md:12` | filing is an operator/session action; the runner only prepares instructions | ruling |
| T6.1 | Files whatever map is present, not the accepted one | `/home/ub/code/capestart/run/file_case.py:38` | print path, mtime, sha256; require `--apply` (see T3.2) | open |
| T6.2 | Unions every segment into lesion; no live map has an anatomy segment (names `S_n`, `M_n`, `L_n`, `Segment_1`, bone lesion), so a name rule would reject valid maps | `/t/datasets/bonescv/segmentations/CV_00011169.seg.nrrd:18`; `/s/agent_rw/tmp/capestart_bone_nninteractive_20261122/queue/to_seg_nrrd.py:31` | A: delete the row, maps are lesion-only / B: at acceptance identify the lesion segments or confirm the whole map is lesion-only | ruling |
| T6.3 | Empty mask is filed | `/home/ub/code/capestart/run/file_case.py:26` | fail on empty | open |
| T6.4 | Staging and rollback exist; only a hard kill is uncovered; a retry stops at the first completed case and never reaches later ones; sheet updates are only printed | `/home/ub/code/capestart/run/file_case.py:50,72-95,97`; `/home/ub/code/capestart/AGENTS.md:133` | resume verified matching outputs case by case, stop on conflicting content; keep sheet updates and shared-folder cleanup visibly pending until confirmed | open |
| T6.5 | Cropped Slicer mask rejected; no cropped mask observed | `/home/ub/code/capestart/run/file_case.py:20`; `/t/datasets/bonescv/AGENTS.md:10` | A: delete until one appears / B: pad only when the crop origin maps to integer CT voxel indices within tolerance, else keep the geometry error | ruling |
| T6.8 | Default map path exists for no live case; the shared copy of the feedback map lingers | `/home/ub/code/capestart/run/file_case.py:38` | make `--seg` required; trash the feedback_ub copy on filing | open |

## T7 `run/email_draft.py` + `emails/`

Draft; draft path untested; rows open.

| ID | Issue | Evidence | Proposed fix | Status |
|---|---|---|---|---|
| T7.3 | Keep this tool? Gmail draft creation is outside the runner's write permissions | `/home/ub/code/agent/spec/always_on_agents.md:106` | ruled 2026-12-05: kept; the runner prepares chasers and replies, each sent only on operator approval from drusmanbashir@gmail.com | done |
| T7.1 | Takes the first "Next batch" thread; may reply in the wrong one | `/home/ub/code/capestart/run/email_draft.py:29,67` | fail unless exactly one matching thread; no thread id in tracked files; offline preview stays offline | open |
| T7.2 | Template subject never reaches the draft; preview Cc differs from the real draft | `/home/ub/code/capestart/run/email_draft.py:68,73` | delete subject from templates; real drafts print actual To, Cc and subject | open |
| T7.4 | Plain-text part keeps HTML entities | `/home/ub/code/capestart/run/email_draft.py` | `html.unescape` after stripping tags | open |

## T9 Email record and chasers

Rules: `/home/ub/code/capestart/WORKFLOW.md` § Rules (email record, chasers, weekly update).

| ID | Issue | Evidence | Proposed fix | Status |
|---|---|---|---|---|
| T9.1 | Mail reader: CapeStart threads only, drusmanbashir account; gorlani123 copies of the same message appear in the threads | `/home/ub/code/agent/agent/pa/run/read_emails.py`; thread "Next batch" 2026-11-27 (gorlani123 and drusmanbashir copies) | query `from:capestart.com OR to:capestart.com` on the drusmanbashir token; skip messages from gorlani123 | open |
| T9.2 | Interpreting a request into a task needs a model; a wrong close hides a debt | `/home/ub/code/agent/spec/always_on_plan.md` §1 (agent never grades its own work) | the model opens and closes tasks only with a quoted message or a file path as evidence; the brief shows each change with its quote | open |
| T9.3 | First scan must find the open items in the 2026-11-25 and 2026-12-02/03 emails | "Next batch" thread | expected tasks: CS setup summary before starting (11-25); CS six batch-1 cases (11-25); CS update after five batch-3 cases with hands-on time per case (12-03); CS VM ready notice (Rufus, 12-03); UB start date and approval of the revised cost estimate (Finney, 12-02) | open |
| T9.4 | Chase dates are unset | `/home/ub/code/capestart/WORKFLOW.md` § Open questions | operator sets the default days before a chaser | ruling |
| T9.5 | Weekly update not yet requested from CapeStart | none in the threads | one email asking for a weekly update, sent on operator approval | open |

## T8 Shared runner (plan M1–M3)

| ID | Issue | Evidence | Proposed fix | Status |
|---|---|---|---|---|
| T8.1 | §7 rulings 1, 3, 5 unanswered (rulings 2 and 4 are settled: workflow docs per domain folder; first agent is wf-capestart) | `/home/ub/code/agent/spec/always_on_plan.md` §7 | operator answers before M1 | ruling |
| T8.2 | M0 spec amendments not applied | `/home/ub/code/agent/spec/always_on_plan.md` § Spec changes | apply after T8.1 | open |
| T8.3 | Neither M1–M3 nor T8.1–T8.2 registers or schedules `wf-capestart` | `/home/ub/code/agent/spec/always_on_plan.md:41` | after the shared runner exists, add registration and schedule; verify one changed run, one silent repeat, one failed-input run | open |
