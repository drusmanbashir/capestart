"""Compare authored facts and write the dated trace."""
import json
import re
from collections import Counter
from copy import deepcopy

from sim.world import json_write

PERSISTENT = ("states", "checks", "tasks", "drafts")
DAILY = ("raised", "draft_effects", "sends", "brief")
VERDICTS = ("PASS", "FAIL", "DESIGN GAP", "FIXTURE ERROR")
CASE_ID = re.compile(r"(?:CV|bonescv)_(\d{8})")


def compare(expected, observed):
    return "PASS" if comparable(expected) == comparable(observed) else "FAIL"


def comparable(value):
    if isinstance(value, dict):
        return {
            CASE_ID.sub(r"CV_\1", key): comparable(item)
            for key, item in value.items() if key not in {"product_task_id", "display_text"}
        }
    if isinstance(value, list):
        facts = [comparable(item) for item in value]
        if all(isinstance(item, dict) for item in value):
            return sorted(facts, key=lambda item: json.dumps(item, sort_keys=True))
        return facts
    if isinstance(value, str) and CASE_ID.fullmatch(value):
        return CASE_ID.sub(r"CV_\1", value)
    return value


def update(current, changes):
    for key, value in changes.items():
        if value is None:
            current.pop(key, None)
        else:
            current[key] = deepcopy(value)


def verdict(scenario, day, field, status, expected, observed, evidence):
    return {"scenario": scenario, "date": day, "field": field, "verdict": status,
            "expected": expected, "observed": observed, "evidence": evidence}


class Oracle:
    def __init__(self, starting):
        self.current = {field: deepcopy(starting.get(field, {})) for field in PERSISTENT}

    def checkpoint(self, scenario, day, frames, citations, observed):
        daily = {field: [] for field in DAILY}
        expected_world = {}
        gaps = {}
        gap_owner = {}
        for frame in frames:
            for field in PERSISTENT:
                update(self.current[field], frame.get(field, {}))
            for field in DAILY:
                daily[field].extend(frame.get(field, []))
            expected_world.update(frame.get("world", {}))
            for field, gap in frame.get("gap", {}).items():
                gaps[field] = gap
                gap_owner[field] = frame.get("scenario", scenario)
        lines = []
        for delivery in daily["brief"]:
            lines.extend(delivery["lines"] if "lines" in delivery else [delivery])
        daily["brief"] = [{"deliveries": 1, "lines": lines}] if lines else []
        expected = {**deepcopy(self.current), **daily}
        results = []
        task_ids = match_tasks(expected["tasks"], observed["tasks"])
        for field, value in expected.items():
            actual = observed[field]
            field_gaps = [key.split(".")[1:] for key in gaps if key.startswith(field + ".")]
            determinate, compared = without(value, field_gaps), without(actual, field_gaps)
            if field == "checks":
                # Checks publish diagnostics even on days with no authored checkpoint for them.
                compared = {key: compared[key] for key in determinate.keys() & compared.keys()}
            if field == "tasks":
                actual_names = {key: task_ids.get(key, key) for key in compared}
                compared = {actual_names[key]: item for key, item in compared.items()}
            elif field in {"brief", "drafts", "draft_effects", "sends"}:
                compared = map_task_ids(compared, task_ids)
            status = "PASS" if matches(determinate, compared, keyed=field in PERSISTENT) else "FAIL"
            results.append(verdict(scenario, day, field, status, value, actual, citations))
        for field, gap in gaps.items():
            results.append(verdict(gap_owner[field], day, field, "DESIGN GAP", gap, None, gap["evidence"]))
        return expected, expected_world, results



ACTION_WORDS = {
    "send": "report", "provide": "report", "share": "report",
    "separately": "separate", "overlapping": "overlap", "lesions": "lesion",
    "decide": "answer", "confirm": "answer", "clarify": "answer", "advise": "answer",
    "ready": "readiness", "numbers": "count", "number": "count",
    "notify": "notice", "notification": "notice",
}
COMMON_WORDS = set("a an and are as be by for how if in is it need of on or should that the to when whether with".split())


def action_words(text):
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    return {ACTION_WORDS.get(word, word) for word in tokens if word not in COMMON_WORDS}


def quote_words(text):
    return " ".join(text.split()).casefold().removeprefix("please ").rstrip(".?!")


def matches(expected, observed, keyed=False):
    if isinstance(expected, dict) and isinstance(observed, dict):
        if keyed and expected.keys() != observed.keys():
            return False
        for key, value in expected.items():
            if key not in observed:
                return False
            actual = observed[key]
            if key == "what" and isinstance(value, str) and isinstance(actual, str):
                wanted, got = action_words(value), action_words(actual)
                # Evidence is checked separately. Permit one wording difference in a longer action.
                if not wanted or len(wanted - got) > int(len(wanted) >= 4):
                    return False
            elif key == "quote" and isinstance(value, str) and isinstance(actual, str):
                if quote_words(value) != quote_words(actual):
                    return False
            elif not matches(value, actual):
                return False
        return True
    if isinstance(expected, list) and isinstance(observed, list) and all(isinstance(row, dict) for row in expected):
        remaining = list(observed)
        for fact in expected:
            paired = next((i for i, row in enumerate(remaining) if matches(fact, row)), None)
            if paired is None:
                return False
            remaining.pop(paired)
        return not remaining
    return compare(expected, observed) == "PASS"


def match_tasks(expected, observed):
    result = {}
    for name, item in expected.items():
        matches_by_source = [key for key, actual in observed.items() if key not in result and
                             matches(item.get("source", {}), actual.get("source", {}))]
        same_action = [key for key in matches_by_source if
                       matches({"what": item["what"]}, {"what": observed[key]["what"]})]
        if len(same_action) == 1:
            result[same_action[0]] = name
        elif len(matches_by_source) == 1:
            result[matches_by_source[0]] = name
    return result


def map_task_ids(value, task_ids):
    if isinstance(value, list):
        return [map_task_ids(item, task_ids) for item in value]
    if isinstance(value, dict):
        return {task_ids.get(key, key): task_ids.get(item, item) if key == "task" else map_task_ids(item, task_ids)
                for key, item in value.items()}
    return value


def without(value, paths):
    """Remove only the exact disputed leaves from a comparison."""
    result = deepcopy(value)
    for path in paths:
        current = result
        for component in path[:-1]:
            if isinstance(current, dict) and component in current:
                current = current[component]
            else:
                current = None
                break
        if isinstance(current, dict):
            current.pop(path[-1], None)
        elif isinstance(current, list):
            current[:] = [item for item in current if not isinstance(item, dict)
                          or (item.get("fact") != path[-1] and item.get("rule", "").replace(" ", "_") != path[-1])]
            for item in current:
                if isinstance(item, dict) and "lines" in item:
                    item["lines"] = [fact for fact in item["lines"] if fact["fact"] != path[-1]]
            current[:] = [item for item in current if not isinstance(item, dict)
                          or "lines" not in item or item["lines"]]
    return result


def report(root, rows, plans):
    counts = Counter(row["verdict"] for row in rows)
    summary = {status: counts[status] for status in VERDICTS}
    json_write(root / "report.json", {"counts": summary, "runs": plans, "results": rows})
    lines = ["# wf-capestart simulation", "", f"{len(plans)} world replays.",
             "", *[f"- **{key}** {value}" for key, value in summary.items()], "",
             "PASS covers authored checkpoint comparisons and actor readbacks.",
             "", "## Design gaps", "", "| Scenario | Date | Field | Gap | Evidence | Proposed fix |",
             "|---|---|---|---|---|---|"]
    for row in rows:
        if row["verdict"] == "DESIGN GAP":
            gap = row["expected"]
            cells = (row["scenario"], row["date"], row["field"], gap["issue"],
                     ", ".join(gap["evidence"]), gap["fix"])
            lines.append("| " + " | ".join(str(cell).replace("|", "\\|") for cell in cells) + " |")
    errors = [row for row in rows if row["verdict"] in {"FAIL", "FIXTURE ERROR"}]
    if errors:
        lines.extend(["", "## Failures", ""])
        for row in errors:
            lines.append(f"- {row['scenario']} {row['date']} {row['field']} — {row['observed']}")
    lines.extend(["", "## Traces", ""])
    for plan in plans:
        lines.append(f"- {plan['name']} · {plan['start']} through {plan['end']} · "
                     f"[expected checkpoints]({plan['name']}/expected) · "
                     f"[observed actor readbacks]({plan['name']}/observed)")
    (root / "report.md").write_text("\n".join(lines) + "\n")
    return summary
