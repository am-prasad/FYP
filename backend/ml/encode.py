import re
import difflib
from typing import Any, Dict, List, Optional, Tuple, Set
import numpy as np
import pandas as pd

from backend.ml.config_loader import ConfigBundle, FEATURE_ORDER


def norm(s: Any) -> str:
    """Normalises text according to Section 4:
    convert to string, lowercase, replace curly quotes with straight quotes,
    replace en/em dashes with '-', collapse repeated whitespace, strip,
    then strip trailing '*', ':', and '.' characters and spaces.
    """
    if s is None or (isinstance(s, float) and np.isnan(s)):
        return ""
    text = str(s).lower()
    
    # Replace curly quotes
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    # Replace en/em dashes
    text = text.replace("–", "-").replace("—", "-")
    # Collapse whitespace
    text = re.sub(r"\s+", " ", text).strip()
    # Strip trailing '*', ':', '.' and whitespace
    text = re.sub(r"[\*:\.\s]+$", "", text)
    return text


def match_headers(
    columns: List[str],
    config_bundle: ConfigBundle
) -> Tuple[Dict[str, str], Dict[str, Any]]:
    """Matches dataframe columns to question IDs using norm() exact match then difflib ratio >= 0.92.
    Returns (qid_to_col, report_dict).
    Raises ValueError if any scored question is not matched.
    """
    norm_cols = {norm(col): col for col in columns}
    qid_to_col: Dict[str, str] = {}
    report_matches: List[Dict[str, Any]] = []
    missing_scored: List[Dict[str, Any]] = []

    for q in config_bundle.questions:
        qid = q["id"]
        q_header = q.get("header", "")
        norm_q_header = norm(q_header)
        is_scored = q.get("scored", False)
        
        matched_col = None
        match_type = None
        score_ratio = 0.0

        # Exact match
        if norm_q_header in norm_cols:
            matched_col = norm_cols[norm_q_header]
            match_type = "exact"
            score_ratio = 1.0
        else:
            # Fuzzy match with ratio >= 0.92
            best_col = None
            best_ratio = 0.0
            for n_c, original_col in norm_cols.items():
                ratio = difflib.SequenceMatcher(None, norm_q_header, n_c).ratio()
                if ratio > best_ratio:
                    best_ratio = ratio
                    best_col = original_col
            if best_ratio >= 0.92:
                matched_col = best_col
                match_type = "fuzzy"
                score_ratio = round(best_ratio, 4)
            else:
                score_ratio = round(best_ratio, 4)
                closest_col = best_col

        if matched_col:
            qid_to_col[qid] = matched_col
            report_matches.append({
                "question_id": qid,
                "header": q_header,
                "matched_column": matched_col,
                "match_type": match_type,
                "ratio": score_ratio,
                "scored": is_scored
            })
        else:
            if is_scored:
                missing_scored.append({
                    "question_id": qid,
                    "header": q_header,
                    "closest_column": closest_col if 'closest_col' in locals() else None,
                    "closest_ratio": score_ratio
                })

    if missing_scored:
        err_msg = "Failed to match required scored question headers in Excel file:\n"
        for m in missing_scored:
            err_msg += f"  - [{m['question_id']}] '{m['header']}' (closest column: '{m['closest_column']}', ratio: {m['closest_ratio']})\n"
        raise ValueError(err_msg)

    return qid_to_col, {"matched": report_matches, "missing_scored": missing_scored}


def encode_single_answer(
    q_def: Dict[str, Any],
    raw_val: Any
) -> Tuple[Optional[float], Optional[str], bool]:
    """Encodes a single raw answer for question q_def.
    Returns (score_val, matched_label, is_unmatched).
    """
    if raw_val is None or (isinstance(raw_val, float) and np.isnan(raw_val)):
        return None, None, False
        
    t = norm(raw_val)
    if not t:
        return None, None, False

    q_type = q_def.get("type", "single")
    qid = q_def.get("id")

    if q_type == "single":
        options = q_def.get("options", [])
        
        # 1. Exact match on norm(option.label)
        for opt in options:
            if norm(opt["label"]) == t:
                return float(opt["score"]), opt["label"], False
                
        # 2. Longest option label contained in t
        matching_opts = []
        for opt in options:
            opt_norm = norm(opt["label"])
            if opt_norm and opt_norm in t:
                matching_opts.append(opt)
                
        if matching_opts:
            # Sort by length of option label descending
            matching_opts.sort(key=lambda o: len(o["label"]), reverse=True)
            chosen = matching_opts[0]
            return float(chosen["score"]), chosen["label"], False

        # Special case: Q8 non-empty cell that matches nothing counts as option "Other" (score 2)
        if qid == "Q8":
            return 2.0, "Other", False

        return None, None, True

    elif q_type == "multi":
        rule = q_def.get("rule", {})
        rule_type = rule.get("type")
        options = q_def.get("options", [])

        # If raw_val is a list, normalize each element or join;
        # if string, check containment without splitting on commas.
        if isinstance(raw_val, (list, set, tuple)):
            selected_opts = []
            for opt in options:
                opt_norm = norm(opt["label"])
                for item in raw_val:
                    if opt_norm == norm(item) or opt_norm in norm(item):
                        if opt not in selected_opts:
                            selected_opts.append(opt)
        else:
            selected_opts = []
            for opt in options:
                opt_norm = norm(opt["label"])
                if opt_norm and opt_norm in t:
                    selected_opts.append(opt)

        if not selected_opts:
            # Non-empty cell matched nothing
            return None, None, True

        selected_labels = [o["label"] for o in selected_opts]
        selected_labels_norm = [norm(lbl) for lbl in selected_labels]

        if rule_type == "count_selected":
            target_opts = [norm(x) for x in rule.get("count_options", [])]
            count = sum(1 for o_n in selected_labels_norm if o_n in target_opts)
            score_val = float(min(rule.get("max", 2), max(rule.get("min", 0), count)))
            return score_val, ", ".join(selected_labels), False

        elif rule_type == "adaptive_minus_avoidance":
            adaptive_opts = [norm(x) for x in rule.get("adaptive_options", [])]
            avoid_opts = [norm(x) for x in rule.get("avoid_options", [])]

            adaptive_count = sum(1 for o_n in selected_labels_norm if o_n in adaptive_opts)
            has_avoid = any(o_n in avoid_opts for o_n in selected_labels_norm)

            score_val = adaptive_count - (1 if has_avoid else 0)
            score_val = float(min(3, max(0, score_val)))
            return score_val, ", ".join(selected_labels), False

        else:
            return None, None, True

    return None, None, False


def encode_dataset(
    df: pd.DataFrame,
    config_bundle: ConfigBundle,
    is_demo: bool = False
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """Encodes an Excel dataframe according to Section 4.
    Returns:
      (encoded_df, data_report)
      where encoded_df has columns for FEATURE_ORDER with raw encoded numeric scores (imputed).
    """
    total_rows = len(df)
    qid_to_col, header_report = match_headers(df.columns.tolist(), config_bundle)

    scored_questions = {q["id"]: q for q in config_bundle.scored_questions}
    raw_scores: Dict[str, List[Optional[float]]] = {qid: [] for qid in FEATURE_ORDER}
    unmatched_counts: Dict[str, Dict[str, int]] = {qid: {} for qid in FEATURE_ORDER}
    unmatched_row_count: Dict[str, int] = {qid: 0 for qid in FEATURE_ORDER}

    for idx, row in df.iterrows():
        for qid in FEATURE_ORDER:
            q_def = scored_questions[qid]
            col_name = qid_to_col[qid]
            raw_cell = row[col_name]
            
            score, label, is_unmatched = encode_single_answer(q_def, raw_cell)
            raw_scores[qid].append(score)
            
            if is_unmatched:
                unmatched_row_count[qid] += 1
                cell_str = str(raw_cell).strip()
                unmatched_counts[qid][cell_str] = unmatched_counts[qid].get(cell_str, 0) + 1

    # Check unmatched threshold (> 10% of rows for any scored question)
    for qid, u_count in unmatched_row_count.items():
        if total_rows > 0 and (u_count / total_rows) > 0.10:
            distinct_unmatched = unmatched_counts[qid]
            raise ValueError(
                f"Data quality error: More than 10% of rows ({u_count}/{total_rows}) "
                f"for scored question {qid} matched no options. Distinct unmatched values: {distinct_unmatched}"
            )

    encoded_df = pd.DataFrame(raw_scores)

    # Demographic columns for aggregate distributions
    demo_cols = {}
    for demo_qid in ["Q1", "Q2", "Q3"]:
        if demo_qid in qid_to_col:
            demo_cols[demo_qid] = df[qid_to_col[demo_qid]].tolist()
        else:
            demo_cols[demo_qid] = [None] * total_rows

    for demo_qid, vals in demo_cols.items():
        encoded_df[demo_qid] = vals

    # Quality Rule 1: Drop row if > 20% of the 24 scored items are missing (> 4 missing)
    scored_cols = FEATURE_ORDER
    missing_per_row = encoded_df[scored_cols].isna().sum(axis=1)
    drop_mask = missing_per_row > 4
    dropped_count = int(drop_mask.sum())
    
    kept_df = encoded_df[~drop_mask].copy()
    rows_used = len(kept_df)
    if rows_used == 0:
        raise ValueError("All rows were dropped due to missing data (> 4 missing scored items).")

    # Impute remaining missing items with that item's median over kept rows
    imputed_per_item = {}
    for col in scored_cols:
        col_median = kept_df[col].median()
        # Fallback to score_min if all missing
        if pd.isna(col_median):
            col_median = float(scored_questions[col]["score_min"])
        num_missing = int(kept_df[col].isna().sum())
        imputed_per_item[col] = num_missing
        kept_df[col] = kept_df[col].fillna(col_median)

    # Quality Rule 2: Straight-lining detection (all 24 scored answers are identical)
    def is_straight_line(r):
        vals = [r[c] for c in scored_cols]
        return len(set(vals)) == 1

    straight_lining_count = int(kept_df.apply(is_straight_line, axis=1).sum())

    data_report = {
        "rows_read": total_rows,
        "rows_used": rows_used,
        "rows_dropped": dropped_count,
        "drop_reason": "> 4 scored items missing (> 20%)",
        "imputed_cells_per_item": imputed_per_item,
        "header_matches": header_report["matched"],
        "unmatched_values": {qid: dict(counts) for qid, counts in unmatched_counts.items() if counts},
        "straight_lining_count": straight_lining_count,
        "is_demo": bool(is_demo)
    }

    return kept_df, data_report

