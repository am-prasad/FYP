import sys
from pathlib import Path
import json
from typing import Any, Dict, List, Optional


BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent

for _p in (str(PROJECT_ROOT), str(BACKEND_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

CONFIG_DIR = PROJECT_ROOT / "config" if (PROJECT_ROOT / "config").is_dir() else (BACKEND_DIR / "config")

EXPECTED_QUOTIENT_ITEMS = {
    "IQ": ["Q6", "Q7", "Q8", "Q9", "Q10", "Q13"],
    "EQ": ["Q17", "Q18", "Q20", "Q26", "Q35"],
    "SQ": ["Q5", "Q14", "Q15", "Q22", "Q23", "Q27", "Q28", "Q30", "Q31"],
    "AQ": ["Q12", "Q19", "Q36", "Q37"]
}

# 24 items in question order as specified in Section 6
FEATURE_ORDER = [
    "Q5", "Q6", "Q7", "Q8", "Q9", "Q10", "Q12", "Q13", "Q14", "Q15",
    "Q17", "Q18", "Q19", "Q20", "Q22", "Q23", "Q26", "Q27", "Q28", "Q30",
    "Q31", "Q35", "Q36", "Q37"
]


class ConfigValidationError(ValueError):
    """Raised when JSON configuration files fail validation."""
    pass


class ConfigBundle:
    def __init__(self, questions_data: Dict[str, Any], profiles_data: Dict[str, Any], recommendations_data: Dict[str, Any]):
        self.questions_data = questions_data
        self.profiles_data = profiles_data
        self.recommendations_data = recommendations_data
        
        self.questions: List[Dict[str, Any]] = questions_data.get("questions", [])
        self.questions_by_id: Dict[str, Dict[str, Any]] = {q["id"]: q for q in self.questions}
        self.scored_questions: List[Dict[str, Any]] = [q for q in self.questions if q.get("scored") is True]
        self.unscored_questions: List[Dict[str, Any]] = [q for q in self.questions if not q.get("scored")]
        
        self.profiles: List[Dict[str, Any]] = profiles_data.get("profiles", [])
        self.profiles_by_id: Dict[int, Dict[str, Any]] = {p["id"]: p for p in self.profiles}
        
        self.z_low: float = float(profiles_data.get("z_low", -0.5))
        self.z_high: float = float(profiles_data.get("z_high", 0.5))
        self.clip: float = float(profiles_data.get("clip", 2.0))
        self.label_margin: float = float(profiles_data.get("label_margin", 0.25))
        
        self.actions: Dict[str, List[Dict[str, Any]]] = recommendations_data.get("actions", {})
        self.maintain: List[Dict[str, Any]] = recommendations_data.get("maintain", [])
        self.support_note: Optional[str] = recommendations_data.get("support_note")
        self.disclaimer: str = recommendations_data.get("disclaimer", "")


def load_and_validate_configs(config_dir: Optional[Path] = None) -> ConfigBundle:
    """Loads and strictly validates questions.json, profiles.json, recommendations.json."""
    if config_dir:
        c_dir = Path(config_dir)
        if not c_dir.is_dir():
            if (PROJECT_ROOT / c_dir).is_dir():
                c_dir = PROJECT_ROOT / c_dir
            elif (BACKEND_DIR / c_dir).is_dir():
                c_dir = BACKEND_DIR / c_dir
    else:
        c_dir = CONFIG_DIR
    
    questions_path = c_dir / "questions.json"
    profiles_path = c_dir / "profiles.json"
    recommendations_path = c_dir / "recommendations.json"
    
    for path in (questions_path, profiles_path, recommendations_path):
        if not path.is_file():
            raise ConfigValidationError(f"Required configuration file missing: {path}")
            
    with open(questions_path, "r", encoding="utf-8") as f:
        questions_data = json.load(f)
    with open(profiles_path, "r", encoding="utf-8") as f:
        profiles_data = json.load(f)
    with open(recommendations_path, "r", encoding="utf-8") as f:
        recommendations_data = json.load(f)
        
    questions = questions_data.get("questions", [])
    if len(questions) != 38:
        raise ConfigValidationError(f"Expected 38 questions in questions.json, found {len(questions)}")
        
    scored = [q for q in questions if q.get("scored") is True]
    if len(scored) != 24:
        raise ConfigValidationError(f"Expected 24 scored questions, found {len(scored)}")
        
    quotient_groups: Dict[str, List[str]] = {"IQ": [], "EQ": [], "SQ": [], "AQ": []}
    for q in scored:
        qid = q.get("id")
        quot = q.get("quotient")
        if quot not in quotient_groups:
            raise ConfigValidationError(f"Question {qid} has invalid quotient '{quot}'")
        quotient_groups[quot].append(qid)
        
        # Check component and direction
        if not q.get("component"):
            raise ConfigValidationError(f"Scored question {qid} is missing component")
        if not q.get("direction"):
            raise ConfigValidationError(f"Scored question {qid} is missing direction")
            
        # Check score bounds
        s_min = q.get("score_min")
        s_max = q.get("score_max")
        if s_min is None or s_max is None or s_min >= s_max:
            raise ConfigValidationError(f"Question {qid} invalid score_min ({s_min}) or score_max ({s_max})")
            
        # Check options or rule
        if q.get("rule"):
            rule = q["rule"]
            rule_type = rule.get("type")
            if rule_type == "count_selected":
                if not rule.get("count_options"):
                    raise ConfigValidationError(f"Question {qid} count_selected rule missing count_options")
            elif rule_type == "adaptive_minus_avoidance":
                if not rule.get("adaptive_options") or not rule.get("avoid_options"):
                    raise ConfigValidationError(f"Question {qid} adaptive_minus_avoidance rule invalid")
            else:
                raise ConfigValidationError(f"Question {qid} unknown rule type '{rule_type}'")
        else:
            opts = q.get("options")
            if not opts or not isinstance(opts, list):
                raise ConfigValidationError(f"Scored question {qid} has no options or rule")
            for opt in opts:
                if "score" not in opt:
                    raise ConfigValidationError(f"Scored question {qid} option '{opt.get('label')}' missing score")

    # Validate quotient item composition
    for quot, expected_items in EXPECTED_QUOTIENT_ITEMS.items():
        actual_items = quotient_groups[quot]
        if sorted(actual_items) != sorted(expected_items):
            raise ConfigValidationError(f"Quotient {quot} items mismatch. Expected {expected_items}, found {actual_items}")

    # Validate profiles
    profiles = profiles_data.get("profiles", [])
    if len(profiles) != 7:
        raise ConfigValidationError(f"Expected 7 profiles, found {len(profiles)}")
        
    for p in profiles:
        pid = p.get("id")
        if pid not in range(1, 8):
            raise ConfigValidationError(f"Invalid profile id {pid}")
        proto = p.get("prototype", {})
        for q_key in ("IQ", "EQ", "SQ", "AQ"):
            if q_key not in proto:
                raise ConfigValidationError(f"Profile {pid} prototype missing quotient {q_key}")

    # Validate recommendations
    actions = recommendations_data.get("actions", {})
    for q_key in ("IQ", "EQ", "SQ", "AQ"):
        if q_key not in actions or len(actions[q_key]) == 0:
            raise ConfigValidationError(f"Missing action recommendations for quotient {q_key}")

    return ConfigBundle(questions_data, profiles_data, recommendations_data)

