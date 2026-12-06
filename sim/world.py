"""Actor-owned files and the local values table."""
import hashlib
import json
import re
import shutil
import stat
from pathlib import Path

import nibabel as nib
import nrrd
import numpy as np
from openpyxl import Workbook, load_workbook
from PIL import Image


BASE = Path("/s/agent_rw/tmp/wf-capestart-sim")
OF = "world/shared/bones"
DS = "world/ds"
SHEET = f"{OF}/cases.json"
PENDING = f"{DS}/spreadsheets/pending.xlsx"
HEADERS = ("path annotated ub_notes capestart_notes report_morphology "
           "report_burden report_evidence date_added").split()
LIVE_SHEET = "11JCWmwkhhuSposN19Z_slZO_8D8pr2eXorvJPj8hT8I"
CASE = re.compile(r"CV_\d{8}")
AFFINE = np.diag([1.25, 1.5, 2.0, 1.0])
AFFINE[:3, 3] = [-10, 20, 30]
GRID = (8, 8, 8)


class SafetyError(ValueError):
    pass


class FixtureError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise FixtureError(message)


def require_safe(condition, message):
    if not condition:
        raise SafetyError(message)


def fixture_path(root, name):
    path = Path(name)
    require_safe(not path.is_absolute() and path.parts and ".." not in path.parts,
                 f"invalid fixture path: {name}")
    target = root
    for part in path.parts:
        target = target / part
        # lstat checks the local entry without following a hostile link.
        try:
            entry = target.lstat()
        except FileNotFoundError:
            continue
        require_safe(stat.S_ISDIR(entry.st_mode) or
                     (stat.S_ISREG(entry.st_mode) and entry.st_nlink == 1),
                     f"non-private fixture entry: {target}")
    return target


def sheet_path(root, sheet):
    require_safe(sheet == SHEET and LIVE_SHEET not in sheet, "only the fixture cases table is allowed")
    return fixture_path(root, sheet)


def json_write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def json_read(path):
    return json.loads(path.read_text())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ct_name(case):
    require(bool(CASE.fullmatch(case)), f"invalid synthetic case ID: {case}")
    return f"images/{case}.nii.gz"


def seg_name(case):
    return f"segmentations/{case}/{case}.seg.nrrd"


def seg_data(variant):
    data = np.zeros(GRID, dtype=np.uint8)
    if variant != "empty":
        index = {"v1": 2, "v2": 3, "v3": 4, "shifted": 2}[variant]
        data[index:index + 2, 2:4, 2:4] = 1
    return data


def segmentation(path, variant):
    if variant == "corrupt":
        path.write_bytes(b"Synthetic unreadable segmentation\n")
        try:
            nrrd.read(str(path))
        except nrrd.NRRDError:
            return {"readable": False}
        raise FixtureError(f"corrupt map decoded unexpectedly: {path}")
    origin = AFFINE[:3, 3].copy()
    if variant == "shifted":
        origin[0] += 5
    header = {
        "space": "right-anterior-superior", "space directions": AFFINE[:3, :3].T,
        "space origin": origin, "kinds": ["domain"] * 3,
        "Segmentation_ContainedRepresentationNames": "Binary labelmap|",
        "Segmentation_MasterRepresentation": "Binary labelmap",
        "Segmentation_ReferenceImageExtentOffset": "0 0 0",
        "Segment0_ID": "Segment_1", "Segment0_Name": "Bone lesion",
        "Segment0_LabelValue": "1", "Segment0_Layer": "0",
        "Segment0_Color": "0.9 0.2 0.1", "Segment0_Extent": "0 7 0 7 0 7",
    }
    data = seg_data(variant)
    nrrd.write(str(path), data, header)
    actual, actual_header = nrrd.read(str(path))
    require(np.array_equal(actual, data) and np.allclose(actual_header["space origin"], origin)
            and np.allclose(actual_header["space directions"], AFFINE[:3, :3].T),
            f"segmentation fixture did not round-trip: {path}")
    return {"readable": True, "foreground_voxels": int(np.count_nonzero(actual)),
            "aligned_to_fixture_ct": bool(np.allclose(actual_header["space origin"], AFFINE[:3, 3]))}


class World:
    def __init__(self, root):
        self.root = root
        self.sheet_available = True
        self.mail_available = True
        self.approvals = {}
        self.items = {}
        for name in (f"{OF}/images", f"{OF}/segmentations", f"{OF}/feedback_ub",
                     "world/shared/tutorials", f"{DS}/images", f"{DS}/lms",
                     f"{DS}/segmentations", f"{DS}/spreadsheets", "world/proposal/bones",
                     "world/seg_batch2", "world/public", "control", "expected", "observed",
                     "always_on/wf-capestart"):
            self.path(name).mkdir(parents=True, exist_ok=True)
        json_write(sheet_path(root, SHEET), [HEADERS])
        self.path(f"{DS}/manifest.txt").touch()
        self.workbook(PENDING, [["case_id", "path", "annotated", "ub_notes", "patient", "report_morphology"]])

    def path(self, name):
        return fixture_path(self.root, name)

    def table(self):
        return json_read(sheet_path(self.root, SHEET))

    def save_table(self, values):
        json_write(sheet_path(self.root, SHEET), values)
        require(self.table() == values, "receiver did not read back the written sheet")

    def rows(self, case):
        columns, *rows = self.table()
        index = columns.index("path")
        return [number for number, row in enumerate(rows, 2) if row[index] == ct_name(case)]

    def edit(self, actor, case, column, value):
        columns = {"UB": {"annotated", "ub_notes", "date_added"}, "Finney": {"capestart_notes"}}
        require_safe(column in columns[actor], f"{actor} cannot edit {column}")
        values = self.table()
        rows = self.rows(case)
        require(len(rows) == 1, f"sheet edit requires one row: {case}, found {rows}")
        values[rows[0] - 1][values[0].index(column)] = value
        self.save_table(values)
        return {"case": case, "row": rows[0], "column": column, "value": value}

    def append(self, row):
        values = self.table()
        require(len(row) == len(values[0]), "append requires a full values row")
        values.append(row)
        self.save_table(values)
        return {"path": SHEET, "row": len(values), "values": row}

    def workbook(self, name, rows, append=False):
        path = self.path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        book = load_workbook(path) if append and path.exists() else Workbook()
        sheet = book.active
        for row in rows:
            sheet.append(row)
        book.save(path)
        book.close()
        receiver = load_workbook(path, read_only=True)
        try:
            actual = list(receiver.active.values)
            expected = [tuple(None if cell == "" else cell for cell in row) for row in rows]
            require(actual[-len(rows):] == expected, f"workbook receiver mismatch: {name}")
        finally:
            receiver.close()

    def pending(self, case, assignee, verdict="", patient=None):
        path = self.path(PENDING)
        book = load_workbook(path)
        sheet = book.active
        values = [case, f"source/{case}.nii.gz", assignee, verdict, patient or case, "lytic"]
        for index, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), 2):
            if row[0] == case:
                values[4] = row[4]
                for column, value in enumerate(values, 1):
                    sheet.cell(index, column).value = value
                break
        else:
            sheet.append(values)
        book.save(path)
        book.close()
        receiver = load_workbook(path, read_only=True)
        try:
            actual = [row for row in receiver.active.values if row[0] == case]
            require(actual == [tuple(cell or None for cell in values)], f"pending sheet mismatch: {case}")
        finally:
            receiver.close()

    def put(self, name, fixture):
        path = self.path(name)
        if fixture == "folder":
            path.mkdir(parents=True, exist_ok=True)
            require(path.is_dir(), f"missing fixture folder: {name}")
            return {"path": name, "kind": "directory"}
        path.parent.mkdir(parents=True, exist_ok=True)
        evidence = {}
        if fixture in {"ct", "label"}:
            data = np.arange(512, dtype=np.int16).reshape(GRID) if fixture == "ct" else seg_data("v1")
            nib.save(nib.Nifti1Image(data, AFFINE), path)
            actual = nib.load(path)
            require(np.array_equal(actual.dataobj, data) and np.allclose(actual.affine, AFFINE),
                    f"CT fixture did not round-trip: {name}")
        elif fixture in {"v1", "v2", "v3", "empty", "corrupt", "shifted"}:
            evidence = segmentation(path, fixture)
        elif fixture == "identical":
            original = digest(path)
            path.write_bytes(path.read_bytes())
            require(digest(path) == original, f"unchanged return has different bytes: {name}")
            evidence = {"same_bytes": True}
        elif fixture == "preview":
            Image.new("L", (8, 8), 96).save(path)
            with Image.open(path) as image:
                require(image.size == (8, 8), f"preview fixture did not round-trip: {name}")
        else:
            payload = {"boxes": '{"markups":[{"type":"ROI","controlPoints":[{"position":[0,0,0]}]}]}',
                       "scene": "<MRML/>", "tutorial": "Synthetic annotation tutorial.",
                       "screenshot": "Synthetic operator correction evidence."}[fixture]
            path.write_text(payload)
            require(path.read_text() == payload, f"fixture did not round-trip: {name}")
        return {"path": name, "fixture": fixture, "sha256": digest(path), **evidence}

    def remove(self, name):
        path = self.path(name)
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
        require(not path.exists(), f"fixture was not removed: {name}")
        return {"removed": name}

    def share(self, case, batch, version, day):
        relative = ct_name(case)
        require(not self.path(f"{OF}/{relative}").exists(), f"already shared: {case}")
        manifest = self.path(f"{DS}/manifest.txt").read_text().splitlines()
        require("bonescv_" + case[3:] not in manifest, f"already filed: {case}")
        asset = self.put(f"{OF}/{relative}", "ct")
        owner = {"CS": "CS", "UB": "UB", "blank": "", "absent": ""}[version]
        if version != "absent":
            self.append([relative, owner, "", "", "lytic", "moderate", "Synthetic fixture",
                         day if day >= "2026-12-03" else ""])
        self.workbook(f"{DS}/spreadsheets/{batch}.xlsx", [[case, day, relative]], append=True)
        self.pending(case, "ub" if owner == "UB" else "capestart")
        return {**asset, "batch": batch, "date": day, "rows": self.rows(case)}

    def approve(self, case, version, name):
        path = self.path(name)
        data, _ = nrrd.read(str(path))
        require(np.array_equal(data, seg_data(version)), f"approved version mismatch: {case}")
        self.approvals[case] = (name, digest(path))
        return {"case": case, "approval_path": name, "sha256": self.approvals[case][1]}

    def file_case(self, case, batch, version):
        relative = ct_name(case)
        ct = self.path(f"{OF}/{relative}")
        map_name, approved_hash = self.approvals[case]
        approved = self.path(map_name)
        if digest(approved) != approved_hash:
            return {"case": case, "blocked": "approval hash changed", "approved_sha256": approved_hash,
                    "current_sha256": digest(approved), "shared_ct": ct.is_file()}
        data, header = nrrd.read(str(approved))
        image = nib.load(ct)
        require(data.shape == image.shape and np.any(data) and np.array_equal(data, seg_data(version))
                and np.allclose(header["space origin"], image.affine[:3, 3])
                and np.allclose(header["space directions"], image.affine[:3, :3].T),
                f"approved label does not match CT: {case}")
        ds_id = "bonescv_" + case[3:]
        dst = self.path(f"{DS}/images/{ds_id}.nii.gz")
        label = self.path(f"{DS}/lms/{ds_id}.nii.gz")
        manifest = self.path(f"{DS}/manifest.txt")
        ids = manifest.read_text().splitlines()
        require(ds_id not in ids and not dst.exists() and not label.exists(), f"already filed: {case}")
        folder = self.path(f"{OF}/segmentations/{case}")
        filed = self.path(f"{DS}/segmentations/{case}")
        if folder.is_dir():
            folder.rename(filed)
        else:
            filed.mkdir()
        seg = filed / f"{case}_accepted.seg.nrrd"
        source = filed / approved.name if approved.parent == folder else approved
        shutil.copyfile(source, seg)
        ct.rename(dst)
        nib.save(nib.Nifti1Image((data != 0).astype(np.uint8), image.affine), label)
        manifest.write_text("\n".join([*ids, ds_id]) + "\n")
        values = self.table()
        owner = values[self.rows(case)[0] - 1][values[0].index("annotated")]
        self.edit("UB", case, "ub_notes", "Accepted")
        self.pending(case, "ub" if owner == "UB" else "capestart", "Accepted")
        self.workbook(f"{DS}/spreadsheets/{batch}_review.xlsx", [[case, "Accept", approved_hash]], append=True)
        filed_ct, filed_label = nib.load(dst), nib.load(label)
        require(not ct.exists() and not folder.exists() and digest(seg) == approved_hash
                and manifest.read_text().splitlines().count(ds_id) == 1
                and np.allclose(filed_ct.affine, filed_label.affine)
                and np.array_equal(filed_label.dataobj, data), f"filed assets mismatch: {case}")
        return {"case": case, "manifest_id": ds_id, "shared_row": self.rows(case),
                "filed_ct": str(dst.relative_to(self.root)), "filed_label": str(label.relative_to(self.root)),
                "filed_segmentation": str(seg.relative_to(self.root)), "sha256": approved_hash}

    def seed(self, inventory):
        for entry in inventory:
            case = entry["case_id"]
            mode = entry["mode"]
            if mode == "candidate":
                self.pending(case, "", entry.get("verdict", ""), entry["patient"])
                continue
            if mode == "undated":
                relative = ct_name(case)
                self.put(f"{OF}/{relative}", "ct")
                self.append([relative, entry["owner"], "", "", "lytic", "moderate", "Synthetic fixture", ""])
            else:
                self.share(case, entry["batch"], entry["owner"], entry["date"])
            rows = self.rows(case)
            require(rows == entry["rows"], f"seed row mismatch: {case}: {rows}")
            if mode in {"map", "final"}:
                name = f"{OF}/{seg_name(case)}"
                self.put(name, "v1")
            if mode == "boxes":
                self.put(f"{OF}/segmentations/{case}/{case}_S1.mrk.json", "boxes")
            if mode == "final":
                self.approve(case, "v1", name)
                self.file_case(case, entry["batch"], "v1")

    def inventory(self):
        path = self.path(f"{DS}/spreadsheets/batch2-remaining.xlsx")
        if not path.exists():
            return {}
        workbook = load_workbook(path, read_only=True)
        try:
            november_remaining = sum(1 for _ in workbook.active.values)
        finally:
            workbook.close()
        headers, *rows = self.table()
        date_column = headers.index("date_added")
        return {
            "active_cts": len(list(self.path(f"{OF}/images").glob("*.nii.gz"))),
            "legacy_folders": sum(1 for path in self.path(f"{OF}/segmentations").glob("*/")
                                  if any(path.glob("*.mrk.json"))),
            "feedback_maps": len(list(self.path(f"{OF}/feedback_ub").glob("*.seg.nrrd"))),
            "private_maps": len(list(self.path("world/seg_batch2").glob("*.seg.nrrd"))),
            "filed_ids": self.path(f"{DS}/manifest.txt").read_text().splitlines(),
            "batch3_cts": sum(row[date_column] == "2026-12-03" for row in rows),
            "november_remaining": november_remaining,
        }
