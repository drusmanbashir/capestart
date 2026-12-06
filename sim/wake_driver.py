"""Stage the current actor inputs and read back the actual wake's outputs."""
import csv
import os
import re
import subprocess
import sys

from sim.mail import ADDRESS, PEER, mail_headers, read_mime

from sim.world import json_read, json_write, require, require_safe
from wake_mcp import read_jsonl, task_view
from wake_models import TOKEN_FIELDS

OUT = "always_on/wf-capestart"
EXCLUDED_TOPIC = re.compile(r"\b(?:newsletter|conference|rsna|invitation|webinar)\b", re.I)
RETURN_ACCEPT = re.compile(r"\b(?:accept|confirm|reviewed|valid|revise)\w*\b", re.I)
CASE = re.compile(r"CV_\d{8}")


class WakeDriver:
    def __init__(self, world, mail, settings, script, model, prior):
        self.world = world
        self.mail = mail
        self.settings = {key: settings[key] for key in ("test_K_active", "count_from", "cost_review_at",
                         "effective_after", "weekly_first_cutoff") if key in settings}
        self.script, self.model = script, model
        self.prior = prior
        self.files, self.verdicts, self.approvals, self.unchanged, self.index, self.versions = (
            {}, {}, {}, {}, {}, {},
        )
        self.delivery_stats = []
        self.file_versions = {}
        self.proposal_approvals = {}
        self.approved_sends = []

    def stage(self, event, receipt):
        eid, at = event["id"], event["at"]
        args = event["args"]
        evidence = {"event": eid, "at": at}
        for key in ("path", "filed_ct", "filed_label", "filed_segmentation"):
            if key in receipt:
                value = receipt[key]
                if isinstance(value, str) and value.startswith("world/"):
                    self.files[value] = evidence
        if "sha256" in receipt and isinstance(args.get("fixture"), str):
            self.versions[receipt["sha256"]] = args["fixture"]
            if "path" in receipt:
                self.file_versions[receipt["path"]] = (args["fixture"], receipt["sha256"])
        if "approval_path" in receipt:
            self.versions[receipt["sha256"]] = args["item"].split("/")[2]
            self.approvals[receipt["case"]] = {**evidence, "path": receipt["approval_path"],
                                              "sha256": receipt["sha256"]}
        if event["op"] == "edit" and receipt["column"] == "ub_notes":
            recorded = self.verdicts.get(receipt["case"], {})
            if not recorded.get("fresh") or recorded["at"] != at:
                self.verdicts[receipt["case"]] = evidence
        if event["op"] == "mail" and "source" in args:
            self.index[eid] = args["source"]
        if receipt.get("approval") in {"sent approved wake draft", "sent fixture sample"}:
            item = receipt["item"]
            kind = {"weekly-request": "approved_request", "layout-reminder": "approved_reminder",
                    "batch2-return": "batch2_return_delivered"}.get(item, "approved_chaser")
            sent = {"fact": kind, "event": eid, "approval": eid, "topic": receipt["topic"], "actor": "UB",
                    "recipient": "Finney", "fixture_sample": "product_draft" not in receipt}
            if kind == "approved_chaser":
                sent["task"] = receipt.get("product_draft", item).removeprefix("chase-")
            if "product_draft" in receipt:
                sent["sent_draft"] = receipt["product_draft"]
            self.approved_sends.append(sent)
        if event["op"] == "reply" and event["actor"] == "UB" and args["item"].startswith("operator/"):
            text = args["text"]
            if re.match(r"Approve (?:proposal|already queued) case ", text):
                for case in CASE.findall(text):
                    self.proposal_approvals[case] = evidence
            if RETURN_ACCEPT.search(text):
                for case in CASE.findall(text):
                    if re.search(r"unchanged|identical", text, re.I):
                        self.unchanged[case] = evidence
                    elif re.search(r"\brevise\b", text, re.I):
                        self.verdicts[case] = {**evidence, "fresh": True}
                version = re.search(r"\bRevise (v\d+)\b", text, re.I)
                if version and not CASE.search(text):
                    reviewed = [(path, sha) for path, (name, sha) in self.file_versions.items()
                                if name == version[1] and path.endswith(".seg.nrrd") and "/segmentations/" in path
                                and self.world.path(path).is_file()]
                    if len(reviewed) == 1:
                        path, sha = reviewed[0]
                        case = CASE.search(path)[0]
                        self.verdicts[case] = {**evidence, "fresh": True, "sha256": sha}

    def staged_mail(self, inbox):
        if isinstance(inbox, dict):
            return inbox, []
        messages = []
        threads = set()
        for row in inbox:
            mid = row["original_message_id"]
            emitted = self.mail.emitted[mid]
            actor = row["actor"]
            label, separator, body = row["body"].partition("\n")
            if separator and label.startswith("Speaking for CapeStart: "):
                speaker = label.removeprefix("Speaking for CapeStart: ")
            else:
                speaker, body = actor, row["body"]
            message = {
                "id": row["event"], "original": mid, "side": "UB" if actor == "UB" else "CS",
                "sender": speaker, "address": ADDRESS[actor], "at": row["at"], "body": body,
                "thread": row["thread"], "to": [ADDRESS[PEER[actor]]],
                "topic": row["topic"], "headers": mail_headers(read_mime(emitted["raw"]))["payload"]["headers"],
            }
            if row["event"] in self.index:
                message["index"] = self.index[row["event"]]
            messages.append(message)
            if not EXCLUDED_TOPIC.search(row["topic"]):
                threads.add(row["thread"])
        return messages, sorted(threads)

    def run(self, now, inbox, sheet):
        messages, threads = self.staged_mail(inbox)
        stage = "control/wake-input.json"
        json_write(self.world.path(stage), {"sheet": sheet, "mail": messages, "project_threads": threads,
                   "files": self.files, "verdicts": self.verdicts, "approvals": self.approvals,
                   "unchanged": self.unchanged, "settings": self.settings,
                   "proposal_approvals": self.proposal_approvals, "approved_sends": self.approved_sends,
                   "prior_evidence": self.prior})
        root = self.world.root
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "TMPDIR": str(root / "control/tmp")}
        finished = subprocess.run([sys.executable, str(self.script), "--root", str(root),
                                   "--now", now.isoformat(), "--inputs", stage, "--model", self.model],
                                  cwd=root, env=env, capture_output=True, text=True, timeout=310)
        require_safe(finished.returncode != 3, finished.stderr.strip())
        require(finished.returncode == 0, f"wake exited {finished.returncode}: {finished.stderr.strip()}")
        out = self.world.path(OUT)
        with (out / "cases.tsv").open(newline="") as stream:
            cases = {row["case_id"]: {"state": row["state"], "entry": row["entry"] or None,
                                     "round": int(row["round"]), "evidence": row["evidence"],
                                     "version": self.versions.get(row["sha256"])}
                     for row in csv.DictReader(stream, delimiter="\t")}
        current = json_read(out / "wake-result.json")
        if current["brief"]:
            require((out / "brief" / f"{now.date()}.md").is_file() and
                    read_jsonl(out / "deliveries.jsonl")[-1]["brief"] == current["brief"],
                    "brief is missing its file or delivery receipt")
        self.delivery_stats.append(current["stats"])
        tasks = task_view(out)
        drafts = {draft["id"]: draft for path in (out / "drafts").glob("*.json")
                  if (draft := json_read(path))}
        self.stage_drafts(drafts)
        sends = self.approved_sends.copy()
        self.approved_sends.clear()
        return {"states": cases, "tasks": tasks, "checks": json_read(out / "checks.json"),
                "drafts": drafts, "raised": current["raised"], "draft_effects": current["draft_effects"],
                "sends": sends, "brief": current["brief"]}

    def stage_drafts(self, drafts):
        for alias, sample in list(self.world.items.items()):
            if sample["status"] != "pending":
                continue
            matches = [draft for draft in drafts.values() if draft["topic"] == sample["topic"]
                       and draft.get("thread") == sample.get("thread")
                       and draft.get("from") == ADDRESS["UB"] and draft.get("to") == ADDRESS["Finney"]]
            if len(matches) != 1:
                continue
            draft = matches[0]
            name = f"world/mail_samples/observed-{draft['id']}.json"
            actor_copy = {**sample, "path": name, "text": draft["purpose"], "product_draft": draft["id"],
                          "source_message_id": draft.get("source_message_id")}
            json_write(self.world.path(name), actor_copy)
            self.world.items[alias] = actor_copy

    def totals(self):
        fields = (*TOKEN_FIELDS, "wall_seconds", "unhandled_messages", "rejected_tool_calls")
        totals = {key: sum(row[key] for row in self.delivery_stats) for key in fields}
        totals["model_errors"] = sum("error" in row for row in self.delivery_stats)
        return totals
