from typing import Any, Dict, List, Tuple
import numpy as np
import pandas as pd

from backend.ml.config_loader import ConfigBundle, EXPECTED_QUOTIENT_ITEMS, FEATURE_ORDER


def normalize_item_score(raw_val: float, score_min: float, score_max: float) -> float:
    """Computes item_norm = (raw_val - score_min) / (score_max - score_min) clamped to [0, 1]."""
    if score_max == score_min:
        return 0.0
    norm_val = (raw_val - score_min) / (score_max - score_min)
    return float(max(0.0, min(1.0, norm_val)))


def compute_quotient_scores(
    item_norms: Dict[str, float]
) -> Dict[str, Dict[str, Any]]:
    """Given normalized item scores {qid: item_norm}, computes:
    quotient score (0 to 100) = mean(item_norm) * 100.
    Returns:
      {
        "IQ": {"score": float, "items_used": int, "item_scores": {qid: norm_val}},
        ...
      }
    """
    results: Dict[str, Dict[str, Any]] = {}
    for quot, qids in EXPECTED_QUOTIENT_ITEMS.items():
        vals = [item_norms[qid] for qid in qids if qid in item_norms]
        if not vals:
            score = 0.0
            items_used = 0
        else:
            score = float(np.mean(vals) * 100.0)
            items_used = len(vals)
            
        results[quot] = {
            "score": round(score, 4),
            "items_used": items_used,
            "item_scores": {qid: item_norms[qid] for qid in qids if qid in item_norms}
        }
    return results


def compute_dataset_norms(
    df_item_norms: pd.DataFrame
) -> Tuple[Dict[str, Dict[str, float]], pd.DataFrame]:
    """Computes quotient scores and population norms (mean, sd with ddof=0)
    for all kept rows in the dataset.
    df_item_norms has columns for FEATURE_ORDER with normalized (0-1) scores.
    Returns:
      (norms_dict, quotient_scores_df)
    """
    quotient_scores_dict: Dict[str, List[float]] = {"IQ": [], "EQ": [], "SQ": [], "AQ": []}
    
    for _, row in df_item_norms.iterrows():
        item_norms = {qid: float(row[qid]) for qid in FEATURE_ORDER}
        q_scores = compute_quotient_scores(item_norms)
        for q_key in ("IQ", "EQ", "SQ", "AQ"):
            quotient_scores_dict[q_key].append(q_scores[q_key]["score"])

    q_df = pd.DataFrame(quotient_scores_dict)

    norms: Dict[str, Dict[str, float]] = {}
    for q_key in ("IQ", "EQ", "SQ", "AQ"):
        series = q_df[q_key]
        mean_val = float(series.mean())
        sd_val = float(series.std(ddof=0))
        if sd_val == 0.0:
            raise ValueError(f"Standard deviation for quotient {q_key} is 0. Reference sample lacks variance.")
        norms[q_key] = {
            "mean": round(mean_val, 4),
            "sd": round(sd_val, 4)
        }

    return norms, q_df


def compute_z_and_levels(
    quotient_scores: Dict[str, float],
    norms: Dict[str, Dict[str, float]],
    z_low: float = -0.5,
    z_high: float = 0.5
) -> Dict[str, Dict[str, Any]]:
    """Calculates z-score and category level (H, Avg, L) for each quotient:
    z = (score - mean) / sd
    L if z <= z_low (-0.5), H if z >= z_high (+0.5), else Avg.
    """
    res: Dict[str, Dict[str, Any]] = {}
    for q_key in ("IQ", "EQ", "SQ", "AQ"):
        score = float(quotient_scores[q_key])
        mean_val = float(norms[q_key]["mean"])
        sd_val = float(norms[q_key]["sd"])
        z = (score - mean_val) / sd_val
        
        if z <= z_low:
            level = "L"
        elif z >= z_high:
            level = "H"
        else:
            level = "Avg"
            
        res[q_key] = {
            "score": round(score, 2),
            "z": round(z, 4),
            "level": level,
            "norm_mean": mean_val,
            "norm_sd": sd_val
        }
    return res

