"""File accepted CapeStart bone cases into the dataset. Preview by default."""
import argparse
from contextlib import ExitStack
import fcntl
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory

import numpy as np
import SimpleITK as sitk
import yaml


def lesion_map(ct_path, seg_path):
    """Reorder voxel axes if needed, then require the segmentation to match the CT grid."""
    ct = sitk.ReadImage(str(ct_path))
    seg = sitk.ReadImage(str(seg_path))
    if seg.GetDimension() == 3 and not seg.IsSameImageGeometryAs(ct):
        orientation = sitk.DICOMOrientImageFilter_GetOrientationFromDirectionCosines(ct.GetDirection())
        seg = sitk.DICOMOrient(seg, orientation)
    if not seg.IsSameImageGeometryAs(ct):
        raise ValueError(f"Geometry mismatch between {seg_path} and {ct_path} (size, spacing, origin or direction)")

    voxels = sitk.GetArrayViewFromImage(seg)
    foreground = voxels != 0
    if seg.GetNumberOfComponentsPerPixel() > 1:
        foreground = np.any(foreground, axis=-1)
    label = sitk.GetImageFromArray(foreground.astype(np.uint8))
    label.CopyInformation(ct)
    return label


def file_case(case_id, ds_id, of, ds, seg_override, manifest, apply):
    ct = of / "images" / f"{case_id}.nii.gz"
    folder = of / "segmentations" / case_id
    seg = seg_override if seg_override else folder / f"{case_id}.seg.nrrd"
    ct_out = ds / "images" / f"{ds_id}.nii.gz"
    lm_out = ds / "lms" / ct_out.name
    folder_out = ds / "segmentations" / case_id
    seg_out = folder_out / f"{case_id}_accepted.seg.nrrd"
    copy_seg = not seg.is_relative_to(folder.resolve())

    if not folder.is_dir():
        raise FileNotFoundError(f"Missing case folder {folder}")
    for target in (ct_out, lm_out, folder_out):
        if not target.parent.is_dir():
            raise FileNotFoundError(f"Missing dataset folder {target.parent}")
        if target.exists() or target.is_symlink():
            raise FileExistsError(f"Already exists: {target}")
    if copy_seg and (folder / seg_out.name).exists():
        raise FileExistsError(f"Accepted segmentation already exists: {folder / seg_out.name}")

    label = lesion_map(ct, seg)
    manifest.seek(0)
    entries = manifest.read()
    append = ds_id not in entries.splitlines()

    print(f"Copy CT {ct} -> {ct_out}")
    print(f"Write label map from {seg} -> {lm_out}")
    print(f"Move {folder} -> {folder_out}")
    if copy_seg:
        print(f"Copy accepted segmentation {seg} -> {seg_out}")
    if append:
        print(f"Append {ds_id} to {manifest.name}")
    else:
        print(f"{ds_id} already listed in {manifest.name}")
    print(f"Trash {ct} with gio", flush=True)

    if apply:
        with TemporaryDirectory(dir=ds, prefix=".file-case-") as staging, ExitStack() as rollback:
            staging = Path(staging)
            staged_ct = staging / "ct.nii.gz"
            staged_lm = staging / "label.nii.gz"
            shutil.copyfile(ct, staged_ct)
            sitk.WriteImage(label, str(staged_lm))
            if copy_seg:
                shutil.copyfile(seg, staging / seg_out.name)

            shutil.move(folder, folder_out)
            rollback.callback(shutil.move, folder_out, folder)
            for source, target in ((staged_ct, ct_out), (staged_lm, lm_out)):
                source.rename(target)
                rollback.callback(target.unlink)
            if copy_seg:
                (staging / seg_out.name).rename(seg_out)
                rollback.callback(seg_out.unlink)
            if append:
                rollback.callback(manifest.truncate, manifest.tell())
                separator = "\n" if entries and not entries.endswith("\n") else ""
                manifest.write(f"{separator}{ds_id}\n")
                manifest.flush()
            subprocess.run(["gio", "trash", str(ct)], check=True)
            rollback.pop_all()

    print(f"Sheet updates for {case_id} in both {of} and {ds}: "
          "ub_notes=Accepted, annotated=capestart")


def main(args):
    project_path = Path(__file__).resolve().parents[1] / "CURRENTPROJECT.yaml"
    project = yaml.safe_load(project_path.read_text())
    of = (args.of or Path(project["capestart_folder"])).expanduser().resolve()
    ds = (args.ds or Path(project["dest_folder"])).expanduser().resolve()
    seg_override = args.seg.expanduser().resolve() if args.seg else None

    cases = {}
    for case_id in args.case_ids:
        match = re.fullmatch(r"CV_([0-9]{8})", case_id)
        if match is None:
            raise ValueError(f"Expected a CancerVerse case ID such as CV_00002310, got {case_id!r}")
        if case_id in cases:
            raise ValueError(f"Case ID supplied twice: {case_id}")
        cases[case_id] = f"{project['Name']}_{match[1]}"

    print("Apply" if args.apply else "Dry run")
    mode = "r+" if args.apply else "r"
    with (ds / "manifest.txt").open(mode, encoding="utf-8") as manifest:
        if args.apply:
            fcntl.flock(manifest, fcntl.LOCK_EX)
        for case_id, ds_id in cases.items():
            file_case(case_id, ds_id, of, ds, seg_override, manifest, args.apply)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("case_ids", nargs="+", help="Accepted CancerVerse case IDs")
    parser.add_argument("--seg", type=Path, help="Accepted .seg.nrrd to use for a single case")
    parser.add_argument("--of", type=Path, help="CapeStart organ folder override")
    parser.add_argument("--ds", type=Path, help="Dataset folder override")
    parser.add_argument("--apply", action="store_true", help="Perform the displayed filing actions")
    args, unknown = parser.parse_known_args()
    if unknown:
        parser.error(f"unrecognized arguments: {' '.join(unknown)}")
    if args.seg is not None:
        if len(args.case_ids) != 1:
            parser.error("--seg requires exactly one case ID")
        if not args.seg.name.endswith(".seg.nrrd"):
            parser.error("--seg must point to a .seg.nrrd file")
    main(args)
