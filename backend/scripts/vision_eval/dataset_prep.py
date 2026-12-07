"""Fetches small, balanced, labelled image subsets via Hugging Face
`datasets` streaming (same approach as the voice evaluation's LibriSpeech
fetch) and caches them locally under data/ (gitignored). Every subset here
was verified reachable without any login/registration/agreement.

Datasets used (see summary.md for licence links):
- Smile: huggan/CelebA-faces-with-attributes ("Smiling" attribute, -1/1)
- Eyes closed: MichalMlodawski/closed-open-eyes (label-sorted parquet
  shards — shards < 500 are "closed_eyes", shards >= 900 are "open_eyes";
  verified directly, not assumed)

Skipped (reported, not faked — see summary.md "Limits"):
- Head yaw/pitch (Part B): the only reachable mirror of a classic
  degree-labelled head-pose set (ETHZurich/biwi_kinect_head_pose) uses a
  legacy dataset *script*, which `datasets` refuses to run without
  trust_remote_code=True — declined, since that executes arbitrary code
  from a third party. No non-gated, directly degree-labelled alternative
  was found on Hugging Face (the only host this environment can reach;
  github.com/kaggle.com time out here). Deriving yaw/pitch from a
  landmark-only set (WFLW/300W) via solvePnP would be a second estimate on
  top of a pretrained model, not real ground truth — not done.
- Eye contact / gaze (Columbia Gaze): requires a registration request —
  skipped per the "never accept an agreement on the user's behalf" rule.
"""

import io
import json
from pathlib import Path

from datasets import load_dataset
from PIL import Image

import config

DATA_DIR = Path(__file__).resolve().parent / "data"


def _cache_dir(name):
    d = DATA_DIR / name
    d.mkdir(parents=True, exist_ok=True)
    return d


def _save(items, cache_dir):
    meta = []
    for i, (img, label) in enumerate(items):
        path = cache_dir / f"{i:04d}.png"
        img.convert("RGB").save(path, format="PNG")
        meta.append({"path": str(path), "label": label})
    (cache_dir / "meta.json").write_text(json.dumps(meta))
    return meta


def _load_cached(cache_dir):
    meta_path = cache_dir / "meta.json"
    if not meta_path.exists():
        return None
    meta = json.loads(meta_path.read_text())
    if not all(Path(m["path"]).exists() for m in meta):
        return None
    return meta


def fetch_smile_subset(n_per_class=100, seed=config.SEED):
    """Balanced subset from CelebA's real "Smiling" attribute. Scans a
    bounded prefix of the (non-grouped, naturally near-balanced) stream."""
    cache_dir = _cache_dir(f"smile_n{n_per_class}_seed{seed}")
    cached = _load_cached(cache_dir)
    if cached:
        return cached

    ds = load_dataset("huggan/CelebA-faces-with-attributes", split="train", streaming=True, trust_remote_code=False)
    smiling, not_smiling = [], []
    for item in ds:
        label = 1 if item["Smiling"] == 1 else 0
        bucket = smiling if label == 1 else not_smiling
        if len(bucket) < n_per_class:
            bucket.append((item["image"], label))
        if len(smiling) >= n_per_class and len(not_smiling) >= n_per_class:
            break
    items = smiling[:n_per_class] + not_smiling[:n_per_class]
    return _save(items, cache_dir)


def fetch_eyes_closed_subset(n_per_class=100, seed=config.SEED):
    """Balanced subset from a label-sorted parquet shard layout (verified
    directly: shards < 500 are "closed_eyes", shards >= 900 are
    "open_eyes") — reading one shard of each class rather than scanning
    the whole 126k-row stream."""
    cache_dir = _cache_dir(f"eyesclosed_n{n_per_class}_seed{seed}")
    cached = _load_cached(cache_dir)
    if cached:
        return cached

    def _take(shard_file, want_label, n):
        ds = load_dataset(
            "MichalMlodawski/closed-open-eyes", data_files=f"data/{shard_file}", split="train",
            streaming=True, trust_remote_code=False,
        )
        out = []
        for item in ds:
            if item["Label"] != want_label:
                continue
            raw = item["Image_data"]["file"]
            # Loading a single shard directly via data_files= doesn't
            # auto-decode the Image feature the way iterating the full
            # dataset does — it comes back as raw bytes here, not a
            # decoded PIL Image.
            img = Image.open(io.BytesIO(raw)) if isinstance(raw, (bytes, bytearray)) else raw
            img.load()
            out.append((img, 1 if want_label == "closed_eyes" else 0))
            if len(out) >= n:
                break
        return out

    closed = _take("dataset_001.parquet", "closed_eyes", n_per_class)
    open_ = _take("dataset_999.parquet", "open_eyes", n_per_class)
    return _save(closed + open_, cache_dir)


def load_image(path):
    return Image.open(path)
