import os
import sys
import json
import hashlib
import argparse
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Ensure project root and backend dir are in sys.path
BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent
for _p in (str(PROJECT_ROOT), str(BACKEND_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split, StratifiedKFold
from sklearn.preprocessing import LabelEncoder
import torch

from backend.ml.config_loader import load_and_validate_configs, FEATURE_ORDER, ConfigBundle
from backend.ml.encode import encode_dataset
from backend.ml.scoring import normalize_item_score, compute_dataset_norms, compute_z_and_levels
from backend.ml.labelling import assign_profile_label
from backend.ml.metrics import compute_test_metrics, compute_distributions


def train_model(
    xlsx_path: Path,
    is_demo: bool = False,
    cv_folds: int = 5,
    artifacts_dir: Optional[Path] = None
) -> Dict[str, Any]:
    """Runs the complete TabNet training pipeline described in Section 6."""
    try:
        from pytorch_tabnet.tab_model import TabNetClassifier
    except ImportError:
        from backend.ml.tabnet import TabNetClassifier

    if artifacts_dir is None:
        artifacts_dir = PROJECT_ROOT / "artifacts" if (PROJECT_ROOT / "artifacts").exists() else (BACKEND_DIR / "artifacts")
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    # Validate demo flag rules and resolve path
    p = Path(xlsx_path)
    if not p.is_file():
        if (PROJECT_ROOT / p).is_file():
            p = PROJECT_ROOT / p
        elif (PROJECT_ROOT / "data" / p.name).is_file():
            p = PROJECT_ROOT / "data" / p.name
        elif (BACKEND_DIR / "data" / p.name).is_file():
            p = BACKEND_DIR / "data" / p.name
        else:
            raise FileNotFoundError(f"Input file not found: {xlsx_path}")
    xlsx_path = p.resolve()

    if not is_demo and xlsx_path.name == "demo_responses.xlsx":
        raise ValueError(
            "Cannot train with demo_responses.xlsx without the explicit --demo flag. "
            "Use --demo for synthetic demo data, or specify your real dataset with --xlsx."
        )

    # Calculate short hash of xlsx bytes for model_version
    with open(xlsx_path, "rb") as f:
        file_bytes = f.read()
    file_hash = hashlib.sha256(file_bytes).hexdigest()[:8]
    model_version = f"{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}_{file_hash}"

    # 1. Load and validate configurations (Single source of truth)
    config_bundle = load_and_validate_configs()

    # 2. Read first sheet of Excel file
    df_raw = pd.read_excel(xlsx_path, sheet_name=0, engine="openpyxl")

    # 3. Encode answers to raw numbers according to Section 4
    df_encoded, data_report = encode_dataset(df_raw, config_bundle, is_demo=is_demo)

    # 4. Item normalisation: item_norm = (raw - min) / (max - min) in [0, 1]
    scored_questions = {q["id"]: q for q in config_bundle.scored_questions}
    df_item_norms = pd.DataFrame()
    for qid in FEATURE_ORDER:
        q_def = scored_questions[qid]
        s_min = float(q_def["score_min"])
        s_max = float(q_def["score_max"])
        df_item_norms[qid] = df_encoded[qid].apply(lambda v: normalize_item_score(float(v), s_min, s_max))

    # 5. Compute population norms (mean, sd with ddof=0) and quotient scores
    norms, quotient_df = compute_dataset_norms(df_item_norms)

    # 6. Compute z-scores, levels, and rule profile labels
    rule_labels: List[int] = []
    rule_names: List[str] = []
    borderline_flags: List[bool] = []
    level_records: Dict[str, List[str]] = {"IQ": [], "EQ": [], "SQ": [], "AQ": []}
    z_records: Dict[str, List[float]] = {"IQ": [], "EQ": [], "SQ": [], "AQ": []}

    for idx, row in quotient_df.iterrows():
        q_scores = {q: float(row[q]) for q in ("IQ", "EQ", "SQ", "AQ")}
        z_and_levels = compute_z_and_levels(q_scores, norms, config_bundle.z_low, config_bundle.z_high)
        for q in ("IQ", "EQ", "SQ", "AQ"):
            level_records[q].append(z_and_levels[q]["level"])
            z_records[q].append(z_and_levels[q]["z"])
            
        z_dict = {q: z_and_levels[q]["z"] for q in ("IQ", "EQ", "SQ", "AQ")}
        label_res = assign_profile_label(z_dict, config_bundle)
        rule_labels.append(label_res["id"])
        rule_names.append(label_res["name"])
        borderline_flags.append(label_res["borderline"])

    # Save scored_responses.csv (no identifiers, only scored items and scores)
    scored_csv_df = df_item_norms.copy()
    for q in ("IQ", "EQ", "SQ", "AQ"):
        scored_csv_df[f"{q}_score"] = quotient_df[q]
        scored_csv_df[f"{q}_z"] = z_records[q]
        scored_csv_df[f"{q}_level"] = level_records[q]
    scored_csv_df["rule_profile_id"] = rule_labels
    scored_csv_df["rule_profile_name"] = rule_names
    scored_csv_df["borderline"] = borderline_flags
    scored_csv_df.to_csv(artifacts_dir / "scored_responses.csv", index=False)

    # 7. Model setup: features and targets
    X = df_item_norms[FEATURE_ORDER].values.astype(np.float32)
    y = np.array(rule_labels, dtype=np.int64)

    classes_present = sorted(list(set(rule_labels)))
    label_encoder = LabelEncoder()
    y_encoded = label_encoder.fit_transform(y)

    # Split: 70% train / 15% validation / 15% test, random_state=42
    # Check if smallest class in y has at least 3 samples for stratification
    class_counts = pd.Series(y).value_counts()
    min_class_count = int(class_counts.min()) if len(class_counts) > 0 else 0
    can_stratify = min_class_count >= 3

    if can_stratify:
        X_train, X_temp, y_train, y_temp = train_test_split(
            X, y_encoded, test_size=0.30, random_state=42, stratify=y_encoded
        )
        # Check temp split for stratification
        temp_counts = pd.Series(y_temp).value_counts()
        can_stratify_temp = int(temp_counts.min()) >= 2
        if can_stratify_temp:
            X_val, X_test, y_val, y_test = train_test_split(
                X_temp, y_temp, test_size=0.50, random_state=42, stratify=y_temp
            )
        else:
            X_val, X_test, y_val, y_test = train_test_split(
                X_temp, y_temp, test_size=0.50, random_state=42
            )
    else:
        X_train, X_temp, y_train, y_temp = train_test_split(
            X, y_encoded, test_size=0.30, random_state=42
        )
        X_val, X_test, y_val, y_test = train_test_split(
            X_temp, y_temp, test_size=0.50, random_state=42
        )

    split_info = {
        "train_size": len(X_train),
        "val_size": len(X_val),
        "test_size": len(X_test),
        "stratified": bool(can_stratify),
        "classes_present": classes_present,
        "classes_missing": [p["id"] for p in config_bundle.profiles if p["id"] not in classes_present]
    }

    # 8. Fixed TabNet Hyperparameters (Section 6)
    torch.manual_seed(42)
    np.random.seed(42)

    batch_size = int(min(32, len(X_train)))
    virtual_batch_size = int(min(16, batch_size))

    model = TabNetClassifier(
        n_d=16,
        n_a=16,
        n_steps=3,
        gamma=1.3,
        n_independent=2,
        n_shared=2,
        lambda_sparse=1e-3,
        mask_type="sparsemax",
        optimizer_fn=torch.optim.Adam,
        optimizer_params={"lr": 2e-2},
        scheduler_fn=torch.optim.lr_scheduler.StepLR,
        scheduler_params={"step_size": 50, "gamma": 0.9},
        seed=42,
        verbose=0
    )

    model.fit(
        X_train=X_train,
        y_train=y_train,
        eval_set=[(X_val, y_val)],
        eval_name=["val"],
        eval_metric=["accuracy"],
        max_epochs=200,
        patience=30,
        batch_size=batch_size,
        virtual_batch_size=virtual_batch_size,
        drop_last=False
    )

    # Training history
    raw_history = model.history.history if hasattr(model.history, "history") else model.history
    loss_history = [float(x) for x in (raw_history.get("loss", []) if isinstance(raw_history, dict) else raw_history["loss"])]
    val_acc_vals = []
    if isinstance(raw_history, dict):
        val_acc_vals = raw_history.get("val_accuracy", raw_history.get("val_0_accuracy", []))
    else:
        try:
            val_acc_vals = raw_history["val_accuracy"]
        except Exception:
            try:
                val_acc_vals = raw_history["val_0_accuracy"]
            except Exception:
                val_acc_vals = []
    val_acc_history = [float(x) for x in val_acc_vals]
    history = {"loss": loss_history, "val_accuracy": val_acc_history}

    # Predictions on test set (unmapped to original IDs)
    y_test_pred_enc = model.predict(X_test)
    y_test_pred = label_encoder.inverse_transform(y_test_pred_enc)
    y_test_true = label_encoder.inverse_transform(y_test)
    y_test_prob = model.predict_proba(X_test)

    # Train and Val accuracy
    y_train_pred_enc = model.predict(X_train)
    train_acc = float((y_train_pred_enc == y_train).mean())
    y_val_pred_enc = model.predict(X_val)
    val_acc = float((y_val_pred_enc == y_val).mean())

    # Optional Cross Validation on train+val data
    X_train_val = np.vstack([X_train, X_val])
    y_train_val = np.concatenate([y_train, y_val])
    tv_counts = pd.Series(y_train_val).value_counts()
    min_tv_count = int(tv_counts.min()) if len(tv_counts) > 0 else 0

    cv_results = {}
    if cv_folds > 1:
        if min_tv_count >= cv_folds:
            skf = StratifiedKFold(n_splits=cv_folds, shuffle=True, random_state=42)
            fold_accs = []
            fold_f1s = []
            for fold_train_idx, fold_val_idx in skf.split(X_train_val, y_train_val):
                X_f_tr, y_f_tr = X_train_val[fold_train_idx], y_train_val[fold_train_idx]
                X_f_va, y_f_va = X_train_val[fold_val_idx], y_train_val[fold_val_idx]
                
                f_batch = int(min(32, len(X_f_tr)))
                f_vbatch = int(min(16, f_batch))
                
                f_model = TabNetClassifier(
                    n_d=16, n_a=16, n_steps=3, gamma=1.3, n_independent=2, n_shared=2,
                    lambda_sparse=1e-3, mask_type="sparsemax",
                    optimizer_fn=torch.optim.Adam, optimizer_params={"lr": 2e-2},
                    scheduler_fn=torch.optim.lr_scheduler.StepLR, scheduler_params={"step_size": 50, "gamma": 0.9},
                    seed=42, verbose=0
                )
                f_model.fit(
                    X_train=X_f_tr, y_train=y_f_tr,
                    eval_set=[(X_f_va, y_f_va)], eval_name=["val"], eval_metric=["accuracy"],
                    max_epochs=200, patience=30, batch_size=f_batch, virtual_batch_size=f_vbatch, drop_last=False
                )
                f_pred = f_model.predict(X_f_va)
                from sklearn.metrics import accuracy_score, f1_score
                fold_accs.append(float(accuracy_score(y_f_va, f_pred)))
                fold_f1s.append(float(f1_score(y_f_va, f_pred, average="macro", zero_division=0)))

            cv_results = {
                "performed": True,
                "k_folds": cv_folds,
                "mean_accuracy": round(float(np.mean(fold_accs)), 4),
                "sd_accuracy": round(float(np.std(fold_accs, ddof=0)), 4),
                "mean_macro_f1": round(float(np.mean(fold_f1s)), 4),
                "sd_macro_f1": round(float(np.std(fold_f1s, ddof=0)), 4)
            }
        else:
            cv_results = {
                "performed": False,
                "k_folds": cv_folds,
                "reason": f"Smallest class in train+val split has {min_tv_count} samples, fewer than {cv_folds} folds."
            }

    # 9. Compute Test Metrics
    metrics_report = compute_test_metrics(
        y_true=y_test_true,
        y_pred=y_test_pred,
        y_prob=y_test_prob,
        classes_present=classes_present,
        config_bundle=config_bundle,
        train_acc=train_acc,
        val_acc=val_acc,
        history=history,
        cv_results=cv_results
    )

    # 10. Compute Distributions
    distributions_report = compute_distributions(
        kept_df=df_encoded,
        labels=rule_labels,
        quotient_df=quotient_df,
        config_bundle=config_bundle,
        split_info=split_info
    )

    # 11. Global Feature Importance
    importances = model.feature_importances_
    feature_importance_list = []
    for qid, imp_val in zip(FEATURE_ORDER, importances):
        q_def = scored_questions[qid]
        feature_importance_list.append({
            "question_id": qid,
            "short": q_def["short"],
            "quotient": q_def["quotient"],
            "component": q_def["component"],
            "importance": round(float(imp_val), 4)
        })
    feature_importance_list.sort(key=lambda x: x["importance"], reverse=True)

    # 12. Save all artifacts in artifacts/
    # (a) Model weights
    model_save_path = str(artifacts_dir / "tabnet_model")
    model.save_model(model_save_path)

    # (b) norms.json
    with open(artifacts_dir / "norms.json", "w", encoding="utf-8") as f:
        json.dump(norms, f, indent=2)

    # (c) label_spec.json
    label_spec = {
        "z_low": config_bundle.z_low,
        "z_high": config_bundle.z_high,
        "clip": config_bundle.clip,
        "label_margin": config_bundle.label_margin,
        "classes_present": classes_present,
        "label_encoder_classes": [int(x) for x in label_encoder.classes_],
        "prototypes": {p["id"]: p["prototype"] for p in config_bundle.profiles}
    }
    with open(artifacts_dir / "label_spec.json", "w", encoding="utf-8") as f:
        json.dump(label_spec, f, indent=2)

    # (d) feature_order.json
    with open(artifacts_dir / "feature_order.json", "w", encoding="utf-8") as f:
        json.dump(FEATURE_ORDER, f, indent=2)

    # (e) metrics.json
    with open(artifacts_dir / "metrics.json", "w", encoding="utf-8") as f:
        json.dump(metrics_report, f, indent=2)

    # (f) distributions.json
    with open(artifacts_dir / "distributions.json", "w", encoding="utf-8") as f:
        json.dump(distributions_report, f, indent=2)

    # (g) feature_importance.json
    with open(artifacts_dir / "feature_importance.json", "w", encoding="utf-8") as f:
        json.dump(feature_importance_list, f, indent=2)

    # (h) data_report.json
    with open(artifacts_dir / "data_report.json", "w", encoding="utf-8") as f:
        json.dump(data_report, f, indent=2)

    # (i) meta.json
    hyperparameters = {
        "n_d": 16,
        "n_a": 16,
        "n_steps": 3,
        "gamma": 1.3,
        "n_independent": 2,
        "n_shared": 2,
        "lambda_sparse": 1e-3,
        "mask_type": "sparsemax",
        "lr": 2e-2,
        "step_size": 50,
        "scheduler_gamma": 0.9,
        "batch_size": batch_size,
        "virtual_batch_size": virtual_batch_size,
        "patience": 30,
        "max_epochs": 200,
        "seed": 42
    }
    try:
        import pytorch_tabnet
        tabnet_ver = pytorch_tabnet.__version__
    except Exception:
        tabnet_ver = "unknown"

    import sklearn
    meta_info = {
        "model_version": model_version,
        "trained_at": datetime.utcnow().isoformat() + "Z",
        "seed": 42,
        "data_source": "demo" if is_demo else "real",
        "is_demo": bool(is_demo),
        "library_versions": {
            "torch": torch.__version__,
            "pytorch_tabnet": tabnet_ver,
            "scikit_learn": sklearn.__version__,
            "pandas": pd.__version__,
            "numpy": np.__version__
        },
        "hyperparameters": hyperparameters
    }
    with open(artifacts_dir / "meta.json", "w", encoding="utf-8") as f:
        json.dump(meta_info, f, indent=2)

    print(f"Training completed successfully! Model version: {model_version}")
    print(f"Artifacts written to: {artifacts_dir}")
    print(f"Test Accuracy: {metrics_report['accuracy']}, Macro F1: {metrics_report['macro_f1']}")
    return meta_info


def main():
    parser = argparse.ArgumentParser(description="Train TabNet model on psychometric questionnaire responses.")
    parser.add_argument("--xlsx", type=str, default=None, help="Path to Google Form Excel export (e.g. data/responses.xlsx)")
    parser.add_argument("--demo", action="store_true", help="Train on synthetic demo data (data/demo_responses.xlsx)")
    parser.add_argument("--cv", type=int, default=5, help="Number of cross-validation folds (default: 5)")
    parser.add_argument("--artifacts-dir", type=str, default=None, help="Output directory for model artifacts")
    
    args = parser.parse_args()

    if args.demo:
        demo_candidates = [
            PROJECT_ROOT / "data" / "demo_responses.xlsx",
            BACKEND_DIR / "data" / "demo_responses.xlsx",
            Path("data/demo_responses.xlsx")
        ]
        demo_path = None
        for cand in demo_candidates:
            if cand.is_file():
                demo_path = cand
                break
        if demo_path is None:
            demo_path = PROJECT_ROOT / "data" / "demo_responses.xlsx"
            print("Demo responses not found. Generating demo data...")
            try:
                from scripts.make_demo_xlsx import generate_demo_responses
            except ImportError:
                from make_demo_xlsx import generate_demo_responses
            generate_demo_responses(output_path=demo_path)
        xlsx_file = demo_path
        is_demo = True
    else:
        if not args.xlsx:
            parser.error("Either --xlsx <path> or --demo is required.")
        xlsx_file = Path(args.xlsx)
        is_demo = False

    if args.artifacts_dir:
        art_dir = Path(args.artifacts_dir)
    else:
        art_dir = (PROJECT_ROOT / "artifacts") if (PROJECT_ROOT / "artifacts").exists() else (BACKEND_DIR / "artifacts")
    train_model(xlsx_path=xlsx_file, is_demo=is_demo, cv_folds=args.cv, artifacts_dir=art_dir)


if __name__ == "__main__":
    main()
