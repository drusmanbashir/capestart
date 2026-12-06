"""The five validated CapeStart tools exposed over MCP stdio."""
import argparse
import hashlib
import json
import re
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError

LONDON = ZoneInfo("Europe/London")
CONDITION = r"(?:once|after|when|upon|if|before|provided that|as soon as)"


def read_jsonl(path):
    if path.exists():
        with path.open() as stream:
            return [json.loads(line) for line in stream]
    return []


def append_jsonl(path, row):
    with path.open("a") as stream:
        stream.write(json.dumps(row, ensure_ascii=False) + "\n")


def task_view(out):
    tasks = {}
    for event in read_jsonl(out / "tasks.jsonl"):
        if "task" in event:
            tasks[event["task"]["id"]] = event["task"]
    return tasks


def normal(text):
    return " ".join(text.split())


def source(message, quote):
    evidence = {"event": message["id"], "date": datetime.fromisoformat(message["at"]).astimezone(LONDON)
                .date().isoformat(), "sender": message["sender"], "quote": normal(quote)}
    if "index" in message:
        evidence["index"] = message["index"]
    return evidence


def working_days(day, count):
    from datetime import timedelta

    for _ in range(count):
        day += timedelta(days=1)
        while day.weekday() >= 5:
            day += timedelta(days=1)
    return day.isoformat()


class WakeTools(FastMCP):
    def __init__(self, context_path):
        super().__init__("capestart")
        self.context = json.loads(context_path.read_text())
        self.out = context_path.parent
        self.tasks = task_view(self.out)
        self.new = {row["id"]: row for row in self.context["new"]}
        self.messages = {row["id"]: row for row in self.context["messages"]}
        for method in (self.list_new_messages, self.list_open_tasks, self.open_task,
                       self.close_task, self.skip_message):
            self.add_tool(method, structured_output=False)

    async def call_tool(self, name, arguments):
        try:
            return await super().call_tool(name, arguments)
        except ToolError as error:
            append_jsonl(self.out / "rejections.jsonl", {
                "wake": self.context["wake"], "tool": name, "reason": str(error),
            })
            raise

    def record(self, action, task=None, handled=None):
        row = {"wake": self.context["wake"], "event": action, "handled": handled}
        if task is not None:
            row["task"] = task
        append_jsonl(self.out / "tasks.jsonl", row)
        if task is not None:
            self.tasks[task["id"]] = task

    def list_new_messages(self) -> list[dict]:
        """Return all new messages in chronological order. Each has an ID, timestamp, owing-side identity, thread and body."""
        return [self.public_message(row) for row in self.new.values()]

    @staticmethod
    def public_message(row):
        fields = ("id", "at", "sender", "side", "topic", "body")
        return {key: row[key] for key in fields}

    def list_open_tasks(self) -> list[dict]:
        """List open obligations. Use their task IDs when closing them and skip repeated requests for the same work."""
        return [{key: task[key] for key in ("id", "owner", "what", "source", "due", "topic")}
                for task in self.tasks.values() if task["status"] == "open"]

    def open_task(self, message_id: str, owner: str, what: str, quote: str, due: str | None) -> dict:
        """Record one distinct action. Quote the shortest exact passage that expresses it. Due is YYYY-MM-DD or null."""
        if message_id not in self.new:
            raise ValueError("message_id is not in this wake's new messages")
        message = self.new[message_id]
        quote = normal(quote)
        body = normal(message["body"])
        if not quote or quote not in body:
            raise ValueError("quote must appear verbatim in the message")
        suffix = body.partition(quote)[2]
        condition = re.match(rf"\s+{CONDITION}\b[^.!?;]*[.!?]?", suffix, re.I)
        if condition:
            quote += condition[0]
        if owner not in {"CS", "UB"}:
            raise ValueError("owner must be CS or UB")
        if not what.strip():
            raise ValueError("what must describe the obligation")
        evidence = source(message, quote)
        opened = date.fromisoformat(evidence["date"])
        if due is not None:
            if date.fromisoformat(due).isoformat() != due or due < opened.isoformat():
                raise ValueError("due must be YYYY-MM-DD and on or after the message date")
            chase = working_days(date.fromisoformat(due), 2)
        elif (owner == "CS" and message["side"] == "CS"
              and re.search(r"\b(?:will|we'll|i'll|going to)\b", quote, re.I)
              and not re.search(rf"\b{CONDITION}\b", quote, re.I)):
            chase = working_days(opened, 5)
        else:
            chase = None
        if any(t["source"].get("event") == message_id and t["source"]["quote"] == quote
               and t["status"] == "open" for t in self.tasks.values()):
            raise ValueError("an open task already uses this message and quote")
        task_id = hashlib.sha256(f"{message_id}\n{quote}".encode()).hexdigest()[:16]
        if task_id in self.tasks:
            raise ValueError("this source obligation was already recorded and settled")
        task = {"id": task_id, "owner": owner, "what": normal(what), "source": evidence,
                "opened": opened.isoformat(), "source_at": message["at"], "due": due,
                "chase_date": chase, "status": "open", "thread": message["thread"],
                "topic": message["topic"],
                "pause": owner == "UB" and bool(re.search(r"\b(?:pause|stop|hold off)\b", quote, re.I))}
        self.record("opened", task, message_id)
        return {"task_id": task_id}

    def close_task(self, task_id: str, quote: str, message_id: str | None = None,
                   path: str | None = None) -> dict:
        """Settle an open obligation with later proof from its owing side or a later file in the shared folder."""
        if task_id not in self.tasks or self.tasks[task_id]["status"] != "open":
            raise ValueError("task must exist and be open")
        task = self.tasks[task_id]
        opened = datetime.fromisoformat(task["source_at"])
        quote = normal(quote)
        if not quote or (message_id is None) == (path is None):
            raise ValueError("supply a quote and exactly one of message_id or path")
        if message_id is not None:
            if message_id not in self.messages:
                raise ValueError("unknown project message")
            message = self.messages[message_id]
            if message["side"] != task["owner"] or datetime.fromisoformat(message["at"]) <= opened:
                raise ValueError("settlement must be later and from the side that owes the work")
            if quote not in normal(message["body"]):
                raise ValueError("quote must appear verbatim in the settlement message")
            if (quote.casefold() == task["source"]["quote"].casefold()
                or re.fullmatch(r"(?:thanks|thank you|received|acknowledged|noted|ok|got it|and|[, .!])+",
                                quote, re.I)):
                raise ValueError("a restatement or acknowledgement is not proof of completion")
            if task["pause"] and (message["thread"] != task["thread"] or not
                    re.search(r"\b(?:resume|proceed|continue|restart)\b", quote, re.I)):
                raise ValueError("a pause requires an explicit UB release for the same batch")
            evidence = source(message, quote)
        else:
            relative = Path(path)
            if relative.is_absolute():
                try:
                    relative = relative.relative_to(self.context["shared"])
                except ValueError:
                    raise ValueError("evidence path must be under the shared folder") from None
            key = relative.as_posix()
            files = self.context["files"]
            if ".." in relative.parts or key not in files or not files[key]:
                raise ValueError("evidence needs an existing shared file with a recorded evidence date")
            base = Path(self.context["shared"])
            file = base / relative
            proof = files[key]
            if (file.resolve() != file or not file.is_file() or
                    datetime.fromisoformat(proof["since"]) <= opened or
                    hashlib.sha256(file.read_bytes()).hexdigest() != proof["sha256"]):
                raise ValueError("shared evidence must exist, match the observed bytes and be later than the obligation")
            if task["pause"]:
                raise ValueError("a shared file cannot release a pause")
            evidence = {"path": key, "quote": quote, "date": proof["since"][:10]}
        self.record("settled", {**task, "status": "done", "settlement": evidence},
                    message_id if message_id in self.new else None)
        return {"task_id": task_id, "status": "done"}

    def skip_message(self, message_id: str, reason: str) -> dict:
        """Mark a message handled when it adds no new obligation and provides no settlement."""
        if message_id not in self.new:
            raise ValueError("message_id is not in this wake's new messages")
        if not reason.strip():
            raise ValueError("skip requires a reason")
        append_jsonl(self.out / "tasks.jsonl", {"wake": self.context["wake"], "event": "skipped",
                                              "handled": message_id, "reason": reason})
        return {"message_id": message_id, "status": "skipped"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("context", type=Path)
    WakeTools(parser.parse_args().context).run(transport="stdio")
