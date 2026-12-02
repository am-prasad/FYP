import sys
import random
from pathlib import Path
from datetime import datetime, timedelta

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd
from openpyxl import Workbook

from backend.ml.config_loader import load_and_validate_configs, EXPECTED_QUOTIENT_ITEMS


def generate_demo_responses(
    num_rows_per_profile: int = 30,
    output_path: Path = None,
    seed: int = 42
) -> Path:
    random.seed(seed)
    configs = load_and_validate_configs()
    questions = configs.questions

    if output_path is None:
        output_path = Path(__file__).resolve().parent.parent / "data" / "demo_responses.xlsx"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # 7 profiles
    profile_prototypes = {p["id"]: p["prototype"] for p in configs.profiles}

    def target_to_level(val: float) -> str:
        if val >= 0.5:
            return "H"
        if val <= -0.5:
            return "L"
        return "Avg"

    rows = []
    base_time = datetime(2024, 1, 15, 9, 0, 0)

    for pid in range(1, 8):
        proto = profile_prototypes[pid]
        quot_levels = {q: target_to_level(proto[q]) for q in ("IQ", "EQ", "SQ", "AQ")}

        for i in range(num_rows_per_profile):
            row_dict = {}
            # Timestamp column (Google Form export format)
            timestamp = base_time + timedelta(hours=len(rows) * 2, minutes=random.randint(0, 59))
            row_dict["Timestamp"] = timestamp.strftime("%Y/%m/%d %I:%M:%S %p GMT+5:30")
            row_dict["Email Address"] = f"student_{len(rows)+1}@school.edu"

            for q in questions:
                qid = q["id"]
                header = q["header"]
                q_type = q.get("type")
                is_scored = q.get("scored", False)
                quot = q.get("quotient")

                # Context / Demographics / Unscored questions
                if not is_scored:
                    if qid == "Q1":  # Age
                        row_dict[header] = random.choice([opt["label"] for opt in q["options"]])
                    elif qid == "Q2":  # Gender
                        row_dict[header] = random.choice([opt["label"] for opt in q["options"]])
                    elif qid == "Q3":  # Grade
                        row_dict[header] = random.choice([opt["label"] for opt in q["options"]])
                    elif qid == "Q4":  # Multi learning styles
                        opts = [opt["label"] for opt in q["options"]]
                        selected = random.sample(opts, k=random.randint(1, 3))
                        row_dict[header] = ", ".join(selected)
                    elif q_type == "text":
                        if qid == "Q11":
                            row_dict[header] = random.choice(["Math", "Physics", "Chemistry", "History", "English"])
                        elif qid == "Q16":
                            row_dict[header] = random.choice(["Basketball, Debate club", "Art club", "Music band", "None", "Volunteering"])
                        elif qid in ("Q32", "Q33", "Q34"):
                            row_dict[header] = "Self growth and perseverance"
                        else:
                            row_dict[header] = ""
                    elif q.get("options"):
                        row_dict[header] = random.choice([opt["label"] for opt in q["options"]])
                    else:
                        row_dict[header] = ""
                    continue

                # Scored questions
                target_lvl = quot_levels[quot]
                # Introduce occasional small noise
                if random.random() < 0.15:
                    target_lvl = random.choice(["H", "Avg", "L"])

                if q_type == "single":
                    options = q["options"]
                    # Sort options by score ascending
                    sorted_opts = sorted(options, key=lambda o: o["score"])
                    
                    if target_lvl == "H":
                        # Pick highest scoring option(s)
                        candidate_opts = sorted_opts[-1:] if len(sorted_opts) <= 2 else sorted_opts[-2:]
                    elif target_lvl == "L":
                        # Pick lowest scoring option(s)
                        candidate_opts = sorted_opts[:1] if len(sorted_opts) <= 2 else sorted_opts[:2]
                    else:
                        # Avg: pick middle options
                        mid_idx = len(sorted_opts) // 2
                        candidate_opts = sorted_opts[max(0, mid_idx - 1): min(len(sorted_opts), mid_idx + 2)]

                    chosen_opt = random.choice(candidate_opts)
                    row_dict[header] = chosen_opt["label"]

                elif q_type == "multi":
                    if qid == "Q10":  # count_selected: "Desire to learn", "Future goals"
                        intrinsic = ["Desire to learn", "Future goals"]
                        other = ["Grades", "Parental expectations", "Peer influence"]
                        if target_lvl == "H":
                            chosen = list(intrinsic)
                            if random.random() < 0.5:
                                chosen.append(random.choice(other))
                        elif target_lvl == "L":
                            chosen = [random.choice(other)] if random.random() < 0.7 else []
                        else:
                            chosen = [random.choice(intrinsic), random.choice(other)]
                        row_dict[header] = ", ".join(chosen) if chosen else "Grades"

                    elif qid == "Q36":  # adaptive_minus_avoidance
                        adaptive = [
                            "Talking to Someone (e.g., friends, family, counselor)",
                            "Relaxation Techniques (e.g., deep breathing, meditation)",
                            "Creative Outlets through Hobbies (e.g., drawing, writing, playing music)"
                        ]
                        avoid = ["Avoidance or Distraction (e.g., ignoring the problem, procrastinating)"]
                        neutral = ["Sleeping or Taking Naps"]

                        if target_lvl == "H":
                            chosen = random.sample(adaptive, k=random.randint(2, 3))
                            if random.random() < 0.2:
                                chosen.append(random.choice(neutral))
                        elif target_lvl == "L":
                            chosen = list(avoid)
                            if random.random() < 0.5:
                                chosen.append(random.choice(neutral))
                        else:
                            chosen = [random.choice(adaptive), random.choice(neutral)]
                            if random.random() < 0.3:
                                chosen.append(random.choice(avoid))
                        row_dict[header] = ", ".join(chosen)

            rows.append(row_dict)

    df = pd.DataFrame(rows)
    df.to_excel(output_path, index=False, engine="openpyxl")
    print(f"Generated {len(df)} synthetic responses in {output_path}")
    return output_path


if __name__ == "__main__":
    generate_demo_responses()
