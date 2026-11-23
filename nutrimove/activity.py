"""
Activity recognition: WISDM accelerometer windows -> Random Forest.

  python -m nutrimove.activity train     # download WISDM (first run), train, evaluate on held-out subjects
"""
import json
import sys

import joblib
import numpy as np

from .config import (ACTIVITY_MODEL_PATH, DATA_DIR, MODELS_DIR, RESULTS_DIR,
                     WHAR_DIR, WINDOW_OVERLAP, WINDOW_SECONDS)

FEATURE_NAMES = (
    [f"{stat}_{ax}" for ax in "xyz" for stat in ("mean", "std", "min", "max")]
    + ["mag_mean", "mag_std", "mag_absdiff"]
)


def window_features(w: np.ndarray) -> np.ndarray:
    """w: (T, 3) raw accelerometer window -> 15 simple features. Used in training AND live."""
    w = np.nan_to_num(np.asarray(w, dtype=float))
    feats = []
    for i in range(3):
        c = w[:, i]
        feats += [c.mean(), c.std(), c.min(), c.max()]
    mag = np.linalg.norm(w, axis=1)
    feats += [mag.mean(), mag.std(), np.abs(np.diff(mag)).mean()]
    return np.array(feats)


def load_wisdm_features():
    """Returns X (n,15), y (activity names), groups (subject ids)."""
    from whar_datasets import PreProcessingPipeline, WHARDatasetID, get_dataset_cfg
    from whar_datasets.utils.loading import open_window_store

    cfg = get_dataset_cfg(WHARDatasetID.WISDM, datasets_dir=str(WHAR_DIR) + "/")
    cfg.window_time = WINDOW_SECONDS
    cfg.window_overlap = WINDOW_OVERLAP
    pre = PreProcessingPipeline(cfg)
    activity_df, session_df, window_df = pre.run()
    store = open_window_store(pre.windows_dir)

    names = dict(zip(activity_df["activity_id"], activity_df["activity_name"]))
    sess = session_df.drop_duplicates("session_id").set_index("session_id")
    act_of = sess["activity_id"].to_dict()
    subj_of = sess["subject_id"].to_dict()

    X, y, g = [], [], []
    for wid, sid in zip(window_df["window_id"], window_df["session_id"]):
        X.append(window_features(store.get_array(str(wid))))
        y.append(str(names[act_of[sid]]))
        g.append(subj_of[sid])
    return np.array(X), np.array(y), np.array(g)


def fit_and_evaluate(X, y, groups, seed: int = 0):
    """Train on some subjects, test on subjects the model has NEVER seen (honest evaluation)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.metrics import (ConfusionMatrixDisplay, accuracy_score,
                                 classification_report, f1_score)
    from sklearn.model_selection import GroupShuffleSplit

    train_idx, test_idx = next(GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=seed).split(X, y, groups))
    clf = RandomForestClassifier(n_estimators=200, random_state=seed, n_jobs=-1)
    clf.fit(X[train_idx], y[train_idx])
    pred = clf.predict(X[test_idx])

    metrics = {
        "n_train_windows": int(len(train_idx)),
        "n_test_windows": int(len(test_idx)),
        "n_train_subjects": int(len(set(groups[train_idx]))),
        "n_test_subjects": int(len(set(groups[test_idx]))),
        "accuracy": float(accuracy_score(y[test_idx], pred)),
        "macro_f1": float(f1_score(y[test_idx], pred, average="macro")),
        "per_class": classification_report(y[test_idx], pred, output_dict=True, zero_division=0),
    }
    RESULTS_DIR.mkdir(exist_ok=True)
    (RESULTS_DIR / "activity_metrics.json").write_text(json.dumps(metrics, indent=2))
    fig, ax = plt.subplots(figsize=(7, 6))
    ConfusionMatrixDisplay.from_predictions(y[test_idx], pred, ax=ax, xticks_rotation=45, colorbar=False)
    fig.tight_layout()
    fig.savefig(RESULTS_DIR / "activity_confusion.png", dpi=150)
    return clf, metrics


def train():
    X, y, g = load_wisdm_features()
    print(f"{len(X)} windows, {len(set(g))} subjects, classes: {sorted(set(y))}")
    clf, m = fit_and_evaluate(X, y, g)
    MODELS_DIR.mkdir(exist_ok=True)
    joblib.dump({"model": clf, "features": FEATURE_NAMES}, ACTIVITY_MODEL_PATH)
    print(f"Held-out accuracy: {m['accuracy']:.3f}   macro-F1: {m['macro_f1']:.3f}")
    print("Saved model + results/activity_metrics.json + results/activity_confusion.png")


def predict_window(bundle: dict, window: np.ndarray) -> tuple[str, float]:
    """Live use: one raw (T,3) window -> (activity name, confidence)."""
    proba = bundle["model"].predict_proba(window_features(window).reshape(1, -1))[0]
    i = int(np.argmax(proba))
    return str(bundle["model"].classes_[i]), float(proba[i])


def load_model() -> dict:
    return joblib.load(ACTIVITY_MODEL_PATH)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "train":
        train()
    else:
        print(__doc__)
