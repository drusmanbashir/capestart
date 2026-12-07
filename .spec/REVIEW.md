# Reviewing and filing cases
Terms and folders (OF, DS, PROP, Best scans, Folder structure): `/home/ub/code/capestart/AGENTS.md`.

## 3. Reviewing cases
Capestart annotate the cases in `OF/images/` and update the sheet in OF. I review each case (load it as in `.spec/SLICER.md`). The outcome is *Accept* or *Correct*; it goes in the batch review sheet in `DS/spreadsheets/` (`<batch sheet>_review.xlsx`).

### Correct
- In the ub_notes column add 'Revise'
- I may add assets (screenshots, videos) in `OF/feedback_ub/`.
- Capestart revise the case, and it comes back for another review.
- Cycle may repeat until I accept.

### Accept
- In the ub_notes column add 'Accepted'
Acceptance applies to a segmentation map, never to bounding boxes alone: a case with only Capestart boxes is not accepted, however good the boxes. Go to step 4, but only after I have confirmed acceptance of its segmentation map.

## 4. Moving accepted cases out
- Move the case out of `OF/images/` into DS.
- In DS, file the image and a same-named label map as `DS/AGENTS.md` says (convert the segmentation if needed; check its geometry against the CT). Keep the filed segmentation in `DS/segmentations/` as well, and move the case's `OF/segmentations/{case_id}/` folder there beside it.
- Add the case_id to `DS/manifest.txt` (case IDs only).
- Spreadsheets: update both the Capestart sheet in OF and the source sheet in DS (bones: `annotated` = `capestart`, acceptance in `ub_notes`). I sometimes do this myself; check first and fill in only what I have not.
