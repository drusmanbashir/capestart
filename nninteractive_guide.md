# nnInteractive: how to prompt bone lesions

- Positives: scribbles or points inside the lesion. The more of the lesion they cover, the more of it is segmented. The lesion centre is the likeliest lesion.
- Negatives: just outside the lesion, close to it but in normal marrow.
- Also put negatives on other non-diseased parts of the same bone (marrow and cortex). This stops the mask leaking along the cortex into the rest of the bone.
- Sclerotic lesions: high density is disease, low density is normal marrow. Compare with the opposite side.
- Never put positives along a box border: on loose boxes the mask fills the box.
- Tool (`annotation_tools/prompts/segment.py`): scribbles outside the ROI box are cropped away, so the box must enclose every negative.
