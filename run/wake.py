"""Run one read-only CapeStart wake, using either live inputs or a scoped simulation."""
import argparse
import fcntl
import json
import os
import re
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from email.utils import getaddresses, parseaddr
from html import escape, unescape
from pathlib import Path

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

import yaml
from google.auth.exceptions import GoogleAuthError
from googleapiclient.errors import HttpError
from openpyxl.utils.exceptions import InvalidFileException

from email_draft import EMAILS, TOKEN, fill, reply_headers
from sim.world import BASE, DS, OF, PENDING, SafetyError, fixture_path, json_read, json_write, require_safe
from wake_mcp import LONDON, append_jsonl, normal, read_jsonl, source, task_view, working_days
from wake_models import TOKEN_FIELDS, model_id, run_model
from wake_scan import Scan, write_cases

LIVE = Path("/s/agent_rw")
WORK = "always_on/wf-capestart"
UB = "drusmanbashir@gmail.com"
SIM_CS = "gorlani123@gmail.com"
BONE_MAIL = re.compile(r"\bbones?\b|\bnninteractive\b|\bCV_\d{8}\b", re.I)
UNRELATED = re.compile(r"\b(?:newsletter|conference|rsna|invitation|webinar)\b", re.I)
WEEKLY = re.compile(r"week(?:ly| starting| ending| of)", re.I)
COUNTS = re.compile(r"\b\d+\s+(?:CTs?|cases?|scans?|maps?)\b", re.I)
HOURS = re.compile(r"\b\d+(?:\.\d+)?\s*(?:hours?|hrs?|h)\b", re.I)


class Paths:
    def __init__(self, root, sim):
        self.root, self.sim = root, sim
        if sim:
            require_safe(root.is_relative_to(BASE) and root != BASE and root.resolve() == root,
                         "simulation root must be a private run directory")
            self.shared = fixture_path(root, OF)
            self.ds = fixture_path(root, DS)
            self.pending = fixture_path(root, PENDING)
            self.proposal = fixture_path(root, "world/proposal/bones")
            self.private = (self.ds / "segmentations", fixture_path(root, "world/seg_batch2"))
            self.project = "bonescv"
            for folder, dirs, files in os.walk(fixture_path(root, "world")):
                for name in dirs + files:
                    fixture_path(root, (Path(folder) / name).relative_to(root))
            out = fixture_path(root, WORK)
            for folder, dirs, files in os.walk(out):
                for name in dirs + files:
                    fixture_path(root, (Path(folder) / name).relative_to(root))
        else:
            project = yaml.safe_load((REPO / "CURRENTPROJECT.yaml").read_text())
            self.shared = Path(project["capestart_folder"])
            self.ds = Path(project["dest_folder"])
            stem = self.ds / "spreadsheets/bone_mets_moderate_burden"
            self.pending = next((stem.with_suffix(ext) for ext in (".xls", ".xlsx", ".csv")
                                 if stem.with_suffix(ext).is_file()), stem.with_suffix(".xls"))
            self.proposal = LIVE / "assets/capestart/proposal" / self.shared.name
            self.private = (self.ds / "segmentations",
                            LIVE / "tmp/capestart_bone_nninteractive_20261122/queue/seg_batch2")
            self.project = project["Name"]
        self.out = root / WORK
        self.out.mkdir(parents=True, exist_ok=True, mode=0o700)

    def name(self, path):
        return path.relative_to(self.root).as_posix() if self.sim else str(path)

    def from_name(self, name):
        return fixture_path(self.root, name) if self.sim else Path(name)


def save(path, data):
    temporary = path.with_suffix(path.suffix + ".tmp")
    json_write(temporary, data)
    temporary.replace(path)


def authorized_service(name):
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    return build(name, {"gmail": "v1", "sheets": "v4"}[name],
                 credentials=Credentials.from_authorized_user_file(TOKEN), cache_discovery=False)


def live_sheet(paths):
    try:
        link = os.environ.get("SPREADSHEET_URL")
        if link:
            sheet = re.search(r"/spreadsheets/d/([\w-]+)", link)
            if not sheet:
                raise ValueError("invalid SPREADSHEET_URL")
            key = sheet[1]
        else:
            pointers = list(paths.shared.glob("*.gdsheet"))
            if len(pointers) != 1:
                raise ValueError("expected one shared sheet pointer")
            key = json_read(pointers[0])["doc_id"]
        tables = authorized_service("sheets").spreadsheets().values()
        return tables.get(spreadsheetId=key, range="cases", valueRenderOption="FORMATTED_VALUE").execute()["values"]
    except (OSError, ValueError, KeyError, GoogleAuthError, HttpError) as error:
        return {"block": f"sheet read failed ({type(error).__name__})"}


def header_dict(payload):
    return {row["name"].lower(): row["value"] for row in payload["headers"]}


def live_mail(now, archive):
    """Use the PA body reader and fetch the Gmail headers it does not expose."""
    pa_root = Path.home() / "code/agent"
    sys.path[:0] = [str(pa_root), str(pa_root / "agent/pa/run")]
    from agent.pa.run import read_emails as pa_reader

    from gmail_agent.read_emails import _plain_text

    # Use the PA decoder for multipart and HTML mail. This adapter needs extra Gmail headers.
    pa_reader.bootstrap()
    try:
        service = authorized_service("gmail")
        users = service.users()
        if users.getProfile(userId="me").execute()["emailAddress"].lower() != UB:
            return {"block": "mail account is not the approved UB mailbox"}
        messages = users.messages()
        query = "{from:capestart.com to:capestart.com cc:capestart.com} -in:drafts"
        if archive:
            recent = max(datetime.fromisoformat(row["at"]) for row in archive)
            query += f" after:{int((recent - timedelta(days=7)).timestamp())}"
        token, result = None, []
        while True:
            page = messages.list(userId="me", q=query, pageToken=token, maxResults=500).execute()
            for ref in page.get("messages", []):
                raw = messages.get(userId="me", id=ref["id"], format="full").execute()
                if "DRAFT" in raw.get("labelIds", []):
                    continue
                payload = raw["payload"]
                headers = header_dict(payload)
                sender = parseaddr(headers.get("from", ""))[1].lower()
                to = [addr.lower() for _, addr in getaddresses([headers.get("to", ""), headers.get("cc", "")])]
                direction = "UB" if sender == UB else "CS" if sender.endswith("@capestart.com") else None
                participants = sender.endswith("@capestart.com") or any(a.endswith("@capestart.com") for a in to)
                is_copy = headers.get("x-original-message-id") or headers.get("x-gm-original-message-id")
                if not participants or (direction is None and not is_copy):
                    continue
                at = datetime.fromtimestamp(int(raw["internalDate"]) / 1000, tz=timezone.utc)
                if at > now:
                    continue
                mid = headers.get("message-id", raw["id"])
                body = _plain_text(payload)
                result.append({"id": raw["id"], "original": is_copy or mid, "side": direction,
                               "sender": sender, "address": sender, "to": to, "body": body,
                               "at": at.isoformat(), "thread": raw["threadId"],
                               "topic": headers.get("subject", ""), "headers": payload["headers"]})
            token = page.get("nextPageToken")
            if not token:
                return result
    except (OSError, ValueError, KeyError, GoogleAuthError, HttpError) as error:
        return {"block": f"mail read failed ({type(error).__name__})"}


def intake(paths, now, state, inputs):
    archive = state.setdefault("archive", [])
    rows = inputs["mail"] if paths.sim else live_mail(now, archive)
    if isinstance(rows, dict):
        lines = [] if state.get("mail_blocked") else [{"fact": "input_block", "input": "mail"}]
        state["mail_blocked"] = True
        return [], lines
    lines = [{"fact": "input_recovered", "input": "mail"}] if state.pop("mail_blocked", False) else []
    pool = {row["id"]: row for row in archive}
    pool.update((row["id"], row) for row in rows)
    seen = state.setdefault("seen", {})
    project_threads = {row["thread"] for row in pool.values() if row["side"] == "UB" and
                       BONE_MAIL.search(row["topic"] + "\n" + row["body"]) and not UNRELATED.search(row["topic"])}
    if paths.sim:
        project_threads |= set(inputs["project_threads"])
    new, authors, project, recent = [], set(), [], {}
    for row in sorted(pool.values(), key=lambda item: (datetime.fromisoformat(item["at"]),
                                                      item["side"] is None, item["id"])):
        at = datetime.fromisoformat(row["at"])
        if at > now or row["side"] is None or row["original"] in authors:
            continue
        authors.add(row["original"])
        if row["thread"] not in project_threads:
            continue
        fingerprint = (row["thread"], row["sender"].casefold(), normal(row["body"]))
        earlier = recent.get(fingerprint)
        duplicate = earlier and at - datetime.fromisoformat(earlier["at"]) <= timedelta(days=7)
        if duplicate:
            if row["id"] not in seen:
                lines.append({"fact": "possible_duplicate", "message": row["id"], "of": earlier["id"],
                              "evidence": normal(row["body"])})
        else:
            project.append(row)
            if row["id"] not in seen:
                new.append(row)
        recent[fingerprint] = row
        seen[row["id"]] = row["at"]
    state["archive"] = list(pool.values())
    state["project"] = project
    if rows:
        state["mail_cursor"] = max(row["at"] for row in rows)
    return new, lines


def latest_thread(messages, thread):
    return [row for row in messages if row["thread"] == thread]


def draft_record(task, messages, day, sim):
    rows = latest_thread(messages, task["thread"])
    if not rows:
        return None
    source = rows[-1]
    contact = next((row["address"] for row in reversed(rows) if row["side"] == "CS"), None)
    if contact is None:
        contact = next((addr for addr in source["to"] if addr.endswith("@capestart.com") or
                        sim and addr == SIM_CS), None)
    if contact is None:
        return None
    template = json_read(EMAILS / "chaser.json")
    use = template.get("task_body_html", template["body_html"])
    days = (day - date.fromisoformat(task["opened"])).days
    body = fill(use, {"days": str(days), "cases": escape(task["what"]), "recipient": escape(contact)})
    subject, parent, refs = reply_headers({"messages": [{"payload": {"headers": source["headers"]}}]})
    return {"id": f"chase-{task['id']}", "topic": task["topic"], "task": task["id"],
            "status": "pending", "actor": "UB", "recipient": "Finney" if sim else contact,
            "from": UB, "to": contact, "subject": subject, "thread": source["thread"],
            "source_event": task["source"].get("event"), "source_message_id": source["original"],
            "in_reply_to": parent, "references": refs,
            "purpose": unescape(re.sub(r"<[^>]*>", "", body.replace("<br>", "\n"))),
            "body_html": body}


def weekly_tasks(paths, now, state, lines, settings, prior, checks):
    out, messages = paths.out, state["project"]
    if settings.get("effective_after") and now < datetime.fromisoformat(settings["effective_after"]):
        return
    cutoff = datetime.fromisoformat(settings["weekly_first_cutoff"]) if "weekly_first_cutoff" in settings else (
        datetime(2026, 12, 12, tzinfo=LONDON))
    week = date(2026, 12, 7)
    request = next((row for row in messages if row["side"] == "UB" and WEEKLY.search(row["topic"] + " " + row["body"])
                    and re.search(r"cases?", row["body"], re.I) and re.search(r"hours?", row["body"], re.I)), None)
    current = task_view(out)
    report = prior.get("weekly_report")
    if report and report["actor"] == "Finney" and isinstance(report["cases"], int) and isinstance(report["hours"], (int, float)):
        checks["weekly"] = {"week": report["week"], "status": "complete",
                            "evidence": f"seed operator record: {report['cases']} cases and {report['hours']} hours"}
    while now >= cutoff:
        key = f"weekly-{week}"
        label = week.strftime("%B ") + str(week.day)
        reports = [row for row in messages if row["side"] == "CS" and WEEKLY.search(row["body"])]
        proof = next((row for row in reports if label.casefold() in row["body"].casefold() and
                      COUNTS.search(row["body"]) and HOURS.search(row["body"])), None)
        if (proof or report and report["week"] == week.isoformat() and "weekly" in checks) and key not in current:
            cutoff += timedelta(days=7)
            week += timedelta(days=7)
            continue
        checks["weekly"] = {"week": week.isoformat(), "overdue": proof is None, "cutoff": cutoff.isoformat()}
        if key not in current:
            due = week + timedelta(days=4)
            evidence = {"date": due.isoformat(), "sender": "workflow", "quote": "Friday progress update: cases done and hours"}
            task = {"id": key, "owner": "CS", "what": f"report cases completed and hours for week starting {week}",
                    "source": evidence, "opened": due.isoformat(), "source_at": cutoff.isoformat(),
                    "due": due.isoformat(), "chase_date": working_days(due, 2), "status": "open",
                    "thread": request["thread"] if request else None,
                    "topic": request["topic"] if request else "Weekly progress update", "pause": False}
            append_jsonl(out / "tasks.jsonl", {"wake": now.isoformat(), "event": "opened", "task": task})
        elif proof and current[key]["status"] == "open":
            settlement = source(proof, proof["body"])
            append_jsonl(out / "tasks.jsonl", {"wake": now.isoformat(), "event": "settled",
                         "task": {**current[key], "status": "done", "settlement": settlement},
                         "handled": proof["id"]})
        if not request and not (out / "drafts/weekly-request.json").exists():
            draft = {"id": "weekly-request", "topic": "Weekly progress update", "status": "pending",
                     "actor": "UB", "recipient": "Finney" if paths.sim else "finney.g@capestart.com",
                     "from": UB, "to": SIM_CS if paths.sim else "finney.g@capestart.com",
                     "subject": "Weekly CapeStart progress update",
                     "purpose": "Please send the number of cases completed and hours worked each Friday."}
            save(out / "drafts/weekly-request.json", draft)
            lines.append({"fact": "draft_created", "draft": draft["id"], "what": draft["purpose"]})
        cutoff += timedelta(days=7)
        week += timedelta(days=7)


def due_work(paths, now, state, cases, lines, events):
    out = paths.out
    day = now.date()
    drafts = {row["id"]: row for path in (out / "drafts").glob("*.json") if (row := json_read(path))}
    effects = []
    messages = state.get("project", [])
    sent = state.setdefault("sent_chasers", {})
    for receipt in events:
        if receipt.get("sent_draft"):
            sent[receipt["sent_draft"]] = receipt["event"]
    for task in task_view(out).values():
        key = f"chase-{task['id']}"
        if key in sent:
            if key in drafts:
                drafts.pop(key)
                (out / "drafts" / f"{key}.json").unlink()
            continue
        if key in drafts:
            draft = drafts[key]
            thread = latest_thread(messages, draft["thread"])
            if task["status"] == "done" or (thread and thread[-1]["original"] != draft["source_message_id"]):
                effects.append({"fact": "withdrawn", "task": task["id"], "item": key,
                                "evidence": task.get("settlement", {}).get("event", "thread changed")})
                drafts.pop(key)
                (out / "drafts" / f"{key}.json").unlink()
                continue
        date_due = task["chase_date"]
        referenced = re.findall(r"CV_\d{8}", task["source"]["quote"] + " " + task["what"], re.I)
        awaiting = any(cases.get(case.upper(), {}).get("state") == "revision_awaiting_handoff" for case in referenced)
        if (key in drafts or awaiting or state.get("mail_blocked") or state.get("sheet_blocked") or
                task["status"] != "open" or task["owner"] != "CS" or not date_due or day.isoformat() < date_due):
            continue
        draft = draft_record(task, messages, day, paths.sim)
        if draft:
            save(out / "drafts" / f"{key}.json", draft)
            drafts[key] = draft
            effects.append({"fact": "created", **draft})
            lines.append({"fact": "overdue_chase", "task": task["id"], "draft": key, "what": task["what"],
                          "chase_date": date_due, "evidence": task["source"]})
    for event in events:
        if not event.get("task"):
            continue
        task = event["task"]
        if event["event"] == "opened":
            lines.append({"fact": "task_opened", "task": task["id"], "what": task["what"],
                          "owner": task["owner"], "evidence": task["source"]})
        elif event["event"] == "settled":
            lines.append({"fact": "task_settled", "task": task["id"], "evidence": task["settlement"]})
    reminded = state.get("last_reminder")
    if not reminded or (day - date.fromisoformat(reminded)).days >= 3:
        pending = []
        for case, item in cases.items():
            if item["state"] in {"rad_review", "map_draft", "with_operator"}:
                entered = item["entry"]
                pending.append({"fact": "pending_work_reminder", "case": case, "state": item["state"],
                                "entry": entered, "waiting_days": (day - date.fromisoformat(entered)).days
                                if entered else None})
        for task in task_view(out).values():
            if task["owner"] == "UB" and task["status"] == "open":
                opened = task["opened"]
                pending.append({"fact": "pending_work_reminder", "task": task["id"], "what": task["what"],
                                "opened": opened, "waiting_days": (day - date.fromisoformat(opened)).days})
        if pending:
            state["last_reminder"] = day.isoformat()
            lines.extend(pending)
    return effects


def publish(paths, state, now, lines):
    queue = state.setdefault("queued_brief", [])
    queue.extend(line for line in lines if line not in queue)
    if now.weekday() >= 5 or not queue:
        return []
    day = now.date().isoformat()
    file = paths.out / "brief" / f"{day}.md"
    file.parent.mkdir(exist_ok=True)
    report = "\n".join(f"- {line['fact'].replace('_', ' ').capitalize()} · " +
                       " · ".join(f"{key.replace('_', ' ')} {value if value is not None else 'unknown'}"
                                  for key, value in line.items() if key != "fact")
                       for line in queue)
    file.write_text(f"# CapeStart {day}\n\n{report}\n")
    if not paths.sim:
        sender = Path.home() / "code/agent/scripts/telegram_notify.sh"
        try:
            subprocess.run(["bash", str(sender), "--document", str(file), f"CapeStart brief for {day}"],
                           check=True, timeout=60)
        except (OSError, subprocess.SubprocessError):
            return []
    result = [{"deliveries": 1, "lines": queue.copy()}]
    queue.clear()
    append_jsonl(paths.out / "deliveries.jsonl", {"wake": now.isoformat(), "brief": result})
    return result


def wake(paths, now, model, inputs=None, answers=None):
    model_id(model)
    if model == "stub:perfect" and answers is None:
        raise ValueError("stub:perfect is reserved for selfcheck")
    now = now.astimezone(LONDON)
    out = paths.out
    (out / "drafts").mkdir(exist_ok=True)
    (out / "brief").mkdir(exist_ok=True)
    for name in ("changes.jsonl", "tasks.jsonl", "tokens.jsonl", "rejections.jsonl"):
        (out / name).touch(exist_ok=True)
    with (out / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return run_wake(paths, now, model, inputs or {}, answers)


def run_wake(paths, now, model, inputs, answers):
    out = paths.out
    state_file = out / "state.json"
    state = json_read(state_file) if state_file.exists() else {}
    scan = Scan(paths, state, now, inputs)
    values = inputs["sheet"] if paths.sim else live_sheet(paths)
    try:
        cases = scan.run(values)
    except (OSError, InvalidFileException, subprocess.SubprocessError) as error:
        scan.lines.append({"fact": "input_block", "input": "filesystem", "evidence": type(error).__name__})
        state["sheet_blocked"] = True
        cases = state.get("cases", {})
    write_cases(out / "cases.tsv", out / "changes.jsonl")
    new, mail_lines = intake(paths, now, state, inputs)
    before = read_jsonl(out / "tasks.jsonl")
    old_rejections = len(read_jsonl(out / "rejections.jsonl"))
    context = out / ".model-context.json"
    usage = {**dict.fromkeys(TOKEN_FIELDS, 0), "wall_seconds": 0.0}
    if new:
        save(context, {"wake": now.isoformat(), "new": new, "messages": state["project"],
                       "shared": str(paths.shared.parent), "files": scan.evidence})
        try:
            usage = run_model(model, context, answers)
        finally:
            context.unlink()
    lines = scan.lines + mail_lines
    if not state.get("mail_blocked"):
        weekly_tasks(paths, now, state, lines, inputs.get("settings", {}),
                     inputs.get("prior_evidence", {}), scan.checks)
    events = read_jsonl(out / "tasks.jsonl")[len(before):]
    effects = due_work(paths, now, state, cases, lines, [*events, *inputs.get("approved_sends", [])])
    handled = {event["handled"] for event in events if event.get("handled")}
    unhandled = [row["id"] for row in new if row["id"] not in handled]
    for row in new:
        if row["id"] in unhandled:
            lines.append({"fact": "unhandled_message", "message": row["id"], "sender": row["sender"],
                          "topic": row["topic"], "evidence": normal(row["body"])})
    stats = {"wake": now.isoformat(), "model": model, **usage, "unhandled_messages": len(unhandled),
             "rejected_tool_calls": len(read_jsonl(out / "rejections.jsonl")) - old_rejections}
    append_jsonl(out / "tokens.jsonl", stats)
    if "mail" in state.get("checks", {}):
        scan.checks["mail"] = state["checks"]["mail"]
    state["checks"] = scan.checks
    if state.get("mail_blocked"):
        state["checks"]["mail"] = {"result": "blocked"}
    elif any(line["fact"] == "input_recovered" and line["input"] == "mail" for line in mail_lines):
        state["checks"]["mail"] = {"result": "available"}
    brief = publish(paths, state, now, lines)
    save(state_file, state)
    save(out / "checks.json", state["checks"])
    save(out / "wake-result.json", {"raised": scan.raised, "draft_effects": effects, "brief": brief,
                                    "stats": stats, "unhandled_messages": unhandled})
    return stats


def main(args):
    sim = args.root != LIVE
    if sim and args.now is None:
        raise ValueError("simulation requires --now")
    paths = Paths(args.root, sim)
    inputs = json_read(fixture_path(args.root, args.inputs)) if sim else None
    now = datetime.fromisoformat(args.now) if args.now else datetime.now(LONDON)
    if now.utcoffset() is None:
        raise ValueError("--now needs an ISO timestamp with a UTC offset")
    stats = wake(paths, now, args.model, inputs)
    print(json.dumps(stats))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=LIVE)
    parser.add_argument("--now")
    parser.add_argument("--inputs", default="control/wake-input.json",
                        help="relative path to the simulator input snapshot")
    parser.add_argument("--model", required=True)
    os.umask(0o077)
    try:
        main(parser.parse_args())
    except SafetyError as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(3) from None
