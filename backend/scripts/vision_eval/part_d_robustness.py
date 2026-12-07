"""Part D: one small robustness curve. Re-runs the smile classification
(reusing Part A's cached images) under 3 darkness levels x 3 occlusion
sizes, reporting accuracy and the face-detection rate at each cell —
both matter: a frame with no face found is a missing measurement, not
automatically a wrong classification, so the detection rate is reported
alongside accuracy rather than folded into it."""

import dataset_prep
from browser_client import VisionHarness
from metrics import classification_report

DARKNESS_LEVELS = [0.3, 0.6, 1.0]  # 1.0 = no darkening applied
OCCLUSION_RATIOS = [0.0, 0.15, 0.30]  # fraction of the frame covered by a centered patch


def run(n_images=100, seed=42, log=print):
    meta = dataset_prep.fetch_smile_subset(n_images // 2)
    harness = VisionHarness(delegate="CPU")
    cells = {}
    try:
        for darkness in DARKNESS_LEVELS:
            for occlusion in OCCLUSION_RATIOS:
                log(f"[Part D] darkness={darkness}, occlusion={occlusion} on {len(meta)} images...")
                y_true, y_pred, y_score, detected = [], [], [], 0
                for item in meta:
                    with open(item["path"], "rb") as f:
                        image_bytes = f.read()
                    kwargs = {}
                    if darkness < 1.0:
                        kwargs["darkness"] = darkness
                    if occlusion > 0:
                        kwargs["occlusion_ratio"] = occlusion
                    result = harness.classify(image_bytes, **kwargs)
                    if not result.get("faceFound"):
                        continue
                    detected += 1
                    y_true.append(item["label"])
                    y_pred.append(int(result["smiling"]))
                    y_score.append(result["smileScore"])
                report = classification_report(y_true, y_pred, y_score, seed=seed)
                cells[(darkness, occlusion)] = {
                    "detection_rate": detected / len(meta), "n_detected": detected, "n_total": len(meta),
                    "accuracy": report["accuracy"] if report else None,
                }
    finally:
        harness.close()
    return {"cells": cells}
