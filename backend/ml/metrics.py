from typing import Any, Dict, List, Optional, Tuple, Union
import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    precision_score,
    recall_score,
    f1_score,
    balanced_accuracy_score,
    cohen_kappa_score,
    matthews_corrcoef,
    roc_auc_score,
    confusion_matrix
)
from backend.ml.config_loader import ConfigBundle


def compute_test_metrics(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    y_prob: Optional[np.ndarray],
    classes_present: List[int],
    config_bundle: ConfigBundle,
    train_acc: float = 0.0,
    val_acc: float = 0.0,
    history: Optional[Dict[str, List[float]]] = None,
    cv_results: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """Calculates all test evaluation metrics required by Section 6."""
    acc = float(accuracy_score(y_true, y_pred))
    macro_prec = float(precision_score(y_true, y_pred, average="macro", zero_division=0))
    weighted_prec = float(precision_score(y_true, y_pred, average="weighted", zero_division=0))
    macro_rec = float(recall_score(y_true, y_pred, average="macro", zero_division=0))
    weighted_rec = float(recall_score(y_true, y_pred, average="weighted", zero_division=0))
    macro_f1 = float(f1_score(y_true, y_pred, average="macro", zero_division=0))
    weighted_f1 = float(f1_score(y_true, y_pred, average="weighted", zero_division=0))
    balanced_acc = float(balanced_accuracy_score(y_true, y_pred))
    
    try:
        kappa = float(cohen_kappa_score(y_true, y_pred))
    except Exception:
        kappa = 0.0
        
    try:
        mcc = float(matthews_corrcoef(y_true, y_pred))
    except Exception:
        mcc = 0.0

    # ROC-AUC (one-vs-rest macro, only if multi-class and y_prob supplied)
    roc_auc = None
    if y_prob is not None and len(np.unique(y_true)) > 1:
        try:
            # Check if all classes present in y_true have corresponding columns in y_prob
            unique_classes = sorted(np.unique(y_true))
            if len(unique_classes) == y_prob.shape[1]:
                roc_auc = float(roc_auc_score(y_true, y_prob, multi_class="ovr", average="macro"))
        except Exception:
            roc_auc = None

    # Per-class metrics for all 7 profiles
    per_class = []
    cm_labels = [p["id"] for p in config_bundle.profiles]
    cm = confusion_matrix(y_true, y_pred, labels=cm_labels)

    for p in config_bundle.profiles:
        pid = p["id"]
        p_name = p["name"]
        support = int((y_true == pid).sum())
        
        if support > 0 or (y_pred == pid).sum() > 0:
            # Binary one-vs-rest per profile
            p_prec = float(precision_score(y_true == pid, y_pred == pid, zero_division=0))
            p_rec = float(recall_score(y_true == pid, y_pred == pid, zero_division=0))
            p_f1 = float(f1_score(y_true == pid, y_pred == pid, zero_division=0))
        else:
            p_prec = 0.0
            p_rec = 0.0
            p_f1 = 0.0

        per_class.append({
            "profile_id": pid,
            "name": p_name,
            "precision": round(p_prec, 4),
            "recall": round(p_rec, 4),
            "f1": round(p_f1, 4),
            "support": support
        })

    confusion_matrix_data = {
        "labels": [p["name"] for p in config_bundle.profiles],
        "profile_ids": cm_labels,
        "matrix": cm.tolist()
    }

    return {
        "accuracy": round(acc, 4),
        "macro_precision": round(macro_prec, 4),
        "weighted_precision": round(weighted_prec, 4),
        "macro_recall": round(macro_rec, 4),
        "weighted_recall": round(weighted_rec, 4),
        "macro_f1": round(macro_f1, 4),
        "weighted_f1": round(weighted_f1, 4),
        "balanced_accuracy": round(balanced_acc, 4),
        "cohen_kappa": round(kappa, 4),
        "mcc": round(mcc, 4),
        "roc_auc_macro_ovr": round(roc_auc, 4) if roc_auc is not None else None,
        "train_accuracy": round(train_acc, 4),
        "val_accuracy": round(val_acc, 4),
        "per_class": per_class,
        "confusion_matrix": confusion_matrix_data,
        "history": history or {"loss": [], "val_accuracy": []},
        "cross_validation": cv_results or {"performed": False, "reason": "Not run"}
    }


def compute_distributions(
    kept_df: pd.DataFrame,
    labels: List[int],
    quotient_df: pd.DataFrame,
    config_bundle: ConfigBundle,
    split_info: Dict[str, Any]
) -> Dict[str, Any]:
    """Generates distribution stats for all 7 profiles, quotient levels, histograms, demographics."""
    total_kept = len(labels)
    
    # 1. Profile counts and percentages (all 7 profiles)
    profile_counts = {p["id"]: 0 for p in config_bundle.profiles}
    for lbl in labels:
        if lbl in profile_counts:
            profile_counts[lbl] += 1
            
    profile_dist = []
    for p in config_bundle.profiles:
        pid = p["id"]
        c = profile_counts[pid]
        pct = round((c / total_kept * 100.0) if total_kept > 0 else 0.0, 2)
        profile_dist.append({
            "profile_id": pid,
            "name": p["name"],
            "color": p["color"],
            "count": c,
            "percentage": pct
        })

    # 2. Level counts (H/Avg/L) per quotient
    # Compute z-scores for level calculation
    level_counts: Dict[str, Dict[str, int]] = {
        q: {"H": 0, "Avg": 0, "L": 0} for q in ("IQ", "EQ", "SQ", "AQ")
    }
    for q in ("IQ", "EQ", "SQ", "AQ"):
        series = quotient_df[q]
        mean_val = series.mean()
        sd_val = series.std(ddof=0)
        z_scores = (series - mean_val) / sd_val if sd_val > 0 else np.zeros_like(series)
        for z in z_scores:
            if z <= config_bundle.z_low:
                level_counts[q]["L"] += 1
            elif z >= config_bundle.z_high:
                level_counts[q]["H"] += 1
            else:
                level_counts[q]["Avg"] += 1

    quotient_levels = []
    for q in ("IQ", "EQ", "SQ", "AQ"):
        quotient_levels.append({
            "quotient": q,
            "H": level_counts[q]["H"],
            "Avg": level_counts[q]["Avg"],
            "L": level_counts[q]["L"]
        })

    # 3. Quotient score histograms (10 equal-width bins from 0 to 100)
    # [0-10), [10-20), ... [90-100]
    hist_bins = [0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100]
    histograms = {}
    for q in ("IQ", "EQ", "SQ", "AQ"):
        counts, _ = np.histogram(quotient_df[q], bins=hist_bins)
        histograms[q] = {
            "bins": [f"{hist_bins[i]}-{hist_bins[i+1]}" for i in range(10)],
            "counts": [int(x) for x in counts]
        }

    # 4. Demographic counts (aggregate only)
    demographics = {}
    for demo_id, name in [("Q1", "age_group"), ("Q2", "gender"), ("Q3", "grade")]:
        if demo_id in kept_df.columns:
            counts = kept_df[demo_id].dropna().value_counts().to_dict()
            demographics[name] = [{"label": str(k), "count": int(v)} for k, v in counts.items()]
        else:
            demographics[name] = []

    return {
        "profiles": profile_dist,
        "quotient_levels": quotient_levels,
        "histograms": histograms,
        "demographics": demographics,
        "split": split_info
    }

