"""Compare authored facts and write the dated trace."""
import json
import re
from collections import Counter
from copy import deepcopy

from sim.world import json_write

PERSISTENT = ("states", "checks", "tasks", "drafts")
DAILY = ("raised", "draft_effects", "sends", "brief")
VERDICTS = ("PASS", "FAIL", "DESIGN GAP", "SUT UNBUILT", "FIXTURE ERROR")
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

    def checkpoint(self, scenario, day, frames, citations, observed=None):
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
        for field, value in expected.items():
            actual = None if observed is None else observed[field]
            if observed is None:
                status = "SUT UNBUILT"
            else:
                field_gaps = [key.split(".")[1:] for key in gaps if key.startswith(field + ".")]
                determinate, compared = without(value, field_gaps), without(actual, field_gaps)
                if field == "tasks":
                    determinate = list(determinate.values())
                    compared = list(compared.values())
                status = compare(determinate, compared)
            results.append(verdict(scenario, day, field, status, value, actual, citations))
        for field, gap in gaps.items():
            results.append(verdict(gap_owner[field], day, field, "DESIGN GAP", gap, None, gap["evidence"]))
        return expected, expected_world, results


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
                          or item.get("fact") != path[-1]]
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
             "PASS covers fixture readbacks. Workflow decisions require the workflow implementation.",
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
