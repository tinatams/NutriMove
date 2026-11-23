"""
Food recognition: pretrained Food-101 image classifier (no training needed).

  python -m nutrimove.food prepare          # save ~10 held-out test images for each of the 20 demo foods
  python -m nutrimove.food eval             # measure accuracy on those held-out images
  python -m nutrimove.food classify IMG     # classify one image
"""
import json
import sys
from collections import defaultdict
from pathlib import Path

from .config import (DEMO_FOODS, FOOD_DEMO_DIR, FOOD_IMAGES_PER_CLASS,
                     FOOD_MODEL_ID, RESULTS_DIR)

_pipe = None


def _get_pipe():
    global _pipe
    if _pipe is None:
        from transformers import pipeline
        _pipe = pipeline("image-classification", model=FOOD_MODEL_ID)
    return _pipe


def classify(image, top_k: int = 3) -> list[dict]:
    """image: path or PIL image -> [{'label': 'pizza', 'score': 0.97}, ...] best first."""
    if isinstance(image, (str, Path)):
        from PIL import Image
        image = Image.open(image).convert("RGB")
    return [{"label": r["label"], "score": float(r["score"])} for r in _get_pipe()(image, top_k=top_k)]


def prepare_demo_images() -> None:
    """Streams the Food-101 TEST split and saves a few images per demo food (the model never trained on these)."""
    from datasets import load_dataset
    ds = load_dataset("ethz/food101", split="validation", streaming=True)  # HF's 'validation' = official test split
    names = ds.features["label"].names
    missing = [f for f in DEMO_FOODS if f not in names]
    assert not missing, f"Not Food-101 class names: {missing}"

    counts = defaultdict(int)
    for ex in ds:
        name = names[ex["label"]]
        if name in DEMO_FOODS and counts[name] < FOOD_IMAGES_PER_CLASS:
            out = FOOD_DEMO_DIR / name
            out.mkdir(parents=True, exist_ok=True)
            ex["image"].convert("RGB").save(out / f"{counts[name]:02d}.jpg")
            counts[name] += 1
            if sum(counts.values()) % 20 == 0:
                print(f"saved {sum(counts.values())} images...")
        if all(counts[f] >= FOOD_IMAGES_PER_CLASS for f in DEMO_FOODS):
            break
    print(f"Done: {sum(counts.values())} images in {FOOD_DEMO_DIR}")


def evaluate() -> None:
    rows = []  # (true, pred, conf, top3_hit)
    for folder in sorted(FOOD_DEMO_DIR.iterdir()):
        for img in sorted(folder.glob("*.jpg")):
            top = classify(img, top_k=3)
            rows.append((folder.name, top[0]["label"], top[0]["score"], folder.name in [t["label"] for t in top]))
    n = len(rows)
    top1 = sum(r[0] == r[1] for r in rows) / n
    top3 = sum(r[3] for r in rows) / n

    per_class = defaultdict(list)
    for t, p, _, _ in rows:
        per_class[t].append(t == p)

    # How trustworthy is a confident prediction? Used to decide when the dashboard must ask the user to verify.
    thresholds = {}
    for th in (0.5, 0.6, 0.7, 0.8, 0.9):
        kept = [r for r in rows if r[2] >= th]
        thresholds[str(th)] = {
            "share_auto_accepted": len(kept) / n,
            "accuracy_when_accepted": (sum(r[0] == r[1] for r in kept) / len(kept)) if kept else None,
        }

    metrics = {
        "n_images": n, "model": FOOD_MODEL_ID, "top1_accuracy": top1, "top3_accuracy": top3,
        "per_class_accuracy": {k: sum(v) / len(v) for k, v in per_class.items()},
        "confidence_thresholds": thresholds,
        "wrong_predictions": [{"true": t, "pred": p, "conf": round(c, 3)} for t, p, c, _ in rows if t != p],
    }
    RESULTS_DIR.mkdir(exist_ok=True)
    (RESULTS_DIR / "food_metrics.json").write_text(json.dumps(metrics, indent=2))
    print(f"{n} held-out images | top-1 {top1:.3f} | top-3 {top3:.3f}")
    print("Saved results/food_metrics.json")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "prepare":
        prepare_demo_images()
    elif cmd == "eval":
        evaluate()
    elif cmd == "classify" and len(sys.argv) > 2:
        for r in classify(sys.argv[2]):
            print(f"{r['label']:25s} {r['score']:.3f}")
    else:
        print(__doc__)
