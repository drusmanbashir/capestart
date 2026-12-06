"""Replay the wf-capestart world and report authored expectations."""
import argparse
import json
import re
import sys
import tempfile
from datetime import date, datetime, time, timedelta
from time import monotonic
from pathlib import Path
from zoneinfo import ZoneInfo

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "run"), str(REPO), "/home/ub/code/agent"]

from sim.actors import replay
from sim.mail import ActorMail, ADDRESS, checked_send
from sim.oracle import CASE_ID, DAILY, PERSISTENT, Oracle, compare, report, update, verdict
from sim.wake_driver import WakeDriver
from wake_models import TOKEN_FIELDS, model_id
from sim.world import (BASE, CASE, LIVE_SHEET, OF, SHEET, World, FixtureError, SafetyError,
                       fixture_path, json_read, json_write, require, require_safe, sheet_path)

LONDON = ZoneInfo("Europe/London")
UTC = ZoneInfo("UTC")
HISTORY = [f"H{i}" for i in range(1, 7)]
SCENARIOS = HISTORY + [f"A{i}" for i in range(1, 21)]
END_HISTORY = "2026-12-05"
DATA = REPO / "sim/scenarios"
CITATION = re.compile(r"(.+):(\d+)(?:-(\d+))?")
EVENT_ID = re.compile(r"[a-z][a-z0-9_-]{0,59}")
OPERATIONS = {
    "put": {"path", "fixture"}, "remove": {"path"}, "share": {"case_id", "batch", "version"},
    "file": {"case_id", "batch", "version"}, "append": {"row"},
    "edit": {"case_id", "column", "value"}, "mail": {"topic", "text"}, "reply": {"item", "text"},
    "fault": {"kind", "target", "value"},
}


def instant(value):
    at = datetime.fromisoformat(value)
    require(at.utcoffset() is not None, f"event lacks a UTC offset: {value}")
    return at.astimezone(UTC)


def wake(day, wake_time):
    return datetime.combine(date.fromisoformat(day), time.fromisoformat(wake_time), LONDON)


def source_lines(path):
    # This range was checked against the dataset's rule document during authoring.
    if path == "/t/datasets/bonescv/AGENTS.md":
        return 57
    approved = {
        "WORKFLOW.md", "AGENTS.md", ".spec/SPREADSHEETS.md", ".spec/BUILD_TASKS.md",
        "../agent/spec/always_on_plan.md", "../agent/spec/always_on_agents.md",
        "handoffs/20261125T025923Z-capestart-nni-return.md",
        "/s/agent_rw/tmp/capestart_bone_nninteractive_20261122/queue/seg_batch2/REVIEW.md",
    }
    require(path in approved, f"unexpected rule source: {path}")
    return len((REPO / path).read_text().splitlines())


def validate_sources(citations, line_counts):
    require(bool(citations), "missing checkpoint citations")
    for cite in citations:
        match = CITATION.fullmatch(cite)
        require(bool(match), f"invalid source citation: {cite}")
        path, low, high = match.groups()
        if path not in line_counts:
            line_counts[path] = source_lines(path)
        require(1 <= int(low) <= int(high or low) <= line_counts[path],
                f"source line outside document: {cite}")


def load_scenarios(choices):
    cases = {}
    line_counts = {}
    seen = set()
    for label in choices:
        data = json_read(DATA / f"{label}.json")
        require(data["id"] == label, f"scenario ID mismatch: {label}")
        for plan in [data, *data["settings"].get("branches", [])]:
            require({"id", "seed", "start", "end", "wake_time", "settings", "events", "expect",
                     "citations"} <= plan.keys(), f"missing scenario fields: {label}")
            require(LIVE_SHEET not in json.dumps(plan), f"live sheet ID in {label}")
            require(wake(plan["start"], plan["wake_time"]) <= wake(plan["end"], plan["wake_time"]),
                    f"reversed scenario dates: {label}")
            validate_sources(plan["citations"], line_counts)
            for event in plan["events"]:
                eid, args = event["id"], event["args"]
                kind = event["op"]
                require(bool(EVENT_ID.fullmatch(eid)) and eid not in seen, f"duplicate or invalid event ID: {eid}")
                seen.add(eid)
                require(event["actor"] in {"UB", "Finney", "Fixture"} and kind in OPERATIONS
                        and OPERATIONS[kind] <= args.keys(), f"invalid event: {eid}")
                allowed_args = OPERATIONS[kind] | ({"source", "speaker", "settles_sample"} if kind == "mail" else set())
                require(args.keys() <= allowed_args, f"unexpected arguments: {eid}")
                require(wake(plan["start"], plan["wake_time"]) - timedelta(days=1) < instant(event["at"])
                        <= wake(plan["end"], plan["wake_time"]), f"event outside schedule: {eid}")
                if "case_id" in args:
                    require(bool(CASE.fullmatch(args["case_id"])), f"bad case reference: {eid}")
                if "source" in args:
                    require(bool(re.fullmatch(r"E(?:0[1-9]|[1-3][0-9]|4[0-3])", args["source"])),
                            f"invalid corpus index: {eid}")
                if "path" in args:
                    path = Path(args["path"])
                    require_safe(path.parts and not path.is_absolute() and ".." not in path.parts,
                                 f"invalid actor path: {eid}")
            for checkpoint in plan["expect"]:
                require(plan["start"] <= checkpoint["date"] <= plan["end"], f"checkpoint outside schedule: {label}")
                require(checkpoint.keys() <= {"date", "citations", "gap", "world", *PERSISTENT, *DAILY},
                        f"unknown checkpoint field: {label} {checkpoint['date']}")
                validate_sources(checkpoint["citations"], line_counts)
                for field, gap in checkpoint.get("gap", {}).items():
                    require("." in field and gap["issue"] and gap["fix"], f"undelimited design gap: {label}")
                    validate_sources(gap["evidence"], line_counts)
        cases[label] = data
    return cases


def ordered(events):
    return sorted(events, key=lambda event: instant(event["at"]))


def history(scenarios):
    sources = [scenarios[label] for label in HISTORY]
    return {
        "id": "history", "start": sources[0]["start"], "end": END_HISTORY,
        "wake_time": "23:30", "seed": {"name": "october-empty", "inventory": [], "initial": {}},
        "settings": {"timezone": str(LONDON)},
        "events": ordered([event for source in sources for event in source["events"]]),
        "expect": sorted([{**frame, "scenario": source["id"]} for source in sources
                          for frame in source["expect"]], key=lambda frame: frame["date"]),
        "citations": list(dict.fromkeys(cite for source in sources for cite in source["citations"])),
    }


def plans_for(scenarios, selected):
    plans = []
    history_selected = [label for label in selected if label in HISTORY]
    if history_selected:
        full = history(scenarios)
        if selected == SCENARIOS:
            plans.append(full)
        else:
            through = max(scenarios[label]["end"] for label in history_selected)
            plans.append({**full, "end": through,
                          "events": [event for event in full["events"]
                                     if instant(event["at"]) <= wake(through, full["wake_time"])],
                          "expect": [frame for frame in full["expect"] if frame["date"] <= through]})
    for label in selected:
        source = scenarios[label]
        if label not in HISTORY:
            plans.append(source)
        plans.extend({**branch, "id": f"{label}-{branch['name']}"} for branch in source["settings"].get("branches", []))
    return plans


def plan_inputs(plan, prefixes):
    seed = plan["seed"]
    inventory = seed["inventory"]
    expected = {field: {} for field in PERSISTENT}
    prefix_events = []
    if "prefix" in seed:
        prefix = seed["prefix"]
        through = prefix["through"]
        require(through < plan["start"], "history prefix overlaps branch wakes")
        source = prefixes[prefix["name"]]
        cutoff = wake(through, source["wake_time"])
        prefix_events = ordered(event for event in source["events"] if instant(event["at"]) <= cutoff)
        for field in PERSISTENT:
            update(expected[field], source["seed"]["initial"].get(field, {}))
        for frame in sorted(source["expect"], key=lambda item: item["date"]):
            if frame["date"] <= through:
                for field in PERSISTENT:
                    update(expected[field], frame.get(field, {}))
        inventory = [*source["seed"]["inventory"], *inventory]
    for field in PERSISTENT:
        update(expected[field], seed["initial"].get(field, {}))
    all_events = [*prefix_events, *plan["events"]]
    cases = {entry["case_id"][3:] for entry in inventory}
    for event in all_events:
        args = event["args"]
        if event["op"] == "share":
            cases.add(args["case_id"][3:])
        if event["op"] == "put" and args["path"].startswith(("world/ds/images/", "world/public/")):
            cases.update(CASE_ID.findall(json.dumps(args)))
    referenced = set(CASE_ID.findall(json.dumps([expected, plan["expect"], all_events])))
    require(referenced <= cases, f"unknown case references in {plan['id']}: {sorted(referenced - cases)}")
    ids = {event["id"] for event in all_events}
    for frame in plan["expect"]:
        for key in frame.get("world", {}):
            if "." in key:
                require(key.split(".", 1)[0] in ids, f"unknown world receipt: {key}")
    return inventory, expected, prefix_events


def run_plan(root, mode, model, plan, inputs, rows):
    name = plan["id"]
    scenario = name.split("-")[0]
    inventory, initial, prefix = inputs
    location = fixture_path(root, name)
    location.mkdir(mode=0o700)
    tempfile.tempdir = str(location / "control/tmp")
    fixture_path(location, "control/tmp").mkdir(parents=True)
    world = World(location)
    settings = {key: value for key, value in plan["settings"].items() if key != "branches"}
    mail = ActorMail(world, mode, f"{root.name}-{name.lower()}")
    seed = plan["seed"]
    driver = WakeDriver(world, mail, settings, REPO / "run/wake.py", model, seed.get("prior_evidence", {}))
    day = plan["start"]
    try:
        world.seed(inventory)
        prefix_receipts = {}
        for event in prefix:
            at = instant(event["at"]).astimezone(LONDON)
            prefix_receipts[event["id"]] = replay(world, mail, event, at.date().isoformat())
            driver.stage(event, prefix_receipts[event["id"]])
        if prefix:
            json_write(world.path("control/prefix.json"), prefix_receipts)
        json_write(world.path("control/seed.json"), {"name": seed["name"], "inventory": inventory,
                                                     "observed_workflow_records": [],
                                                     "prior_evidence": seed.get("prior_evidence", {})})
        json_write(world.path("control/settings.json"), settings)
        oracle = Oracle(initial)
        events = iter(ordered(plan["events"]))
        next_event = next(events, None)
        last_citations = plan["citations"]
        while day <= plan["end"]:
            now = wake(day, plan["wake_time"])
            json_write(world.path("control/clock.json"), {"now": now.isoformat(), "zone": str(LONDON)})
            receipts = {}
            while next_event is not None and instant(next_event["at"]) <= now:
                at = instant(next_event["at"]).astimezone(LONDON)
                event = next_event
                receipts[event["id"]] = {
                    "actor": event["actor"], "at": event["at"], "op": event["op"],
                    **replay(world, mail, event, at.date().isoformat()),
                }
                driver.stage(event, receipts[event["id"]])
                next_event = next(events, None)
            frames = [frame for frame in plan["expect"] if frame["date"] == day]
            if frames:
                last_citations = list(dict.fromkeys(cite for frame in frames for cite in frame["citations"]))
            scenario = "/".join(dict.fromkeys(frame.get("scenario", name) for frame in frames)) or name
            inbox = mail.inbox(restart=any("restart" in receipt for receipt in receipts.values()))
            sheet = world.table() if world.sheet_available else {"block": "sheet read failed"}
            workflow = driver.run(now, inbox, sheet)
            expected, expected_world, results = oracle.checkpoint(scenario, day, frames, last_citations, workflow)
            json_write(world.path(f"expected/{day}.json"), {"date": day, "citations": last_citations,
                       "changes": frames, "expected": expected, "world": expected_world})
            actual = {"receipts": receipts, "mail": inbox, "sheet": sheet,
                      "brief_deliveries": workflow["brief"], "workflow": workflow}
            json_write(world.path(f"observed/{day}.json"), actual)
            rows.extend(results)
            if receipts:
                rows.append(verdict(scenario, day, "world.replay", "PASS", list(receipts), list(receipts),
                                    [f"{name}/observed/{day}.json"]))
            for field, value in expected_world.items():
                if field == "inventory":
                    observed = world.inventory()
                elif field == "inbox_count":
                    observed = len(inbox)
                elif field == "unknown_paths":
                    allowed = {"images", "segmentations", "feedback_ub", "cases.json"}
                    observed = sorted(f"{OF}/{path.name}" for path in world.path(OF).iterdir()
                                      if path.name not in allowed)
                else:
                    eid, key = field.split(".", 1)
                    receipt = (receipts | prefix_receipts).get(eid, {})
                    observed = receipt.get(key)
                result = compare(value, observed)
                status = "PASS" if result == "PASS" else "FIXTURE ERROR"
                rows.append(verdict(scenario, day, f"world.{field}", status, value, observed,
                                    [f"{name}/observed/{day}.json"]))
            if settings.get("repeat_wake") == day:
                resumed_inbox = mail.inbox(restart=True)
                resumed_sheet = world.table()
                resumed_workflow = driver.run(now, resumed_inbox, resumed_sheet)
                resumed = {"receipts": {}, "mail": resumed_inbox, "sheet": resumed_sheet,
                           "brief_deliveries": resumed_workflow["brief"], "workflow": resumed_workflow}
                resumed_expected, _, repeated = Oracle(oracle.current).checkpoint(
                    scenario, day, [], last_citations, resumed_workflow)
                difference = compare([inbox, sheet], [resumed_inbox, resumed_sheet])
                rows.extend(repeated)
                rows.append(verdict(scenario, day, "world.reopened_wake",
                                    "PASS" if difference == "PASS" else "FIXTURE ERROR",
                                    [inbox, sheet], [resumed_inbox, resumed_sheet], [f"{name}/observed/{day}.json"]))
                json_write(world.path(f"expected/{day}-repeat.json"), {"date": day,
                           "citations": last_citations, "expected": resumed_expected})
                json_write(world.path(f"observed/{day}-repeat.json"), resumed)
            day = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
        require(next_event is None, f"unstaged event: {next_event}")
    except SafetyError:
        raise
    except (FixtureError, OSError, ValueError, KeyError) as error:
        rows.append(verdict(scenario, day, "world.replay", "FIXTURE ERROR", "actor readback",
                            str(error), [name]))
    finally:
        tempfile.tempdir = None
    return {"name": name, "start": plan["start"], "end": plan["end"], "seed": seed["name"], "metrics": driver.totals()}


def create_run():
    require_safe(BASE.resolve(strict=True) == BASE and BASE.is_dir(), "unsafe simulator parent directory")
    return Path(tempfile.mkdtemp(prefix="sim-", dir=BASE))



def selfcheck_wake(root):
    import asyncio

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from sim.wake_driver import OUT
    from wake import Paths, wake as run_wake
    from wake_mcp import task_view

    world = World(root)
    paths = Paths(root, True)
    out = root / OUT
    ask = {"id": "ask", "original": "<ask@sim.invalid>", "side": "CS", "sender": "Finney", "at": "2026-12-07T08:00:00+00:00",
           "thread": "scoped-thread", "topic": "Synthetic test", "body": "Please confirm the review date."}
    proof = {**ask, "id": "proof", "original": "<proof@sim.invalid>", "side": "UB", "sender": "UB", "at": "2026-12-08T08:00:00+00:00",
             "body": "The review is on Thursday."}
    inputs = {"sheet": world.table(), "mail": [ask], "project_threads": [ask["thread"]]}
    opened = {"message_id": "ask", "owner": "UB", "what": "confirm the review date",
              "quote": ask["body"], "due": None}
    answers = {"ask": [("open_task", opened)]}
    run_wake(paths, wake("2026-12-07", "09:00"), "stub:perfect", inputs, answers)
    recorded = task_view(out)
    require(len(recorded) == 1 and next(iter(recorded.values()))["source"]["quote"] == ask["body"],
            "fixture task did not reach the journal")
    task_id = next(iter(recorded))
    context = out / "stdio-test.json"
    json_write(context, {"wake": proof["at"], "new": [proof], "messages": [ask, proof],
                         "shared": str(paths.shared), "files": {}})

    async def verify_stdio():
        cfg = StdioServerParameters(command=sys.executable,
                                   args=[str(REPO / "run/wake_mcp.py"), str(context)])
        async with stdio_client(cfg) as (rx, tx):
            async with ClientSession(rx, tx) as session:
                await session.initialize()
                tools = await session.list_tools()
                require({tool.name for tool in tools.tools} == {
                    "list_new_messages", "list_open_tasks", "open_task", "close_task", "skip_message"},
                    "unexpected MCP tools")
                listed = await session.call_tool("list_new_messages", {})
                require(not listed.isError and "Thursday" in listed.content[0].text, "MCP list failed")
                bad = await session.call_tool("close_task", {"task_id": task_id, "message_id": "ask",
                                              "quote": ask["body"]})
                require(bad.isError, "MCP wrongly accepted same-source settlement")
                quote = await session.call_tool("close_task", {"task_id": task_id, "message_id": "proof",
                                                "quote": "An invented answer"})
                require(quote.isError, "MCP wrongly accepted an invented quote")
                extra = await session.call_tool("close_task", {"task_id": task_id, "message_id": "proof",
                                                "quote": "The  review is on Thursday."})
                require(not extra.isError, f"MCP rejected verbatim evidence: {extra.content}")

    asyncio.run(verify_stdio())
    context.unlink()
    require(task_view(out)[task_id]["status"] == "done", "MCP settlement missing from journal")
    later = {**proof, "id": "unhandled", "original": "<late@sim.invalid>", "at": "2026-12-09T08:00:00+00:00", "body": "A new message."}
    bad = run_wake(paths, wake("2026-12-09", "09:00"), "stub:bad", {**inputs, "mail": [ask, later]})
    brief = (out / "brief/2026-12-09.md").read_text()
    require(bad["rejected_tool_calls"] == 3 and bad["unhandled_messages"] == 1
            and "Unhandl" in brief and "unhandled" in brief, "bad calls or unhandled mail were lost")
    return "Wake and MCP stdio — five tools, valid settlement, invalid calls rejected, unhandled mail reported"

def selfcheck(root):
    from email.message import EmailMessage

    baseline = {"states": {"CV_00000001": {"state": "rad_review"}}, "checks": {},
                "tasks": {"update": {"owner": "CS", "what": "update"}}, "drafts": {},
                "raised": [], "draft_effects": [], "sends": [], "brief": []}
    mutations = [
        ("deleted task", "tasks", {}),
        ("bogus accepted case", "states", {"CV_00000001": {"state": "accepted_awaiting_filing"}}),
        ("delivered idle brief", "brief", [{"fact": "idle", "deliveries": 1}]),
    ]
    oracle = Oracle(baseline)
    _, _, baseline_results = oracle.checkpoint("selfcheck", "2026-12-07", [], [], baseline)
    require(all(row["verdict"] == "PASS" for row in baseline_results), "comparator rejected control")
    lines = ["Comparator control — PASS"]
    for label, field, bad in mutations:
        _, _, results = oracle.checkpoint("selfcheck", "2026-12-07", [], [], {**baseline, field: bad})
        failed = [row["field"] for row in results if row["verdict"] == "FAIL"]
        require(failed == [field], f"comparator did not reject {label}")
        lines.append(f"Comparator {label} — FAIL detected")

    effects = []

    class Recorder:
        def send(self, actor, raw, thread):
            effects.append(("send", actor, thread))

    def record_file(check, target):
        effects.append(("file", check(root, target)))

    link = root / "protected-link"
    link.symlink_to("/s/insync/capestart")
    subject = f"Re: [wf-capestart-sim {root.name}] Safety check"
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = ADDRESS["UB"], ADDRESS["Finney"], subject
    message["In-Reply-To"], message["References"] = "<opening@sim.invalid>", "<opening@sim.invalid>"
    message.set_content(f"SIM {root.name} safety 2026-12-07T09:00:00+00:00\nSynthetic control")
    binding = {"threads": {"UB": "sim-bound"}, "last": "<opening@sim.invalid>",
               "references": ["<opening@sim.invalid>"]}

    def send(thread, account, injected=None):
        raw = message.as_bytes()
        if injected:
            raw = injected.encode() + b": production@external.invalid\n" + raw
        return checked_send(Recorder(), raw, "UB", account, subject, thread, binding, False)

    unsafe = [
        ("forbidden sheet ID", lambda: record_file(sheet_path, LIVE_SHEET)),
        ("path escape", lambda: record_file(fixture_path, "../escape")),
        ("symlink to protected tree", lambda: record_file(fixture_path, "protected-link/bones")),
        ("production thread", lambda: send("prod-thread", ADDRESS["UB"])),
        ("injected Cc", lambda: send("sim-bound", ADDRESS["UB"], "Cc")),
        ("injected Bcc", lambda: send("sim-bound", ADDRESS["UB"], "Bcc")),
        ("wrong sending account", lambda: send("sim-bound", ADDRESS["Finney"])),
    ]
    try:
        record_file(sheet_path, SHEET)
        send("sim-bound", ADDRESS["UB"])
        require(len(effects) == 2, "recording boundary did not receive safe controls")
        effects.clear()
        for label, operation in unsafe:
            try:
                operation()
            except SafetyError:
                require(not effects, f"unsafe effect before rejection: {label}")
                lines.append(f"Safety {label} — rejected before operation")
            else:
                raise FixtureError(f"safety check accepted {label}")
    finally:
        link.unlink()
    local = World(root)
    mail = ActorMail(local, "local", root.name)
    first = {"id": "selfcheck-opening", "actor": "Finney", "at": "2026-12-07T08:00:00+00:00", "args": {}}
    answer = {**first, "id": "selfcheck-reply", "actor": "UB"}
    opening = mail.send(first, "Test conversation", "Synthetic opening.")
    response = mail.send(answer, "Test conversation", "Synthetic reply.")
    require(opening["threads"] == response["threads"] and len(mail.inbox()) == 2,
            "local reply did not reach both bound mailboxes")
    lines.append("Local tagged opening and reply — PASS")
    lines.append(selfcheck_wake(root))
    (root / "selfcheck.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    print(f"Selfcheck output {root}")
    return 0


def simulate(root, selected, mode, model):
    needed = list(dict.fromkeys([*HISTORY, *selected]))
    rows, completed = [], []
    try:
        model_id(model)
        scenarios = load_scenarios(needed)
        prefixes = {"history": history(scenarios), **scenarios}
        plans = plans_for(scenarios, selected)
        prepared = [(plan, plan_inputs(plan, prefixes)) for plan in plans]
        for plan, inputs in prepared:
            completed.append(run_plan(root, mode, model, plan, inputs, rows))
    except (SafetyError, FixtureError, ValueError, KeyError, OSError) as error:
        rows.append(verdict("driver", None, "preflight or safety", "FIXTURE ERROR", None, str(error), []))
    counts = report(root, rows, completed)
    return counts, rows, completed


def pass_rate(rows, tasks):
    graded = [row for row in rows if (row["field"] == "tasks") == tasks and
              not row["field"].startswith("world.") and row["verdict"] in {"PASS", "FAIL"}]
    passed = sum(row["verdict"] == "PASS" for row in graded)
    return {"pass": passed, "total": len(graded), "rate": passed / len(graded) if graded else None}


def bench(root, models, selected):
    results = []
    for number, model in enumerate(models, 1):
        model_id(model)
        folder = root / f"model-{number}"
        folder.mkdir(mode=0o700)
        start = monotonic()
        counts, rows, runs = simulate(folder, selected, "local", model)
        totals = {key: sum(run["metrics"][key] for run in runs) for key in
                  (*TOKEN_FIELDS, "wall_seconds", "unhandled_messages", "rejected_tool_calls", "model_errors")}
        results.append({"model": model, "task_fields": pass_rate(rows, True), "other_fields": pass_rate(rows, False),
                        "counts": counts, "tokens": {key: totals.pop(key) for key in TOKEN_FIELDS},
                        "model_wall_seconds": totals.pop("wall_seconds"), "wall_seconds": monotonic() - start,
                        **totals, "report": str(folder / "report.json")})
    json_write(root / "bench.json", {"scenarios": selected, "models": results})
    lines = ["# CapeStart wake benchmark", "",
             "| Model | Task fields | Other fields | Rejected calls | Unhandled mail | Input | Cache read | Cache write | Output | Wall s |",
             "|---|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for row in results:
        scores = [f"{row[key]['pass']}/{row[key]['total']}" for key in ("task_fields", "other_fields")]
        cols = [row["model"], *scores, row["rejected_tool_calls"], row["unhandled_messages"],
                *(row["tokens"][key] for key in TOKEN_FIELDS), round(row["wall_seconds"], 2)]
        lines.append("| " + " | ".join(str(value) for value in cols) + " |")
    (root / "bench.md").write_text("\n".join(lines) + "\n")
    print(f"Benchmark {root}/bench.md and {root}/bench.json")
    return int(any(row["counts"]["FIXTURE ERROR"] for row in results))


def main(args):
    root = create_run()
    if args.command == "selfcheck":
        return selfcheck(root)
    if args.command == "bench":
        selected = SCENARIOS if args.scenarios == "all" else args.scenarios.split(",")
        require(selected and set(selected) <= set(SCENARIOS), "unknown benchmark scenario")
        return bench(root, args.models.split(","), selected)
    selected = SCENARIOS if args.scenario == "all" else [args.scenario]
    counts, rows, completed = simulate(root, selected, args.mail, args.model)
    print(f"{len(selected)} scenarios · {len(completed)} world replays · {args.mail} mail · {args.model}")
    print(" · ".join(f"{status} {count}" for status, count in counts.items()))
    print(f"Reports {root}/report.md and {root}/report.json")
    if counts["FIXTURE ERROR"]:
        print(next(row["observed"] for row in rows if row["verdict"] == "FIXTURE ERROR"), file=sys.stderr)
    return int(bool(counts["FAIL"] or counts["FIXTURE ERROR"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="replay one scenario or the complete design walk")
    run.add_argument("scenario", choices=[*SCENARIOS, "all"])
    run.add_argument("--mail", choices=["local", "gmail"], default="local")
    run.add_argument("--model", default="stub:bad")
    benchmark = commands.add_parser("bench", help="compare model adapters using local mail")
    benchmark.add_argument("--models", required=True)
    benchmark.add_argument("--scenarios", default="all")
    commands.add_parser("selfcheck", help="prove the comparator and safety boundaries reject injected failures")
    args = parser.parse_args()
    raise SystemExit(main(args))
