# wf-capestart build tasks

Tasks to make `/home/ub/code/capestart/WORKFLOW.md` runnable. Each task has
its issue table. Status: `open` (fix agreed, not done), `ruling` (operator
decides), `done`. The operator gives the final word on every `ruling` row and
on the task order.

Order: T1–T4 are design (doc only); each task starts when its own inputs are
settled, not when all earlier tasks are ruled. T5–T7 are code. T8 is the
shared runner from `/home/ub/code/agent/spec/always_on_plan.md` (M1–M3); T9
joins runner integration.

## T1 Work log (bookkeeping)

Purpose: days in state per case (A5), and the date a case entered its state.

| ID | Issue | Evidence | Proposed fix | Status |
|---|---|---|---|---|
| T1.1 | State history must keep state changes, handoffs and verdicts; a three-column snapshot loses verdict history, and repeated `Revise` text alone cannot establish a new verdict on a corrected map | /home/ub/code/capestart/WORKFLOW.md:39-40 `capestart_review` ends on "returned", which needs a return detected against the handoff; no returned map has ever existed; /home/ub/code/capestart/.spec/SPREADSHEETS.md:36 | one small append-only change log `/s/agent_rw/always_on/wf-capestart/events.jsonl` (`ts, case_id, round, event, evidence, sha256, source`) recording state changes, actual handoffs and verdicts against the reviewed map; `cases.tsv` rebuilt from it; at handoff record what already exists on the return side, detect a return by a new or changed file there; consume each verdict once per reviewed map; when the verdict cell is unchanged require fresh review evidence; round increments per Revise; waiting time starts at actual handoff | open |
| T1.2 | First-run backfill must not invent waiting times, and must not discard recorded share dates; A4 dates batch 3 to 2026-12-02 while the release note and all 24 batch-workbook rows say 2026-12-03 | `/home/ub/code/capestart/handoffs/20261125T025923Z-capestart-nni-return.md:27` documents the send for the six batch-1 cases; other Insync mtimes are not handoff dates; /home/ub/code/capestart/WORKFLOW.md:28; `/s/agent_rw/assets/capestart/proposal/bones/2026-12-02/bone_cases.xlsx:3`; `/t/datasets/bonescv/spreadsheets/capestart_bone_batch_24_2026-12-03.xlsx:2` | date the six from the handoff and batch 3 as shared 2026-12-03 (A4 in WORKFLOW.md reads 2026-12-02 and must read 2026-12-03); backfill each specific transition from its own evidence; a share date cannot date a later correction handoff or radiologist review; transitions without evidence stay unknown; `source=backfill` is an allowed value, observation time kept apart from handoff time | open |

## T2 Case-state rules

| ID | Issue | Evidence | Proposed fix | Status |
|---|---|---|---|---|
| T2.1 | Legacy rules apply to batches 1–2 only: all 24 legacy folders hold boxes (.mrk.json + .mrml + .png); six batch-1 cases have maps in `feedback_ub`, the other 18 have maps in `seg_batch2`, so a boxes-first rule misassigns all 24; feedback-map presence is not the actual handoff, and an old feedback copy can mask a newly returned correction | `/s/insync/capestart/bones/segmentations/CV_00000317`; `/s/insync/capestart/bones/feedback_ub/`; `/s/agent_rw/tmp/capestart_bone_nninteractive_20261122/queue/seg_batch2/REVIEW.md:3`; /home/ub/code/capestart/WORKFLOW.md:43,45-47,51; `/home/ub/code/capestart/handoffs/20261125T025923Z-capestart-nni-return.md:27` | rank `capestart_review` (map in feedback_ub; the six batch-1 cases) > `map_draft` (the 18 batch-2 cases) > `boxes_returned`; boxes_returned = ≥1 `.mrk.json` and no `<case>.seg.nrrd`, scene files allowed; apply these rules to batches 1–2 only; CapeStart's clock starts on confirmed handoff; a new return for the round enters `rad_review` even while the feedback copy remains | open |
| T2.2 | Empty or misplaced return passes A4; one legacy ROI has size `[0,0,0]`; 0 of the 24 batch-3 IDs have a return folder yet a directory check could pass | `/s/insync/capestart/bones/segmentations/CV_00001990/L_1.mrk.json:15`; `/home/ub/code/capestart/WORKFLOW.md:25` | per ID in the batch workbook, require a readable non-empty `<case>.seg.nrrd`; boxes in a batch-3+ folder are flagged as off-rule (`WORKFLOW.md:16`); flag stray files separately; report missing IDs before any chaser | open |
| T2.3 | `map_draft` names the batch-2 maps' location, which is prunable scratch | `/s/agent_rw/tmp/capestart_bone_nninteractive_20261122/queue/seg_batch2/`; /home/ub/code/capestart/WORKFLOW.md:46; /home/ub/code/capestart/AGENTS.md (operator's own-segmentation home) | move the 18 maps to `/t/datasets/bonescv/segmentations/`, the operator's own-segmentation home, and point `map_draft` there | open |
| T2.4 | Proposed and shared overlap (all 24 of 2026-12-02); old proposal dirs could reopen a rejected case | `/s/agent_rw/assets/capestart/proposal/bones/2026-12-02/images`; `/home/ub/code/annotation_tools/handoffs/20261124T233351Z-capestart-nni-bonescv.md:26` | precedence final > shared > proposed; a proposal directory alone cannot reopen a rejected case or satisfy A6 | open |
| T2.5 | Accepted case has no state until filed | `/home/ub/code/capestart/run/file_case.py` only prints a reminder | state `accepted_awaiting_filing` | open |
| T2.7 | `/s/insync/capestart/bones/images` holds 128 CTs: 24 returned folders, 24 batch 3, and 80 shared 2026-11-13 (all in the sheet `cases` tab; 14 marked `CS` with no return folder, 4 `UB`, 62 blank); `CS` without a return is an expected waiting state; a CapeStart return on a non-`CS` row is the converse anomaly | `/s/insync/capestart/bones/images`; shared sheet `cases` tab; /home/ub/code/capestart/.spec/SPREADSHEETS.md:27 | ruled 2026-12-05: 76 of the 80 are with CapeStart (62 blank + 14 `CS`) → `with_capestart`; the 4 `UB` are with the operator; the brief flags a `CS` mark with no return folder, informational only; an owner mismatch is raised separately and the return is still processed | done |
| T2.8 | CV_00000063, CV_00000417, CV_00001553, CV_00007473 are marked `UB`; three have operator maps in DS, one has none | `/t/datasets/bonescv/segmentations/`; shared sheet `annotated` | ruled 2026-12-05: `UB` = operator finishes the case → `with_operator` until a verdict | done |
| T2.9 | Proposal folder holds 20 CTs, 15 shared; the five unshared have recorded selection decisions: three are among the seven recorded rejects, two among the 13 accepts | `/s/agent_rw/assets/capestart/proposal/bones/2026-11-24/images`; `/t/datasets/bonescv/AGENTS.md:41`; `/home/ub/code/annotation_tools/handoffs/20261124T233351Z-capestart-nni-bonescv.md:26`; `/t/datasets/bonescv/spreadsheets/capestart_bone_batch_20_2026-11-24_review.xlsx:10` | trash proposal CT copies after sharing; apply the recorded selection outcomes to the five; reconcile why the two approved CTs were never shared before acting; no repeat decisions requested | open |
| T2.10 | After `Revise` and before handoff the case has a verdict, so it leaves `rad_review`, but CapeStart has nothing new to act on | /home/ub/code/capestart/WORKFLOW.md:43,46 | show revision awaiting operator handoff; suppress CapeStart chasers until the handoff is confirmed | open |

## T3 Verdict source

| ID | Issue | Evidence | Proposed fix | Status |
|---|---|---|---|---|
| T3.1 | The shared sheet already defines the current verdict; the inspected DS batch workbook records CT selection, its 20 IDs have zero overlap with the 18 batch-2 maps, and its decisions cannot authorize segmentation filing | /home/ub/code/capestart/AGENTS.md:117; /home/ub/code/capestart/.spec/SPREADSHEETS.md:28; `/t/datasets/bonescv/spreadsheets/capestart_bone_batch_20_2026-11-24_review.xlsx:3` | the scan uses shared sheet `ub_notes`, matched by case ID; the DS review record is kept as required | open |
| T3.2 | Verdict does not name the map version accepted (`CV_00011169` has distinct operator and feedback maps); a hash printed during `--apply` cannot prove it belongs to the map the operator reviewed | /home/ub/code/capestart/AGENTS.md:127; /home/ub/code/capestart/run/file_case.py:38,55 | capture case, path and sha256 at approval; the filing tool verifies them before moving anything and prints path, mtime and sha256; a changed map requires fresh approval; no hash stored at scan time | open |
| T3.3 | `ub_notes` holds free text | `/home/ub/code/capestart/.spec/SPREADSHEETS.md` § Shared CapeStart sheet | per the sheet rules: first word `Accepted` / `Revise`, any case; misplaced verdict words reported | open |

## T4 Milestones and checks

| ID | Issue | Evidence | Proposed fix | Status |
|---|---|---|---|---|
| T4.1 | A3/A6 need files + a reply; runner allows one check; a blanket "all 18" overrides per-case review incl. flagged maps | `/home/ub/code/agent/spec/always_on_plan.md:86`; `/s/agent_rw/tmp/capestart_bone_nninteractive_20261122/queue/seg_batch2/REVIEW.md:20` | split into prepare (ai, file check) and place/approve (human, reply); record approved cases and map versions, take a batch-specific go, prepare privately, then verify placement and send | open |
| T4.2 | A batch-specific word still permits an old approval to be reused after the pack changes; generic reply (`ok`, `sent`) can close the wrong item; the mailbox accepts any sender; mailbox text alone is not consent | /home/ub/code/capestart/WORKFLOW.md:23,24,27; /home/ub/code/agent/spec/always_on_agents.md:71,78 | accept an operator reply for one outstanding batch action and its listed cases and map versions, as a unique one-word reply such as `reply:batch2-ok` from the operator's reply channel only; consume it once; settle in T8 | open |
| T4.3 | A7 counts manifest lines; duplicates or missing labels count; the live count is 2 manifest IDs with matching CT + labels | `/t/datasets/bonescv/manifest.txt:1`; `/home/ub/code/capestart/WORKFLOW.md:28` | count distinct `bonescv_` IDs with both `images/` and `lms/` files | open |
| T4.4 | A5 asks for cases per week but tests elapsed days, so the same throughput can coexist with very different waits; unset `<N>`, chaser days, `<K>`, deadline make silence meaningless | /home/ub/code/capestart/WORKFLOW.md:9,26,27,29,51-55 | operator sets the maximum acceptable days a case may sit in `rad_review` and the active-case count `<K>` for A6 (existing active-case definition); an unknown entry date is reported explicitly; the brief reports a block once when it appears and once when it clears | ruling |
| T4.6 | The runner cannot write the proposal directory; no task produces an eligible A6 proposal; a blank `annotated` cell can coexist with exclusion notes; the approved copy, batch workbook and DS sheet update have no assigned execution step | `/t/datasets/bonescv/AGENTS.md:39`; /home/ub/code/capestart/AGENTS.md:103,107,111; /home/ub/code/capestart/WORKFLOW.md:27; /home/ub/code/agent/spec/always_on_agents.md:106 | apply the pending-sheet and one-patient rules; check the current batch's CTs, previews and sheet before approval; the operator session does proposal placement and approved sharing; the runner verifies the resulting CTs and both sheet updates | open |
| T4.7 | Who prepares draft maps from future box returns; A4 can pass on boxes while acceptance needs a map | `/home/ub/code/capestart/WORKFLOW.md:16,25` | ruled 2026-12-05: CapeStart returns full segmentations; boxes only in legacy batches 1–2, operator makes their maps | done |
| T4.8 | A7 can still ignore P1: 72 of the 110 public cases are myeloma and the FP/FN reference is undecided | `/t/datasets/bonespublic/HANDOFF.md:9`; `/home/ub/code/capestart/WORKFLOW.md:29,50` | operator rules the audit reference and eligible cases before the A7 count changes | ruling |
| T4.9 | No milestone raises the ruled cost decision after 30–50 more returns; A6 can propose further work without surfacing it | /home/ub/code/capestart/WORKFLOW.md:30,65 | count distinct newly returned cases from the decision date, exclude repeat corrections, raise the cost review at 30; continuation is the operator's | open |

## T5 `run/case_states.py` (scan)

Not written. Builds the T1 state store from T2/T3 rules. Starts when its T1–T4 inputs are settled.

| ID | Issue | Evidence | Proposed fix | Status |
|---|---|---|---|---|
| T5.1 | Verdict lives in a Google Sheet; the folder holds a 215-byte pointer; the existing reader looks for `Source Image`, this project specifies `path` | `/s/insync/capestart/bones/bone_mets_moderate_burden_100.gdsheet:1`; `/home/ub/code/capestart/spreadsheet_download.py:75`; `/home/ub/code/capestart/AGENTS.md:65` | confirm read access before T3 (token `/s/agent_rw/secrets/google/drusmanbashir/gmail_rw.json` has the spreadsheets scope); read the `cases` tab by header; on failure keep the last good scan and suppress dependent actions | open |
| T5.2 | `candidate` reads a legacy .xls and xlrd is not in the agent env; dropping the state changes an explicit workflow state; A1 omits candidates and proposal-only cases | /home/ub/code/capestart/WORKFLOW.md:25,36,39 | keep `candidate`; read the DS case sheet with a compatible reader; the input ID set includes eligible candidates and outstanding proposals; removing the state needs an operator ruling | open |
| T5.3 | Shared files use `CV_` IDs, manifest entries use `bonescv_`; a raw join gives missing or duplicate rows | `/home/ub/code/capestart/WORKFLOW.md:22,41`; `/t/datasets/bonescv/AGENTS.md:9` | normalise both prefixes before joining; one row per case; same result on an unchanged rescan | open |
| T5.4 | Reading by header and parsing verdict words leaves most shared-sheet rules unchecked; a bad or duplicate path can attach a valid verdict to the wrong CT | /home/ub/code/capestart/.spec/SPREADSHEETS.md:22,26,32 | check headers, unique unchanged paths, owner, verdict, morphology and the date cutoff; report row, column, value and rule; ignore only the invalid value or the ambiguous row association; continue file-derived updates and retain accepted rows | open |

## T6 `run/file_case.py` (database update)

Draft, unverified.

| ID | Issue | Evidence | Proposed fix | Status |
|---|---|---|---|---|
| T6.6 | Is a filing tool needed at all, or does the operator/session file by hand? Filing is outside the runner's write permissions either way | /home/ub/code/agent/spec/always_on_agents.md:106 | the filing tool is kept as an operator-session tool; not a scanner prerequisite | open |
| T6.7 | Filing moves the shared folder and trashes the shared CT, but that tree is read-only for the agent; the runner's write limit settles who files | /home/ub/code/capestart/WORKFLOW.md:12; /home/ub/code/agent/spec/always_on_agents.md:106 | filing is an operator/session action; the runner only prepares instructions | done |
| T6.1 | Files whatever map is present, not the accepted one | /home/ub/code/capestart/run/file_case.py:38 | verify the path and sha256 captured at approval before moving anything (see T3.2); require `--apply` | open |
| T6.2 | No live map has an anatomy segment (names `S_n`, `M_n`, `L_n`, `Segment_1`, bone lesion), so a name rule would reject valid maps; the filing tool unions every segment into lesion | `/t/datasets/bonescv/segmentations/CV_00011169.seg.nrrd:18`; `/s/agent_rw/tmp/capestart_bone_nninteractive_20261122/queue/to_seg_nrrd.py:31` | maps are lesion-only; the union stays and the concern is dropped | open |
| T6.3 | Empty mask is filed | `/home/ub/code/capestart/run/file_case.py:26` | fail on empty | open |
| T6.4 | Staging and rollback exist; only a hard kill is uncovered; a retry stops at the first completed case and never reaches later ones; the draft tells the operator to write `annotated=capestart` into both sheets, which is invalid in the shared sheet and would overwrite a `UB` assignment | /home/ub/code/capestart/run/file_case.py:50,72-95,97; /home/ub/code/capestart/AGENTS.md:133; /home/ub/code/capestart/.spec/SPREADSHEETS.md:27; `/t/datasets/bonescv/AGENTS.md:30` | resume verified matching outputs case by case, stop on conflicting content; give separate updates per sheet: shared sheet keeps its ownership and records `Accepted`, DS sheet uses the DS vocabulary and fills only missing entries; keep sheet updates and shared-folder cleanup visibly pending until confirmed | open |
| T6.5 | Cropped Slicer mask rejected; no cropped mask observed | /home/ub/code/capestart/run/file_case.py:20; `/t/datasets/bonescv/AGENTS.md:10` | geometry mismatch stays a filing failure; crop support only when a real case appears to verify against | done |
| T6.8 | All four `UB` cases lack a CapeStart return folder; three already have DS maps, one inside its case folder; the default map path exists for no live case; requiring `--seg` alone still fails at the folder check | /home/ub/code/capestart/run/file_case.py:38,41,45; `/home/ub/code/capestart/.spec/BUILD_TASKS.md` T2.8 | make `--seg` required; file the approved `UB` map in place and move a CapeStart folder only when present; the standard return path stays the default for future `CS` cases; trash the feedback_ub copy only after verifying the filed result and the copy's identity | open |

## T7 `run/email_draft.py` + `emails/`

Draft; draft path untested; rows open.

| ID | Issue | Evidence | Proposed fix | Status |
|---|---|---|---|---|
| T7.3 | Keep this tool? Gmail draft creation is outside the runner's write permissions | `/home/ub/code/agent/spec/always_on_agents.md:106` | ruled 2026-12-05: kept; the runner prepares chasers and replies, each sent only on operator approval from drusmanbashir@gmail.com | done |
| T7.1 | Takes the first "Next batch" thread; may reply in the wrong one; a single subject match still fails when two legitimate threads share a subject | /home/ub/code/capestart/run/email_draft.py:29,67; `/home/ub/code/agent/agent/pa/gmail/gmail_agent/read_emails.py:28` | retain the source thread and message IDs with the task and reply into that thread; no thread id in tracked files; offline preview stays offline | open |
| T7.2 | Template subject never reaches the draft; preview Cc differs from the real draft; the chaser template addresses Finney about missing cases even for Rufus's VM commitment | /home/ub/code/capestart/run/email_draft.py:68,73; `/home/ub/code/capestart/emails/chaser.json:3` | delete subject from templates; preview the actual To, Cc, reply subject and task-specific request before approval | open |
| T7.4 | Plain-text part keeps HTML entities | `/home/ub/code/capestart/run/email_draft.py` | `html.unescape` after stripping tags | open |

## T9 Email record and chasers

Rules: `/home/ub/code/capestart/WORKFLOW.md` § Rules (email record, chasers, weekly update).

| ID | Issue | Evidence | Proposed fix | Status |
|---|---|---|---|---|
| T9.1 | Mail reader: CapeStart threads only, drusmanbashir account; gorlani123 copies of the same message appear in the threads; the cited reader defaults to unread inbox mail; filtering out the alternate sender can discard a genuine commitment | `/home/ub/code/agent/agent/pa/run/read_emails.py:99`; thread "Next batch" 2026-11-27 (gorlani123 and drusmanbashir copies) | read received and sent mail with bodies from the approved account; check CapeStart participants per message (`from:capestart.com OR to:capestart.com`); exclude unsent drafts; deduplicate copies by original Message-ID | open |
| T9.2 | Interpreting a request into a task needs a model; a wrong close hides a debt; a quote can repeat the request and an existing file can predate it | /home/ub/code/agent/spec/always_on_plan.md §1 (agent never grades its own work); /home/ub/code/capestart/WORKFLOW.md:18 | record each distinct obligation once; close it only on a later reply or shared file that fulfils that obligation, quoting the reply or naming the file and what it proves; ambiguous items stay open; the brief shows each change with its evidence | open |
| T9.3 | First scan must find the open items in the 2026-11-25 and 2026-12-02/03 emails; the start date and cost approval can be answered separately; five returned maps trigger the progress report but say nothing about hands-on time | "Next batch" thread | expected tasks: CS setup summary before starting (11-25); CS six batch-1 cases (11-25), open for outstanding cases; CS update after five batch-3 cases including hands-on time per case (12-03); CS VM ready notice (Rufus, 12-03); UB start date (Finney, 12-02) and UB approval of the revised cost estimate (Finney, 12-02) tracked as two separate decisions | open |
| T9.4 | Chase dates are unset; a one-off request creates no weekly check, and default chase days alone cannot establish when the first update is missing | /home/ub/code/capestart/WORKFLOW.md:20 § Open questions | operator sets the default days before a chaser and agrees the first weekly-update due date | ruling |
| T9.5 | Weekly update not yet requested from CapeStart; a one-off request creates no weekly check | none in the threads | one email asking for a weekly update, sent on operator approval; each subsequent week check for cases done and hours; one CS task per missed week; chase only overdue CS obligations | open |
| T9.6 | Repeated wakes can draft the same chaser; a reply arriving between draft and approval can make it obsolete; batch `go` and approval to send a particular email are separate decisions | /home/ub/code/capestart/WORKFLOW.md:13,19; /home/ub/code/agent/spec/always_on_agents.md:106 | keep one private pending draft per chase; recheck the thread before sending; bind approval to the exact draft and recipients; send from the approved account in the operator session and record the sent message; a mail-read failure suspends chasing | open |

## T10 Gaps found by the simulator

Source: `/home/ub/code/capestart/run/sim_capestart.py run all --mail local` (scenarios in `/home/ub/code/capestart/sim/scenarios/`). Gaps already carried by another row are not repeated: A2 → T2.2, A16 → T5.2/T4.4, A17 → T4.3/T4.8, H4/A19 → T4.1, H5/A9/A10 chase and weekly dates → T9.4, A13 → T4.9.

| ID | Issue | Evidence | Proposed fix | Status |
|---|---|---|---|---|
| T10.1 | "Brief only on change" does not say which case transitions get a line | `/home/ub/code/capestart/WORKFLOW.md:17`; scenarios H1, H4, H5, A3, A5, A6, A13, A14, A16 | every state change gets a line: new state, case IDs, evidence path; counts when more than five cases share a change | open |
| T10.2 | A pause ("stop after 20 cases") has no release condition; feedback could read as permission to resume | scenario H2; email of 2026-11-17 | a pause is a UB-owned task bound to its batch; only an explicit UB release closes it | open |
| T10.3 | An attached setup plan cannot show what CapeStart actually configured | scenario H3; `/home/ub/code/capestart/.spec/BUILD_TASKS.md` T9.3 | track proposal, setup summary and working handover as three separate CS tasks | open |
| T10.4 | A return with no sheet row has no row number to cite | scenario A3; `/home/ub/code/capestart/.spec/SPREADSHEETS.md` § Shared CapeStart sheet | raise case ID, return path and "row missing"; the file still sets the state | open |
| T10.5 | A corrected return that is byte-identical to the reviewed file looks stale | scenario A5 | compare sha256 with the last reviewed map; an identical file needs a UB reply naming the case before it re-enters `rad_review` | open |
| T10.6 | A new return after the case is filed has no state | scenario A6; `/home/ub/code/capestart/WORKFLOW.md` § Case states | `final` stays; the late file is raised to UB once | open |
| T10.7 | One sheet read cannot tell a deleted row from a failed read | scenario A7 | keep the last good row keys; raise a row missing on two consecutive good reads; a failed read blocks sheet-derived changes for that wake | open |
| T10.8 | A resent copy carries a new Message-ID and becomes a second task | scenario A8 | same sender, same thread, same body within 7 days → one task, listed as a possible duplicate in the brief | open |
| T10.9 | Reading every `@capestart.com` mail turns newsletters and invitations into tasks | scenario A18; RSNA and newsletter emails of 2026-10/11 | tasks only from threads in which the operator has written about the bone dataset; other CapeStart mail is ignored | open |
| T10.10 | A blank `date_added` cannot date itself | scenario A20; `/home/ub/code/capestart/.spec/SPREADSHEETS.md` § Shared CapeStart sheet | take the date from the batch workbook in `/t/datasets/bonescv/spreadsheets/`; if none, report "share date unknown" separately from violations | open |

## T8 Shared runner (plan M1–M3)

| ID | Issue | Evidence | Proposed fix | Status |
|---|---|---|---|---|
| T8.1 | §7 rulings 1, 3, 5 unanswered (rulings 2 and 4 are settled: workflow docs per domain folder; first agent is wf-capestart); SDE data-export permission gates CapeStart M1; a blanket T1–T4 gate delays the scanner for unrelated public-dataset and deadline decisions; T9 is absent from the order | /home/ub/code/agent/spec/always_on_plan.md:151; `/home/ub/code/capestart/.spec/BUILD_TASKS.md` header Order line | gate each task on its own inputs; include T9 in runner integration; operator decides unattended-wake authority, budget and brief time before M1 | ruling |
| T8.2 | M0 spec amendments not applied | /home/ub/code/agent/spec/always_on_plan.md § Spec changes | apply after T8.1 is ruled | open |
| T8.3 | One changed wake, one silent repeat and one failed read never exercise an approved chaser or a complete correction round; neither M1–M3 nor T8.1–T8.2 registers or schedules `wf-capestart` | /home/ub/code/agent/spec/always_on_plan.md:41; `/home/ub/code/capestart/.spec/HARNESS_TESTS.md:12` | after the shared runner exists, add registration and schedule; verify on a simulated clock and copied cases: return → revise → handoff → corrected return, and overdue → draft → approval or intervening reply → silent repeat; plus one failed-input run | open |
