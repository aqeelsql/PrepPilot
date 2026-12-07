"""One setting: where the main PrepPilot repo lives. Every read of its files
goes through this — never a hardcoded path elsewhere, so the whole harness
stays portable and the "read-only reference" boundary is in one place.

This copy lives inside the main repo itself
(backend/scripts/vision_eval/config.py), unlike the standalone sibling
repo at D:\\FYP\\preppilot-vision-eval this was copied from — so the
default here resolves to the repo it's already sitting inside, 3
directories up (vision_eval -> scripts -> backend -> repo root), rather
than a sibling path. PREPPILOT_MAIN_REPO still overrides it either way."""

import os
from pathlib import Path

MAIN_REPO = Path(os.environ.get("PREPPILOT_MAIN_REPO", Path(__file__).resolve().parents[3])).resolve()

VISION_LIB_DIR = MAIN_REPO / "frontend" / "pages-src" / "lib" / "vision"
MODELS_DIR = MAIN_REPO / "frontend" / "public" / "models"
BACKEND_DIR = MAIN_REPO / "backend"
FRONTEND_DIR = MAIN_REPO / "frontend"

BACKEND_URL = "http://127.0.0.1:5001"
FRONTEND_URL = "http://localhost:3000"
MONGO_URI = "mongodb://localhost:27017/prepPilot"  # local dev default, see backend/.env.example

SEED = 42


def require_main_repo():
    if not MAIN_REPO.exists():
        raise FileNotFoundError(
            f"MAIN_REPO not found at {MAIN_REPO}. Set PREPPILOT_MAIN_REPO to the main PrepPilot checkout."
        )
    for path in (VISION_LIB_DIR / "visionConstants.js", VISION_LIB_DIR / "landmarkGeometry.js", MODELS_DIR / "face_landmarker.task"):
        if not path.exists():
            raise FileNotFoundError(f"Expected main-repo file not found: {path}")
