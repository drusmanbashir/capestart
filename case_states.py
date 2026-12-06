"""Reconcile the CapeStart case ledger from read-only inputs."""
import csv
import hashlib
import json
import re
import subprocess
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

import nibabel as nib
import nrrd
import numpy as np
from openpyxl import load_workbook

HEADERS = ("path annotated ub_notes capestart_notes report_morphology "
           "report_burden report_evidence date_added").split()

JOIN = re.compile(r"(?:CV|bonescv)_(\d{8})", re.I)
CASE_FILE = re.compile(r"images/((?:CV|bonescv)_\d{8})\.nii\.gz")
VERDICT = re.compile(r"^\s*(accepted|revise)\b", re.I)
DATE_ADDED_REQUIRED_FROM = "2026-12-03"
LEGACY = {"pilot", "batch1", "batch2", "batch2-commissioned"}
PILOT = {f"CV_{n:08d}" for n in (769, 2047, 3749, 6810, 11169, 12639)}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_jsonl(path):
    if path.exists():
        with path.open() as stream:
            return [json.loads(line) for line in stream]
    return []


def append_jsonl(path, row):
    with path.open("a") as stream:
        stream.write(json.dumps(row, ensure_ascii=False) + "\n")


def case_id(text):
    match = JOIN.fullmatch(str(text))
    return f"CV_{match[1]}" if match else None


def iso_day(value):
    if isinstance(value, date):
        return value.isoformat()[:10]
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(value)):
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            pass
    return None


def workbook_rows(path, out):
    if path.suffix == ".xls":
        with TemporaryDirectory(dir=out) as temp:
            subprocess.run([
                "libreoffice", f"-env:UserInstallation={Path(temp, 'profile').as_uri()}",
                "--headless", "--convert-to", "xlsx", "--outdir", temp, str(path),
            ], check=True, capture_output=True, timeout=90)
            return workbook_rows(Path(temp, path.stem + ".xlsx"), out)
    book = load_workbook(path, read_only=True, data_only=True, keep_links=False)
    try:
        return list(book.active.values)
    finally:
        book.close()


def table_rows(rows):
    columns, *values = rows
    names = [str(name).strip().lower().replace(" ", "_") for name in columns]
    for row in values:
        yield {key: cell for key, cell in zip(names, row) if cell is not None}


def path_case(value):
    value = str(value).rsplit("/", 1)[-1]
    return case_id(value.removesuffix(".nii.gz"))


def read_batches(folder, out):
    batches, selections = {}, {}
    for path in sorted(folder.iterdir()):
        name = path.stem
        if path.suffix not in {".xlsx", ".xls"} or not name.startswith(("batch", "pilot", "capestart_")):
            continue
        if "flags" in name or "private" in name:
            continue
        date_hint = re.search(r"\d{4}-\d{2}-\d{2}", name)
        family = ("batch3" if "2026-12-03" in name else
                  "batch2" if "2026-11-24" in name else name)
        for row in workbook_rows(path, out):
            case = next((key for cell in row if (key := path_case(cell))), None)
            if case is None:
                continue
            if "review" in name:
                if any(str(cell).strip().lower() in {"reject", "rejected"} for cell in row):
                    selections[case] = False
                continue
            day = next((day for cell in row if (day := iso_day(cell))),
                       date_hint[0] if date_hint else None)
            batches[case] = (family, day)
    return batches, selections


def read_pending(path, out):
    if not path.is_file():
        return []
    if path.suffix == ".csv":
        with path.open(newline="") as stream:
            rows = list(csv.reader(stream))
    else:
        rows = workbook_rows(path, out)
    result = []
    for row in table_rows(rows):
        case = next((key for cell in row.values() if (key := path_case(cell))), None)
        if case:
            result.append((case, row, row.get("patient", row.get("patient_id", case))))
    return result


def eligible_candidates(rows):
    candidates = set()
    patients = {patient for _, row, patient in rows if row.get("annotated")}
    excluded = set()
    for case, row, patient in rows:
        if row.get("annotated"):
            continue
        note = str(row.get("ub_notes", ""))
        reasons = " ".join(str(row.get(key, "")) for key in ("ub_notes", "heavy_reason", "report_burden"))
        if patient in patients or re.search(r"\b(?:heavy|duplicate|reject(?:ed)?|exclude[d]?)\b", reasons, re.I):
            excluded.add(case)
        elif not VERDICT.match(note):
            candidates.add(case)
            patients.add(patient)
    return candidates, excluded


def valid_label(seg, ct=None):
    if not seg.is_file():
        return False, "missing"
    try:
        with seg.open("rb") as stream:
            header = nrrd.read_header(stream)
            if "data file" in header or "datafile" in header:
                return False, "external data file"
            data = nrrd.read_data(header, stream)
        if not np.any(data):
            return False, "empty"
        if ct is not None and ct.is_file():
            image = nib.load(ct)
            directions = np.asarray(header["space directions"])
            spatial = np.isfinite(directions).all(axis=1)
            affine = image.affine.copy()
            space = header.get("space", "").lower()
            if space in {"left-posterior-superior", "lps"}:
                affine[:2] *= -1
            if (tuple(np.asarray(data.shape)[spatial]) != image.shape[:3]
                    or not np.allclose(directions[spatial], affine[:3, :3].T)
                    or not np.allclose(header["space origin"], affine[:3, 3])):
                return False, "geometry mismatch"
    except (nrrd.NRRDError, OSError, ValueError, KeyError, EOFError, IndexError):
        return False, "unreadable"
    return True, None


class Scan:
    def __init__(self, paths, state, now, inputs):
        self.paths = paths
        self.state = state
        self.now = now
        self.day = now.date().isoformat()
        self.inputs = inputs
        self.lines = []
        self.raised = []
        self.alerts = {}
        self.checks = {}
        self.evidence = {}
        self.events = []

    def alert(self, key, fact, **fields):
        line = {"fact": fact, **fields}
        self.alerts[key] = line
        if self.state.get("alerts", {}).get(key) != line:
            self.lines.append(line)

    def raise_cell(self, case, row, column, value, rule, **details):
        issue = {"case": case, "row": row, "column": column, "value": value, "rule": rule, **details}
        key = f"sheet:{case}:{column}:{rule}:{row}"
        self.alert(key, "sheet_violation", **issue)
        if self.state.get("alerts", {}).get(key) != self.alerts[key]:
            self.raised.append(issue)

    def predates_date_requirement(self, paths):
        """Use file creation as an upper bound on when an existing share was made."""
        if not all(path.is_file() for path in paths):
            return False
        result = subprocess.run(["stat", "--format=%W", "--", *paths],
                                capture_output=True, text=True)
        if result.returncode:
            return False
        births = [int(value) for value in result.stdout.splitlines()]
        return all(stamp > 0 and datetime.fromtimestamp(stamp, timezone.utc).date().isoformat()
                   < DATE_ADDED_REQUIRED_FROM for stamp in births)

    def sheet(self, values, batches):
        if isinstance(values, dict):
            return None
        if not values or Counter(values[0]) != Counter(HEADERS):
            self.raise_cell(None, 1, "header", values[0] if values else None, "shared sheet columns changed")
            return None
        old = self.state.get("sheet_rows", {})
        missing = self.state.get("missing_rows", {})
        candidates = defaultdict(list)
        for number, row in enumerate(values[1:], 2):
            cells = dict(zip(values[0], row))
            if not any(row):
                continue
            path = cells.get("path", "")
            result = CASE_FILE.fullmatch(str(path))
            if not result:
                self.raise_cell(None, number, "path", path, "path must be images/<case_id>.nii.gz")
                continue
            case = case_id(result[1])
            candidates[case].append((number, path, cells))
        result, present, unknown = {}, {}, {}
        for case, matches in candidates.items():
            if len(matches) != 1:
                for number, path, _ in matches:
                    self.raise_cell(case, number, "path", path, "path must be unique")
                present[case] = old[case] if case in old else matches[0][1]
                continue
            number, path, cells = matches[0]
            present[case] = path
            if case in old and path != old[case]:
                self.raise_cell(case, number, "path", path, "shared path must not change")
                present[case] = old[case]
                continue
            owner = cells.get("annotated") or ""
            notes = str(cells.get("ub_notes") or "")
            added = cells.get("date_added") or ""
            morphology = cells.get("report_morphology") or ""
            workbook_day = batches.get(case, (None, None))[1]
            if owner not in {"", "CS", "UB"}:
                self.raise_cell(case, number, "annotated", owner, "owner must be blank, CS or UB")
                owner = ""
            match = VERDICT.match(notes)
            if not match and re.search(r"accept|revis", notes, re.I):
                self.raise_cell(case, number, "ub_notes", notes, "verdict must be first word")
            if morphology not in {"lytic", "blastic", "mixed", "unspecified"}:
                self.raise_cell(case, number, "report_morphology", morphology, "invalid morphology")
            day = iso_day(added)
            if added and (not day or day > self.day):
                self.raise_cell(case, number, "date_added", added, "date_added must be YYYY-MM-DD and not future")
                day = None
            elif day and workbook_day and day != workbook_day:
                self.raise_cell(case, number, "date_added", added, "date_added must match the share date")
                day = workbook_day
            elif not added and workbook_day and workbook_day >= DATE_ADDED_REQUIRED_FROM:
                self.raise_cell(case, number, "date_added", added,
                                f"required for cases shared from {DATE_ADDED_REQUIRED_FROM}")
            elif not added and not workbook_day:
                unknown[case] = path
            result[case] = {"row": number, "owner": owner, "notes": notes,
                            "verdict": match[1].lower() if match else None, "shared": day or workbook_day}
        if unknown and not self.paths.sim:
            ds = self.paths.ds
            filed = {case_id(line.strip()) for line in (ds / "manifest.txt").read_text().splitlines()}
            for case, path in list(unknown.items()):
                shared = self.paths.shared / path
                if self.predates_date_requirement([shared]):
                    del unknown[case]
                elif case in filed:
                    name = f"{self.paths.project}_{case[3:]}.nii.gz"
                    if self.predates_date_requirement([ds / "images" / name, ds / "lms" / name]):
                        del unknown[case]
        if unknown:
            self.alert("unknown-share-date", "unknown_share_date", count=len(unknown), cases=sorted(unknown))
        disappeared = {case: missing.get(case, 0) + 1 for case in old.keys() - present.keys()}
        self.state["sheet_rows"] = {**old, **present}
        self.state["missing_rows"] = disappeared
        self.checks["sheet"] = {"result": "read succeeded", "retained": sorted(present)}
        return result

    def file_event(self, path):
        name = self.paths.name(path)
        receipt = self.inputs.get("files", {}).get(name, {})
        return receipt.get("event", name), receipt.get("at")

    def record_file(self, path, prior):
        name = self.paths.name(path)
        sha = digest(path)
        if prior and prior["sha256"] == sha:
            return prior
        event, at = self.file_event(path)
        proof_since = at or self.state.get("last_scan")
        if not at and self.state.get("scanned"):
            at = self.now.isoformat()
        return {"path": name, "sha256": sha, "evidence": event, "at": at, "proof_since": proof_since}

    def dataset_boxes(self):
        ds = self.paths.ds
        folder = ds / "segmentations"
        maps = {case for path in (ds / "lms").glob("*.nii.gz")
                if path.is_file() and (case := path_case(path))}
        markups = defaultdict(list)
        for path in sorted([*folder.glob("*"), *folder.glob("*/*")]):
            if path.parent == folder:
                prefix = path.name.split(".", 1)[0].split("_", 2)[:2]
                case = case_id("_".join(prefix))
            else:
                case = case_id(path.parent.name)
            if not case or not path.is_file():
                continue
            if path.name.endswith((".seg.nrrd", ".nii.gz")):
                maps.add(case)
            elif path.name.endswith(".mrk.json"):
                markups[case].append(path)
        boxes = {}
        for case in sorted(markups.keys() - maps):
            for path in markups[case]:
                try:
                    is_box = any(markup["type"] == "ROI" for markup in json.loads(path.read_text())["markups"])
                except (ValueError, KeyError, TypeError):
                    name = self.paths.name(path)
                    self.alert(f"invalid-markup:{name}", "invalid_dataset_markup", case=case, evidence=name)
                    continue
                if is_box:
                    boxes[case] = path
                    break
        return boxes, maps

    def cases(self, rows, batches, excluded, candidates, proposed):
        shared, ds = self.paths.shared, self.paths.ds
        prev = self.state.get("cases", {})
        manifest = [case for line in (ds / "manifest.txt").read_text().splitlines()
                    if (case := case_id(line.strip()))]
        dataset_boxes, dataset_maps = self.dataset_boxes()
        ct = {case: path for path in (shared / "images").glob("*.nii.gz") if (case := path_case(path))}
        returns = {case: path for path in (shared / "segmentations").iterdir()
                   if (case := case_id(path.name)) and path.is_dir()}
        feedback = {case: path for path in (shared / "feedback_ub").glob("*.seg.nrrd")
                    if (case := case_id(path.name.removesuffix(".seg.nrrd")))}
        for folder in (shared / "feedback_ub", shared.parent / "tutorials"):
            for path in folder.glob("**/*"):
                if path.is_file() and not path.is_symlink():
                    _, at = self.file_event(path)
                    if at:
                        self.evidence[path.relative_to(shared.parent).as_posix()] = {
                            "since": at, "sha256": digest(path)}
        private = {}
        for folder in self.paths.private:
            for path in sorted(folder.glob("**/*.seg.nrrd")):
                case = case_id(path.name.removesuffix(".seg.nrrd"))
                if case and case not in private:
                    private[case] = path
        final = set()
        for case in set(manifest):
            named = f"{self.paths.project}_{case[3:]}.nii.gz"
            image, label = ds / "images" / named, ds / "lms" / named
            if image.is_file() and label.is_file():
                try:
                    ct_header, label_header = nib.load(image), nib.load(label)
                    if ct_header.shape == label_header.shape and np.allclose(ct_header.affine, label_header.affine):
                        final.add(case)
                except (OSError, ValueError, nib.filebasedimages.ImageFileError):
                    continue
        duplicates = sorted(case for case, count in Counter(manifest).items() if count > 1)
        unpaired = sorted(set(manifest) - final)
        self.checks["A7"] = {
            "result": len(final) >= 100, "verified_pairs": len(final),
            "duplicate": duplicates[0] if len(duplicates) == 1 else duplicates,
            "missing_label": unpaired[0] if len(unpaired) == 1 else unpaired,
        }
        if duplicates or unpaired:
            self.alert("manifest", "check_block", check="A7", duplicate=duplicates, unpaired=unpaired)
        keys = set(ct) | set(returns) | set(feedback) | set(manifest) | candidates | set(proposed) | set(dataset_boxes)
        results, valid, info = {}, {}, []
        for case in sorted(keys):
            old = prev.get(case, {})
            folder, scan = returns.get(case), ct.get(case)
            returned = folder / f"{case}.seg.nrrd" if folder else None
            row = rows.get(case, {})
            batch, share_day = batches.get(case, (None, None))
            if not self.paths.sim and case in PILOT:
                batch = "pilot"
            share_day = row.get("shared") or share_day
            owner, verdict = row.get("owner", ""), row.get("verdict")
            boxes = sorted(folder.glob("*.mrk.json")) if folder else []
            private_map = private.get(case)
            box_evidence = dataset_boxes.get(case)
            if boxes and (private_map or case not in dataset_maps):
                box_evidence = boxes[0]
            current = dict(old)
            current.setdefault("round", 0)
            fresh_return = None
            fb = None
            if case in feedback:
                fb = self.record_file(feedback[case], old.get("feedback"))
                current["feedback"] = fb
                if fb.get("proof_since"):
                    self.evidence[feedback[case].relative_to(shared.parent).as_posix()] = {
                        "since": fb["proof_since"], "sha256": fb["sha256"]}
            if returned and returned.is_file():
                record = self.record_file(returned, old.get("return"))
                if old.get("return") == record and "return_problem" in old:
                    reason = old["return_problem"]
                else:
                    _, reason = valid_label(returned, scan)
                current.update({"return": record, "return_problem": reason})
                if reason:
                    self.alert(f"invalid-return:{case}", "invalid_return", case=case,
                               path=self.paths.name(returned), evidence=reason)
                else:
                    fresh_return = record
                    valid[case] = record
                    if record.get("proof_since"):
                        self.evidence[returned.relative_to(shared.parent).as_posix()] = {
                            "since": record["proof_since"], "sha256": record["sha256"]}
                    if "first_return" not in current:
                        current["first_return"] = record["at"]
            elif folder and not boxes and batch not in LEGACY:
                self.alert(f"invalid-return:{case}", "invalid_return", case=case,
                           path=self.paths.name(folder), evidence="missing canonical full map")
            if folder and folder.is_dir():
                for path in folder.iterdir():
                    if (path.is_dir() or (path != returned and path.suffix.lower() not in {".mrml", ".png", ".mrb"}
                                         and path not in boxes)):
                        self.alert(f"stray:{path}", "stray_return_file", case=case, evidence=self.paths.name(path))
            if (folder is not None and (fresh_return or boxes)) and row and owner != "CS":
                self.raise_cell(case, row["row"], "annotated", owner,
                                "CapeStart return requires CS", path=self.paths.name(folder))
            if (fresh_return or boxes or self.state.get("missing_rows", {}).get(case, 0) >= 2) and not row:
                missing = self.state.get("missing_rows", {}).get(case, 0)
                if missing >= 2 or (not missing and case not in self.state["sheet_rows"]):
                    self.raise_cell(case, None, "path", None, "row missing",
                                    path=self.paths.name(returned if fresh_return else folder or scan))
            if owner == "CS" and scan and folder is None:
                info.append(case)

            new_state, entry, evidence, sha = self.case_state(
                case, current, old, scan, boxes, box_evidence, batch, share_day, owner, verdict, row,
                fresh_return, fb, private_map, case in final, proposed.get(case), case in candidates)
            if new_state is None:
                continue
            changed = (old.get("state"), old.get("sha256")) != (new_state, sha) or (entry and not old.get("entry"))
            if changed:
                current.update(state=new_state, entry=entry, evidence=evidence, sha256=sha)
                self.log(case, current, "state", evidence, sha)
                if new_state == "revision_awaiting_handoff":
                    self.lines.append({"fact": "handoff_pending", "case": case, "evidence": evidence})
            results[case] = current
        for case in prev.keys() - results.keys():
            self.log(case, prev[case], "removed", prev[case]["evidence"], prev[case]["sha256"])
        counts = Counter(row["state"] for row in results.values())
        self.checks["A1"] = {"result": True, "required": len(results),
                             "excluded": sorted(excluded)}
        if info or ct:
            self.checks["ownership"] = {"with_capestart": counts["with_capestart"],
                                        "with_operator": counts["with_operator"], "cs_no_return": info}
        if info:
            self.alert("ownership", "ownership_information", cases=info)
        batch3 = {case for case, (batch, _) in batches.items() if batch == "batch3"}
        if batch3:
            returned_cases = set(valid) | {case for case in final if "first_return" in results[case]}
            missing = sorted(batch3 - returned_cases)
            count = len(batch3) - len(missing)
            self.checks["A4"] = {"result": not missing, "required": len(batch3),
                                 "valid_returns": count, "actual_paths": count, "missing": missing}
            previous = self.state.get("checks", {}).get("A4")
            if previous != self.checks["A4"]:
                self.lines.append({"fact": "check_changed", "check": "A4", **self.checks["A4"]})
        self.check_tasks(results, counts, candidates, proposed)
        return results

    def case_state(self, case, current, old, scan, boxes, box_evidence, batch, share_day, owner, verdict, row,
                   returned, feedback, private, final, proposed, candidate):
        if final:
            key = f"{self.paths.project}_{case[3:]}.nii.gz"
            path = self.paths.ds / "images" / key
            evidence, at = self.file_event(path)
            if returned:
                self.alert(f"late-return:{case}", "late_return", case=case, evidence=returned["path"])
            return "final", at[:10] if at else None, evidence, old.get("sha256")
        approval = self.inputs.get("approvals", {}).get(case)
        if approval and verdict == "accepted":
            approved = self.paths.from_name(approval["path"])
            if approved.is_file() and digest(approved) != approval["sha256"]:
                self.alert(f"filing:{case}", "filing_blocked", case=case, evidence="approval hash changed")
                verdict = None
        prior_state = old.get("state")
        notes = row.get("notes", "")
        row_event = self.inputs.get("verdicts", {}).get(case, {})
        review = approval if verdict == "accepted" else row_event
        review = review or {}
        picked = returned
        if owner == "UB" and private:
            if valid_label(private, scan)[0]:
                picked = self.record_file(private, old.get("operator_map"))
                current["operator_map"] = picked
        if picked is None and feedback and verdict == "accepted":
            if valid_label(self.paths.from_name(feedback["path"]), scan)[0]:
                picked = feedback
        picked_sha = picked["sha256"] if picked else None
        changed_cell = notes != old.get("notes")
        explicit = (review.get("event") and review["event"] != old.get("verdict_event") and
                    (not review.get("sha256") or picked_sha == review["sha256"]) and
                    (changed_cell or bool(review.get("fresh")) or approval is not None))
        previously_reviewed = old.get("reviewed_sha")
        current["notes"] = notes
        current["round"] = old.get("round", 0)
        can_review = explicit or (changed_cell and picked_sha != previously_reviewed)
        confirmation = self.inputs.get("unchanged", {}).get(case)
        handoff_on = old.get("handoff_at")
        confirmed = (confirmation and confirmation["event"] != old.get("return_confirmation") and
                     (not handoff_on or confirmation["at"][:10] >= handoff_on[:10]))
        new_return = returned and (returned["sha256"] != old.get("handoff_return_sha") or confirmed)
        in_handoff = prior_state == "capestart_review"
        if in_handoff and not new_return:
            return prior_state, old["entry"], old["evidence"], old["sha256"]
        handoff = self.handoff(case, feedback, old) if feedback else None
        if picked_sha and verdict and can_review and (not in_handoff or explicit):
            current.update(reviewed_sha=picked_sha, verdict_event=review.get("event"))
            out = "accepted_awaiting_filing" if verdict == "accepted" else "revision_awaiting_handoff"
            evidence = review.get("event", picked["evidence"])
            at = review.get("at") or (self.now.isoformat() if self.state.get("scanned") else None)
            if verdict == "revise":
                current["round"] += 1
                current["handoff_return_sha"] = picked_sha
            self.log(case, current, verdict, evidence, picked_sha)
            if verdict == "accepted" or not handoff:
                return out, at[:10] if at else None, evidence, picked_sha
            prior_state = out
        if (prior_state == "accepted_awaiting_filing" and picked_sha == old.get("sha256")
                and verdict == "accepted"):
            return prior_state, old["entry"], old["evidence"], picked_sha
        if prior_state == "revision_awaiting_handoff" and not handoff:
            return prior_state, old["entry"], old["evidence"], old["sha256"]
        legacy_feedback = feedback and not returned and (batch in LEGACY or box_evidence or prior_state == "map_draft")
        if (handoff and prior_state == "revision_awaiting_handoff") or legacy_feedback:
            current["handoff_return_sha"] = returned["sha256"] if returned else None
            at = handoff["at"] if handoff else None
            evidence = handoff["event"] if handoff else feedback["evidence"]
            if handoff:
                current["handoff_at"] = at
                self.log(case, current, "handoff", evidence, feedback["sha256"])
            return "capestart_review", at[:10] if at else None, evidence, feedback["sha256"]
        if returned:
            if confirmed:
                current["return_confirmation"] = confirmation["event"]
            at = confirmation["at"] if confirmed else returned["at"]
            return "rad_review", at[:10] if at else None, returned["evidence"], returned["sha256"]
        if owner == "UB" and scan:
            return "with_operator", share_day if not old else self.day, self.paths.name(scan), None
        if box_evidence:
            path = private or box_evidence
            evidence, at = self.file_event(path)
            at = at or datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
            return "map_draft" if private else "box_only", at[:10], evidence, None
        if scan:
            return "with_capestart", share_day, self.paths.name(scan), None
        if boxes or current.get("return"):
            path = boxes[0] if boxes else self.paths.from_name(current["return"]["path"])
            return "with_capestart", None, self.paths.name(path), None
        if proposed:
            return "proposed", self.day if self.state.get("scanned") else None, proposed, None
        if candidate:
            return "candidate", None, self.paths.name(self.paths.pending), None
        return None, None, None, None

    def handoff(self, case, feedback, old):
        if self.paths.sim:
            if feedback != old.get("feedback") and feedback["at"]:
                return {"at": feedback["at"], "event": feedback["evidence"]}
            return None
        if case in PILOT and not old.get("handoff_at"):
            return {"at": "2026-11-25", "event": feedback["path"]}
        since = max(filter(None, (feedback.get("proof_since"), old.get("handoff_at"))), default="")
        for message in reversed(self.state.get("project", [])):
            body = message["body"]
            if (message["side"] == "UB" and message["at"] > since and case in body and
                    re.search(r"\b(?:uploaded|placed|shared|sent|ready for .*review)\b", body, re.I) and
                    re.search(r"feedback_ub|for (?:your|capestart) review", body, re.I)):
                return {"at": message["at"], "event": message["id"]}
        return None

    def log(self, case, data, event, evidence, sha):
        self.events.append({
            "ts": self.now.isoformat(), "case_id": case, "round": data["round"],
            "event": event, "evidence": evidence, "sha256": sha,
            "source": "scan" if self.state.get("scanned") else "backfill",
            **({"case": data.copy()} if event == "state" else {}),
        })

    def check_tasks(self, cases, counts, candidates, proposed):
        ages = {case: (self.now.date() - date.fromisoformat(row["entry"])).days
                for case, row in cases.items() if row["state"] == "rad_review" and row["entry"]}
        oldest = max(ages, key=ages.get) if ages else None
        days = ages[oldest] if oldest else 0
        unknown = sorted(case for case, row in cases.items() if row["state"] == "rad_review" and not row["entry"])
        self.checks["A5"] = {"result": days <= 3 if not unknown or days > 3 else None,
                             "limit": 3, "days": days, "unknown": unknown}
        if days > 3:
            self.checks["A5"]["case"] = oldest
            for case, age in ages.items():
                if age > 3:
                    self.alert(f"review-age:{case}", "review_age_block", case=case, limit=3)
        settings = self.inputs.get("settings", {})
        threshold = settings.get("test_K_active", 10)
        self.checks["A6"] = {"result": counts["with_capestart"] < threshold,
                             "active": counts["with_capestart"], "threshold": threshold,
                             "eligible": sorted(candidates - cases.keys() | {c for c in candidates
                                                   if c in cases and cases[c]["state"] in {"candidate", "proposed"}}),
                             "proposal": sorted(c for c in proposed if cases[c]["state"] == "proposed"),
                             "approve": False}
        start = settings.get("count_from", "2026-12-05")
        new = sum(bool(row.get("first_return") and row["first_return"][:10] >= start)
                  for row in cases.values())
        self.checks["cost-review"] = {"new_distinct_cs": new,
                                      "threshold_reached": new >= settings.get("cost_review_at", 30)}
        if self.checks["cost-review"]["threshold_reached"]:
            self.alert("cost-review", "cost_review", check="cost-review", action="UB to decide cost and continuation")
        proposals = self.checks["A6"]["proposal"]
        approved = set(self.inputs.get("proposal_approvals", {}))
        self.checks["A6"]["approve"] = bool(proposals and set(proposals) <= approved)
        if self.checks["A6"]["result"] and (self.checks["A6"]["eligible"] or proposals):
            self.alert("next-batch", "next_batch", check="A6", active=counts["with_capestart"],
                       cases=proposals, approved=self.checks["A6"]["approve"])

    def run(self, values):
        paths = self.paths
        if isinstance(values, dict) or not values or Counter(values[0]) != Counter(HEADERS):
            self.sheet(values, {})
            self.checks.update(self.state.get("checks", {}))
            self.checks["sheet"] = {"result": "blocked", "suppress_dependent_actions": True,
                                    "retain_last_success": True}
            if not self.state.get("sheet_blocked"):
                self.lines.append({"fact": "input_block", "input": "sheet"})
            self.state["sheet_blocked"] = True
            return self.state.get("cases", {})
        if self.state.pop("sheet_blocked", False):
            self.lines.append({"fact": "input_recovered", "input": "sheet"})
        batches, selections = read_batches(paths.ds / "spreadsheets", paths.out)
        pending = read_pending(paths.pending, paths.out)
        candidates, excluded = eligible_candidates(pending)
        excluded.update(case for case, accepted in selections.items() if not accepted)
        candidates.difference_update(excluded)
        proposed = {}
        for path in paths.proposal.glob("*/images/*.nii.gz"):
            case = path_case(path)
            if not case or case not in candidates:
                continue
            pack = path.parent.parent
            if (any((pack / "jpgs").glob(f"{case}*.jpg")) and
                    any(path.suffix in {".csv", ".xlsx", ".xls"} for path in pack.iterdir())):
                proposed[case] = paths.name(pack)
        rows = self.sheet(values, batches)
        unknown = []
        for path in paths.shared.iterdir():
            if path.name not in {"images", "segmentations", "feedback_ub", "cases.json"} and path.suffix != ".gdsheet":
                unknown.append(paths.name(path))
        for path in (paths.shared / "segmentations").iterdir():
            if not path.is_dir() or not case_id(path.name):
                unknown.append(paths.name(path))
        if unknown:
            self.alert("layout", "blocked_layout", evidence=sorted(unknown), action="request UB decision")
        if unknown or "layout" in self.state.get("alerts", {}):
            self.checks["layout"] = {"unknown": sorted(unknown),
                                     "action": "request UB decision" if unknown else "verified UB tidy",
                                     "extra_cases": 0}
        results = self.cases(rows, batches, excluded, candidates, proposed)
        annotations = {case: str(row.get("annotated", "")).lower() for case, row, _ in pending}
        for case in self.inputs.get("proposal_approvals", {}):
            if case not in results or results[case]["state"] != "with_capestart":
                continue
            if case not in rows or annotations.get(case) != "capestart":
                self.alert(f"sharing:{case}", "share_sheet_pending", case=case,
                           shared_sheet=case in rows, pending_sheet=annotations.get(case) == "capestart")
        previous = self.state.get("alerts", {})
        for key in previous.keys() - self.alerts.keys():
            line = previous[key]
            if line["fact"] == "sheet_violation":
                self.lines.append({"fact": "sheet_violation_cleared", "case": line["case"],
                                   "column": line["column"]})
            elif key == "layout" or key == "manifest" or key.startswith("filing:"):
                self.lines.append({"fact": "block_cleared", "check": key.split(":")[0]})
        grouped = defaultdict(list)
        for case, row in results.items():
            if self.state.get("cases", {}).get(case, {}).get("state") != row["state"]:
                record = row.get("return") if row["state"] in {"rad_review", "accepted_awaiting_filing"} else (
                    row.get("feedback") if row["state"] == "capestart_review" else None)
                source_path = record["path"] if record else row["evidence"]
                grouped[row["state"]].append((case, source_path))
        for new, changes in grouped.items():
            if len(changes) > 5:
                self.lines.append({"fact": "case_transition", "state": new, "count": len(changes),
                                   "cases": [case for case, _ in changes], "evidence": [path for _, path in changes]})
            else:
                self.lines.extend({"fact": "case_transition", "state": new, "case": case, "evidence": path}
                                  for case, path in changes)
        for event in self.events:
            append_jsonl(self.paths.out / "changes.jsonl", event)
        if "queued_brief" in self.state:
            self.state["queued_brief"] = [
                line for line in self.state["queued_brief"]
                if not (line["fact"] == "unknown_share_date" and "row" in line)
                and not (line["fact"] == "invalid_return" and line.get("evidence") == "boxes require a legacy batch")
            ]
        self.state.update(cases=results, alerts=self.alerts, scanned=True, last_scan=self.now.isoformat())
        return results


def write_cases(path, journal):
    cases = {}
    for event in read_jsonl(journal):
        case = event["case_id"]
        if event["event"] == "state":
            cases[case] = event["case"]
        elif event["event"] == "removed":
            cases.pop(case, None)
    temp = path.with_suffix(".tmp")
    with temp.open("w", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t")
        writer.writerow(("case_id", "state", "entry", "round", "evidence", "sha256"))
        writer.writerows((case, row["state"], row["entry"], row["round"], row["evidence"], row["sha256"])
                         for case, row in sorted(cases.items()))
    temp.replace(path)
