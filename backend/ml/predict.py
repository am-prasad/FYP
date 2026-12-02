import sys
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import numpy as np

_backend_dir = Path(__file__).resolve().parent.parent
_project_root = _backend_dir.parent
for _p in (str(_project_root), str(_backend_dir)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from backend.ml.config_loader import (
    load_and_validate_configs,
    ConfigBundle,
    FEATURE_ORDER,
    EXPECTED_QUOTIENT_ITEMS
)
from backend.ml.encode import encode_single_answer
from backend.ml.scoring import (
    normalize_item_score,
    compute_quotient_scores,
    compute_z_and_levels
)
from backend.ml.labelling import assign_profile_label


class ModelPredictor:
    def __init__(self, artifacts_dir: Optional[Path] = None):
        self.project_root = _project_root
        self.backend_dir = _backend_dir
        if artifacts_dir:
            self.artifacts_dir = Path(artifacts_dir)
        elif (self.project_root / "artifacts").is_dir():
            self.artifacts_dir = self.project_root / "artifacts"
        else:
            self.artifacts_dir = self.backend_dir / "artifacts"
        self.config_bundle = load_and_validate_configs()
        
        self.model = None
        self.norms: Dict[str, Dict[str, float]] = {}
        self.label_spec: Dict[str, Any] = {}
        self.feature_order: List[str] = FEATURE_ORDER
        self.meta: Dict[str, Any] = {}
        self.model_loaded = False
        
        self._load_artifacts()

    def _load_artifacts(self):
        model_zip = self.artifacts_dir / "tabnet_model.zip"
        norms_path = self.artifacts_dir / "norms.json"
        label_spec_path = self.artifacts_dir / "label_spec.json"
        meta_path = self.artifacts_dir / "meta.json"

        if not (model_zip.is_file() and norms_path.is_file() and label_spec_path.is_file()):
            self.model_loaded = False
            return

        with open(norms_path, "r", encoding="utf-8") as f:
            self.norms = json.load(f)
        with open(label_spec_path, "r", encoding="utf-8") as f:
            self.label_spec = json.load(f)
        if meta_path.is_file():
            with open(meta_path, "r", encoding="utf-8") as f:
                self.meta = json.load(f)

        try:
            from pytorch_tabnet.tab_model import TabNetClassifier
        except ImportError:
            from backend.ml.tabnet import TabNetClassifier

        model = TabNetClassifier()
        model.load_model(str(model_zip))
        self.model = model
        self.model_loaded = True

    def validate_answers(self, answers: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """Validates incoming questionnaire answers against config/questions.json.
        Returns:
          (validated_scored_answers, demographic_answers)
        Raises ValueError with readable message on any validation error.
        """
        questions_by_id = self.config_bundle.questions_by_id

        # Check for unknown question IDs
        for qid in answers.keys():
            if qid not in questions_by_id:
                raise ValueError(f"Unknown question ID: '{qid}'")

        scored_answers: Dict[str, Any] = {}
        demographic_answers: Dict[str, Any] = {
            "Q1": answers.get("Q1"),
            "Q2": answers.get("Q2"),
            "Q3": answers.get("Q3")
        }

        # Check required questions
        for q in self.config_bundle.questions:
            qid = q["id"]
            is_required = q.get("required", False)
            is_scored = q.get("scored", False)
            raw_val = answers.get(qid)

            if is_required and (raw_val is None or (isinstance(raw_val, str) and not raw_val.strip()) or (isinstance(raw_val, list) and len(raw_val) == 0)):
                raise ValueError(f"Missing required question: '{qid}' ({q['short']})")

            # Check single option validity
            if q["type"] == "single" and raw_val is not None and str(raw_val).strip():
                valid_labels = [opt["label"] for opt in q.get("options", [])]
                # Q8 has 'Other' fallback
                if qid == "Q8":
                    pass
                else:
                    norm_val = str(raw_val).strip()
                    # Check exact or contains
                    matched = False
                    for vl in valid_labels:
                        if vl.lower() == norm_val.lower() or vl.lower() in norm_val.lower():
                            matched = True
                            break
                    if not matched:
                        raise ValueError(f"Invalid option '{raw_val}' for question '{qid}'. Valid options: {valid_labels}")

            # Check multi option validity
            if q["type"] == "multi" and raw_val is not None:
                valid_labels = [opt["label"] for opt in q.get("options", [])]
                items = raw_val if isinstance(raw_val, (list, tuple)) else [str(raw_val)]
                for item in items:
                    item_str = str(item).strip()
                    if item_str:
                        matched = any(vl.lower() in item_str.lower() or item_str.lower() in vl.lower() for vl in valid_labels)
                        if not matched:
                            raise ValueError(f"Invalid option '{item}' for multi-select question '{qid}'. Valid options: {valid_labels}")

            if is_scored:
                scored_answers[qid] = raw_val

        return scored_answers, demographic_answers

    def predict(
        self,
        answers: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Runs inference and generates full prediction object conforming to Section 7."""
        if not self.model_loaded:
            raise RuntimeError("Model not trained. Run: python -m backend.ml.train --xlsx data/responses.xlsx")

        scored_answers, demographics = self.validate_answers(answers)
        scored_questions = {q["id"]: q for q in self.config_bundle.scored_questions}

        # 1. Encode and normalize each scored item
        encoded_scores: Dict[str, float] = {}
        normalized_scores: Dict[str, float] = {}
        raw_answer_labels: Dict[str, str] = {}

        for qid in self.feature_order:
            q_def = scored_questions[qid]
            raw_val = scored_answers.get(qid)
            score, label, _ = encode_single_answer(q_def, raw_val)
            if score is None:
                score = float(q_def["score_min"])
                label = ""

            s_min = float(q_def["score_min"])
            s_max = float(q_def["score_max"])
            norm_score = normalize_item_score(score, s_min, s_max)

            encoded_scores[qid] = score
            normalized_scores[qid] = norm_score
            raw_answer_labels[qid] = label or str(raw_val)

        # 2. Compute quotient scores (IQ, EQ, SQ, AQ)
        quotient_res = compute_quotient_scores(normalized_scores)
        quotient_scores_dict = {q: quotient_res[q]["score"] for q in ("IQ", "EQ", "SQ", "AQ")}

        # 3. Compute z-scores, levels
        z_and_levels = compute_z_and_levels(
            quotient_scores=quotient_scores_dict,
            norms=self.norms,
            z_low=self.config_bundle.z_low,
            z_high=self.config_bundle.z_high
        )

        quotients_payload = {}
        for q in ("IQ", "EQ", "SQ", "AQ"):
            quotients_payload[q] = {
                "score": z_and_levels[q]["score"],
                "z": z_and_levels[q]["z"],
                "level": z_and_levels[q]["level"],
                "norm_mean": z_and_levels[q]["norm_mean"],
                "norm_sd": z_and_levels[q]["norm_sd"],
                "items_used": quotient_res[q]["items_used"]
            }

        # 4. Rule-based profile label
        z_dict = {q: z_and_levels[q]["z"] for q in ("IQ", "EQ", "SQ", "AQ")}
        rule_label_res = assign_profile_label(z_dict, self.config_bundle)
        rule_profile_payload = {
            "id": rule_label_res["id"],
            "name": rule_label_res["name"],
            "borderline": rule_label_res["borderline"]
        }

        # 5. TabNet Model Prediction
        feature_vector = np.array([[normalized_scores[qid] for qid in self.feature_order]], dtype=np.float32)
        model_probs = self.model.predict_proba(feature_vector)[0]

        # Map model probabilities to all 7 profiles
        label_encoder_classes = self.label_spec.get("label_encoder_classes", [])
        prob_by_class: Dict[int, float] = {p["id"]: 0.0 for p in self.config_bundle.profiles}
        for class_id, p_val in zip(label_encoder_classes, model_probs):
            prob_by_class[int(class_id)] = float(p_val)

        # Sort profiles by probability descending
        sorted_probs = sorted(prob_by_class.items(), key=lambda x: x[1], reverse=True)
        top1_id, top1_prob = sorted_probs[0]
        top2_id, top2_prob = sorted_probs[1]

        borderline_pred = bool((top1_prob - top2_prob) < 0.15)
        top1_profile_def = self.config_bundle.profiles_by_id[top1_id]
        top2_profile_def = self.config_bundle.profiles_by_id[top2_id]

        probabilities_list = [
            {
                "id": p["id"],
                "name": p["name"],
                "p": round(prob_by_class[p["id"]], 4)
            }
            for p in self.config_bundle.profiles
        ]

        prediction_payload = {
            "profile_id": top1_id,
            "name": top1_profile_def["name"],
            "subtitle": top1_profile_def["subtitle"],
            "probability": round(top1_prob, 4),
            "probabilities": probabilities_list,
            "borderline": borderline_pred,
            "runner_up": {
                "id": top2_id,
                "name": top2_profile_def["name"],
                "p": round(top2_prob, 4)
            }
        }

        # 6. TabNet Local Explanation (Masks)
        M_explain, _ = self.model.explain(feature_vector)
        row_importance = M_explain[0]
        imp_sum = float(np.sum(row_importance))
        imp_normalized = (row_importance / imp_sum) if imp_sum > 0 else np.full_like(row_importance, 1.0 / len(row_importance))
        
        # Rescale so maximum is 1 for display
        max_imp = float(np.max(imp_normalized))
        imp_display = (imp_normalized / max_imp) if max_imp > 0 else imp_normalized

        # Quotient importance: sum per quotient
        quotient_importance = {"IQ": 0.0, "EQ": 0.0, "SQ": 0.0, "AQ": 0.0}
        for qid, imp_val in zip(self.feature_order, imp_normalized):
            quot = scored_questions[qid]["quotient"]
            quotient_importance[quot] += float(imp_val)

        quotient_importance_rounded = {q: round(val, 4) for q, val in quotient_importance.items()}

        # Top 5 items with highest local importance
        item_importance_entries = []
        for i, qid in enumerate(self.feature_order):
            q_def = scored_questions[qid]
            item_importance_entries.append({
                "question_id": qid,
                "short": q_def["short"],
                "quotient": q_def["quotient"],
                "component": q_def["component"],
                "answer": raw_answer_labels[qid],
                "item_score": round(normalized_scores[qid], 2),
                "importance": round(float(imp_display[i]), 4),
                "norm_imp": float(imp_normalized[i])
            })

        item_importance_entries.sort(key=lambda x: x["importance"], reverse=True)
        top_5_items = item_importance_entries[:5]

        # Strip internal temporary key
        for item in top_5_items:
            item.pop("norm_imp", None)

        explanation_payload = {
            "top_items": top_5_items,
            "quotient_importance": quotient_importance_rounded
        }

        # Model version
        model_ver = self.meta.get("model_version", "tabnet_v1")

        return {
            "model_version": model_ver,
            "quotients": quotients_payload,
            "rule_profile": rule_profile_payload,
            "prediction": prediction_payload,
            "explanation": explanation_payload,
            "scored_answers": encoded_scores,
            "demographics": demographics
        }

