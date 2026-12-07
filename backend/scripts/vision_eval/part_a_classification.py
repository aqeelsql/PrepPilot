"""Part A: classification accuracy for smile and eyes-closed, at the app's
real thresholds (SMILE_THRESHOLD, EYE_BLINK_THRESHOLD), computed by running
the real unmodified FaceLandmarker pipeline on each labelled image via the
browser harness. Images where no face was found are counted and excluded
from the metrics (a missing measurement, never a guessed 0/1 label)."""

import dataset_prep
from browser_client import VisionHarness


def _classify_subset(harness, meta, score_key, pred_key, log):
    rows = []
    no_face = 0
    for i, item in enumerate(meta):
        with open(item["path"], "rb") as f:
            image_bytes = f.read()
        result = harness.classify(image_bytes)
        if not result.get("faceFound"):
            no_face += 1
            rows.append({"path": item["path"], "label": item["label"], "face_found": False,
                         "score": None, "pred": None, "processing_ms": result.get("processingMs")})
            continue
        rows.append({
            "path": item["path"], "label": item["label"], "face_found": True,
            "score": result[score_key], "pred": int(result[pred_key]), "processing_ms": result["processingMs"],
        })
        if (i + 1) % 50 == 0:
            log(f"  ...{i + 1}/{len(meta)}")
    return rows, no_face


def run(n_per_class=100, log=print):
    log("[Part A] Fetching smile + eyes-closed subsets (cached after first run)...")
    smile_meta = dataset_prep.fetch_smile_subset(n_per_class)
    eyes_meta = dataset_prep.fetch_eyes_closed_subset(n_per_class)

    harness = VisionHarness(delegate="CPU")
    try:
        log(f"[Part A] Classifying {len(smile_meta)} images for SMILE (threshold = app's real SMILE_THRESHOLD)...")
        smile_rows, smile_no_face = _classify_subset(harness, smile_meta, "smileScore", "smiling", log)
        log(f"[Part A] Classifying {len(eyes_meta)} images for EYES CLOSED (threshold = app's real EYE_BLINK_THRESHOLD)...")
        eyes_rows, eyes_no_face = _classify_subset(harness, eyes_meta, "blinkScore", "eyesClosed", log)
    finally:
        harness.close()

    return {
        "smile_rows": smile_rows, "smile_no_face": smile_no_face,
        "eyes_rows": eyes_rows, "eyes_no_face": eyes_no_face,
    }
