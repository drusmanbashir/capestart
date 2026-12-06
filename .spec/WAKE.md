# wf-capestart wake

One wake per day: `run/wake.py --root <world root> --now <ISO time> --model <adapter:model>`. Real runs use the live paths; the simulator passes its sandbox root and clock (`.spec/HARNESS_TESTS.md` step 4).

## Principle
Code does everything that can be checked. The model only reads new CapeStart messages and records obligations through the MCP tools below, which validate every call. A weak model can at worst miss or mis-word a task. It cannot invent evidence, close a task without proof, change a case state or send mail.

## Steps
1. Scan (code): case states, change log and sheet raises from folders, sheet and manifest, per `WORKFLOW.md` § Case states, `.spec/SPREADSHEETS.md` § Shared CapeStart sheet and the `open` rows of T1, T2, T3, T5 and T10 in `.spec/BUILD_TASKS.md`.
2. Mail intake (code): new messages since the cursor, scoped and deduplicated per T9.1, T10.8, T10.9.
3. Model step: the model handles each new message with the MCP tools, then stops.
4. Due work (code): chaser drafts for overdue CS tasks (`emails/` templates), pending-work reminder every 3 days, brief composed only on change or reminder day, weekday delivery (weekend items in Monday's brief). Output channel: a file in the sim; Telegram live.

## MCP tools (stdio server `run/wake_mcp.py`)
| Tool | Validation (a failed call returns the reason; the model may retry) |
|---|---|
| `list_new_messages()` | – |
| `list_open_tasks()` | – |
| `open_task(message_id, owner, what, quote, due)` | message is in this wake's new set; `quote` is verbatim in its body (whitespace-normalised); owner `CS` or `UB`; `due` ISO date not before the message, or null; no open task with the same source message and quote |
| `close_task(task_id, quote, message_id \| path)` | task open; evidence later than the task's source; a message from the owing side with `quote` verbatim in it, or an existing file under the shared folder |
| `skip_message(message_id, reason)` | message is in the new set |

Every new message must be opened, closed against or skipped. A message left unhandled when the model stops is listed in the brief, so nothing is lost.

## Model adapters
`claude:<model id>` (`claude -p`, subscription login, API keys stripped), `codex:<slug>[@effort]` (`codex exec`), `oss:<ollama model>` (`codex exec --oss --local-provider ollama`). Each wake records input, cache-read, cache-write and output tokens and wall time.

## Bench
`run/sim_capestart.py bench --models <list> --scenarios <list>`: per model, task-field PASS rate against the oracle, rejected tool calls, unhandled messages, tokens and wall time. The operator picks the cheapest model that is reliable.

Rounds: after each bench, Codex Astra (read-only) reviews every failed check and classifies it as an agent fault (the model misread a message the tools and prompt made clear) or a harness fault (unclear tool contract, missing validation, misleading prompt, wrong oracle). Harness faults are fixed, then the bench reruns. No round cap. Rounds stop only when the review shows beyond reasonable doubt that the harness is well designed and not over-designed, and every remaining failure is the agent's incapability: the same failure recurs across reruns, a stronger model passes the same check with the same tools and prompt, and the review names no harness change that would help without adding rules for one case. The operator then picks the model.
