"""Classification metrics at the app's real thresholds, plus ROC-AUC on
the underlying continuous score and a 95% bootstrap CI (500 resamples,
resampling whole images with replacement — the standard way to get a CI
for a classification metric from a small held-out set)."""

import numpy as np
from sklearn.metrics import confusion_matrix, precision_recall_fscore_support, roc_auc_score, roc_curve


def classification_report(y_true, y_pred, y_score, seed, n_resamples=500):
    """y_true/y_pred: 0/1 arrays (pred at the app's real threshold).
    y_score: the continuous score the threshold was applied to (for
    ROC-AUC). Returns None if there are fewer than 2 classes present."""
    y_true = np.asarray(y_true)
    y_pred = np.asarray(y_pred)
    y_score = np.asarray(y_score)
    if len(set(y_true.tolist())) < 2:
        return None

    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    precision, recall, f1, _ = precision_recall_fscore_support(y_true, y_pred, labels=[1], zero_division=0)
    accuracy = (tp + tn) / len(y_true)
    auc = roc_auc_score(y_true, y_score) if len(set(y_true.tolist())) == 2 else None
    fpr, tpr, _ = roc_curve(y_true, y_score) if auc is not None else (None, None, None)

    rng = np.random.default_rng(seed)
    n = len(y_true)
    accs = []
    for _ in range(n_resamples):
        idx = rng.integers(0, n, size=n)
        if len(set(y_true[idx].tolist())) < 2:
            continue
        accs.append((y_true[idx] == y_pred[idx]).mean())
    ci = None
    if accs:
        accs = np.sort(np.array(accs))
        ci = {"low": float(np.quantile(accs, 0.025)), "high": float(np.quantile(accs, 0.975)), "n_resamples": len(accs)}

    return {
        "n": n, "accuracy": float(accuracy), "precision": float(precision[0]), "recall": float(recall[0]),
        "f1": float(f1[0]), "auc": float(auc) if auc is not None else None,
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
        "ci": ci, "roc_curve": {"fpr": fpr.tolist(), "tpr": tpr.tolist()} if fpr is not None else None,
    }


def spearman(x, y):
    from scipy.stats import spearmanr

    rho, p = spearmanr(x, y)
    return {"rho": float(rho), "p_value": float(p)}
