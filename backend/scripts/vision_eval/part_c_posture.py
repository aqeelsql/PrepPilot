"""Part C: posture-drift known-input test. The real posture signal
(visionConstants.js's POSTURE_CENTER_DRIFT_RATIO/POSTURE_SIZE_DRIFT_RATIO)
is a face-bounding-box drift from a baseline — not true body posture (that
would need PoseLandmarker, out of scope, see visionConstants.js's own
comment). We can't get "true posture" ground truth, but we CAN apply a
*known* shift/scale to the same image and check that the real
faceBoundingBox() output moves by a correlated amount — a sanity check on
the geometry, not an accuracy claim.
"""

import numpy as np

import dataset_prep
from browser_client import VisionHarness
from metrics import spearman

SHIFT_FRACTIONS = [0.0, 0.10, 0.20]  # of frame width, applied as a horizontal translate
SCALE_FRACTIONS = [0.0, 0.10, 0.20]  # applied as a zoom-in (scale = 1 + fraction)


def run(n_images=20, log=print):
    meta = dataset_prep.fetch_smile_subset(n_images // 2)[:n_images]  # reuse Part A's cache; any labelled face works here
    harness = VisionHarness(delegate="CPU")
    rows = []
    try:
        log(f"[Part C] Known shift/scale test on {len(meta)} images...")
        for item in meta:
            with open(item["path"], "rb") as f:
                image_bytes = f.read()
            baseline = harness.classify(image_bytes)
            if not baseline.get("faceFound"):
                continue
            base_bbox = baseline["bbox"]

            for shift in SHIFT_FRACTIONS:
                result = harness.classify(image_bytes, offset_x_ratio=shift)
                if not result.get("faceFound"):
                    continue
                center_drift = float(np.hypot(result["bbox"]["centerX"] - base_bbox["centerX"], result["bbox"]["centerY"] - base_bbox["centerY"]))
                rows.append({"path": item["path"], "kind": "shift", "applied_fraction": shift, "measured_drift": center_drift})

            for scale_frac in SCALE_FRACTIONS:
                result = harness.classify(image_bytes, scale=1 + scale_frac)
                if not result.get("faceFound"):
                    continue
                size_drift = float(abs(result["bbox"]["width"] - base_bbox["width"]) / (base_bbox["width"] or 1e-6))
                rows.append({"path": item["path"], "kind": "scale", "applied_fraction": scale_frac, "measured_drift": size_drift})
    finally:
        harness.close()

    shift_rows = [r for r in rows if r["kind"] == "shift"]
    scale_rows = [r for r in rows if r["kind"] == "scale"]
    shift_corr = spearman([r["applied_fraction"] for r in shift_rows], [r["measured_drift"] for r in shift_rows]) if shift_rows else None
    scale_corr = spearman([r["applied_fraction"] for r in scale_rows], [r["measured_drift"] for r in scale_rows]) if scale_rows else None
    return {"rows": rows, "shift_correlation": shift_corr, "scale_correlation": scale_corr}
