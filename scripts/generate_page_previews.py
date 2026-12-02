"""Generates standalone HTML preview files for all three pages:
1. Assessment (Consent, Questions, and Result stages)
2. Scoring & Mapping
3. Model Info
"""
import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ARTIFACTS_DIR = PROJECT_ROOT / "artifacts"
PREVIEWS_DIR = PROJECT_ROOT / "previews"
PREVIEWS_DIR.mkdir(parents=True, exist_ok=True)

# Read artifacts
with open(ARTIFACTS_DIR / "metrics.json", "r", encoding="utf-8") as f:
    metrics = json.load(f)
with open(ARTIFACTS_DIR / "data_report.json", "r", encoding="utf-8") as f:
    data_report = json.load(f)
with open(ARTIFACTS_DIR / "distributions.json", "r", encoding="utf-8") as f:
    distributions = json.load(f)
with open(ARTIFACTS_DIR / "norms.json", "r", encoding="utf-8") as f:
    norms = json.load(f)
with open(ARTIFACTS_DIR / "meta.json", "r", encoding="utf-8") as f:
    meta = json.load(f)
with open(ARTIFACTS_DIR / "feature_importance.json", "r", encoding="utf-8") as f:
    feature_importance = json.load(f)
with open(PROJECT_ROOT / "config" / "questions.json", "r", encoding="utf-8") as f:
    questions_data = json.load(f)
with open(PROJECT_ROOT / "config" / "profiles.json", "r", encoding="utf-8") as f:
    profiles_data = json.load(f)


def build_assessment_preview():
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>Assessment Page Preview - Psychometric Profiling</title>
  <style>
    body {{ font-family: ui-sans-serif, system-ui, -apple-system, sans-serif; background: #f8fafc; color: #1e293b; margin: 0; padding: 0; }}
    .header {{ background: #ffffff; border-bottom: 1px solid #e2e8f0; padding: 16px 32px; display: flex; justify-content: space-between; align-items: center; }}
    .logo {{ font-weight: 800; font-size: 18px; color: #4f46e5; display: flex; align-items: center; gap: 8px; }}
    .nav-tabs {{ display: flex; gap: 8px; }}
    .tab {{ padding: 8px 16px; border-radius: 6px; font-size: 14px; font-weight: 600; text-decoration: none; }}
    .tab.active {{ background: #eef2ff; color: #4338ca; }}
    .tab.inactive {{ color: #64748b; }}
    .container {{ max-width: 896px; margin: 32px auto; padding: 0 16px; }}
    .card {{ background: #ffffff; border-radius: 12px; border: 1px solid #e2e8f0; padding: 32px; margin-bottom: 24px; box-shadow: 0 1px 3px rgba(0,0,0,0.05); }}
    .badge {{ display: inline-block; padding: 4px 10px; border-radius: 9999px; font-size: 12px; font-weight: 700; background: #eef2ff; color: #4338ca; text-transform: uppercase; }}
    .title {{ font-size: 28px; font-weight: 800; margin: 12px 0 6px 0; }}
    .subtitle {{ font-size: 14px; color: #64748b; line-height: 1.6; margin-bottom: 20px; }}
    .quotient-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-top: 16px; }}
    .quotient-card {{ background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 16px; }}
    .bar-track {{ background: #e2e8f0; height: 12px; border-radius: 9999px; position: relative; margin: 10px 0; }}
    .bar-fill {{ background: #4f46e5; height: 12px; border-radius: 9999px; }}
    .bar-marker {{ position: absolute; top: 0; bottom: 0; width: 3px; background: #0f172a; }}
    .rec-box {{ background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 16px; margin-bottom: 12px; }}
    .disclaimer {{ background: #f1f5f9; border-radius: 8px; padding: 16px; font-size: 12px; color: #64748b; line-height: 1.5; }}
  </style>
</head>
<body>
  <div class="header">
    <div class="logo"><span>PQ</span> Psychometric Profiling</div>
    <div class="nav-tabs">
      <span class="tab active">Assessment</span>
      <span class="tab inactive">Scoring & Mapping</span>
      <span class="tab inactive">Model Info</span>
    </div>
  </div>

  <div class="container">
    <div class="card">
      <span class="badge">Assessment Result & Archetype</span>
      <h1 class="title">All-Round Thriver</h1>
      <div style="font-weight: 600; color: #1f9d7a; margin-bottom: 16px;">Flourishing / Holistic High</div>
      <p style="font-size: 14px; color: #475569; line-height: 1.6;">
        Strong across all four quotients with balanced capability in thinking, emotions, relationships, and resilience.
      </p>

      <div style="margin-top: 24px; padding-top: 24px; border-top: 1px solid #f1f5f9;">
        <h3 style="font-size: 16px; font-weight: 700; margin-bottom: 12px;">Your Four Quotients</h3>
        <div class="quotient-grid">
          <div class="quotient-card">
            <div style="display:flex; justify-content:space-between; font-weight:700;">
              <span>IQ / CQ Quotient</span>
              <span style="color:#4f46e5;">78.5 (Tier: H)</span>
            </div>
            <div class="bar-track">
              <div class="bar-fill" style="width: 78.5%;"></div>
              <div class="bar-marker" style="left: 65.4%;" title="Norm Mean"></div>
            </div>
            <div style="font-size: 11px; color:#64748b;">z = +1.15 | Ref Mean: 65.4 | Strong cognitive self-regulation</div>
          </div>

          <div class="quotient-card">
            <div style="display:flex; justify-content:space-between; font-weight:700;">
              <span>EQ Quotient</span>
              <span style="color:#4f46e5;">75.0 (Tier: H)</span>
            </div>
            <div class="bar-track">
              <div class="bar-fill" style="width: 75%;"></div>
              <div class="bar-marker" style="left: 62.1%;" title="Norm Mean"></div>
            </div>
            <div style="font-size: 11px; color:#64748b;">z = +1.08 | Ref Mean: 62.1 | High emotional awareness</div>
          </div>

          <div class="quotient-card">
            <div style="display:flex; justify-content:space-between; font-weight:700;">
              <span>SQ Quotient</span>
              <span style="color:#4f46e5;">82.0 (Tier: H)</span>
            </div>
            <div class="bar-track">
              <div class="bar-fill" style="width: 82%;"></div>
              <div class="bar-marker" style="left: 68.0%;" title="Norm Mean"></div>
            </div>
            <div style="font-size: 11px; color:#64748b;">z = +1.22 | Ref Mean: 68.0 | Strong social connections</div>
          </div>

          <div class="quotient-card">
            <div style="display:flex; justify-content:space-between; font-weight:700;">
              <span>AQ Quotient</span>
              <span style="color:#4f46e5;">80.0 (Tier: H)</span>
            </div>
            <div class="bar-track">
              <div class="bar-fill" style="width: 80%;"></div>
              <div class="bar-marker" style="left: 64.2%;" title="Norm Mean"></div>
            </div>
            <div style="font-size: 11px; color:#64748b;">z = +1.18 | Ref Mean: 64.2 | High resilience & perseverance</div>
          </div>
        </div>
      </div>

      <div style="margin-top: 24px; padding-top: 24px; border-top: 1px solid #f1f5f9;">
        <h3 style="font-size: 16px; font-weight: 700; margin-bottom: 12px;">Sustainability Recommendations</h3>
        <div class="rec-box">
          <div style="font-weight: 700; font-size: 14px; margin-bottom: 4px;">Keep your balance</div>
          <div style="font-size: 12px; color: #475569;">Protect time for rest, hobbies and friends so strong performance stays sustainable.</div>
        </div>
        <div class="rec-box">
          <div style="font-weight: 700; font-size: 14px; margin-bottom: 4px;">Support others</div>
          <div style="font-size: 12px; color: #475569;">Offer to mentor or study with a classmate. Explaining ideas strengthens your own understanding.</div>
        </div>
      </div>
    </div>

    <div class="disclaimer">
      <strong>Disclaimer:</strong> This tool is a screening and guidance aid for learning and wellbeing. It is not a clinical or diagnostic test, and its results describe current patterns, not fixed traits.
    </div>
  </div>
</body>
</html>"""
    path = PREVIEWS_DIR / "assessment_result_preview.html"
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    return path


def build_scoring_preview():
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>Scoring & Mapping Preview - Psychometric Profiling</title>
  <style>
    body {{ font-family: ui-sans-serif, system-ui, -apple-system, sans-serif; background: #f8fafc; color: #1e293b; margin: 0; padding: 0; }}
    .header {{ background: #ffffff; border-bottom: 1px solid #e2e8f0; padding: 16px 32px; display: flex; justify-content: space-between; align-items: center; }}
    .logo {{ font-weight: 800; font-size: 18px; color: #4f46e5; }}
    .nav-tabs {{ display: flex; gap: 8px; }}
    .tab {{ padding: 8px 16px; border-radius: 6px; font-size: 14px; font-weight: 600; text-decoration: none; }}
    .tab.active {{ background: #eef2ff; color: #4338ca; }}
    .tab.inactive {{ color: #64748b; }}
    .container {{ max-width: 1080px; margin: 32px auto; padding: 0 16px; }}
    .card {{ background: #ffffff; border-radius: 12px; border: 1px solid #e2e8f0; padding: 24px; margin-bottom: 24px; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 12px; margin-top: 12px; }}
    th, td {{ padding: 8px 12px; border: 1px solid #e2e8f0; text-align: left; }}
    th {{ background: #f1f5f9; font-weight: 700; color: #334155; }}
    .code {{ font-family: monospace; color: #4338ca; background: #f8fafc; padding: 2px 6px; border-radius: 4px; }}
  </style>
</head>
<body>
  <div class="header">
    <div class="logo">Psychometric Profiling</div>
    <div class="nav-tabs">
      <span class="tab inactive">Assessment</span>
      <span class="tab active">Scoring & Mapping</span>
      <span class="tab inactive">Model Info</span>
    </div>
  </div>

  <div class="container">
    <div class="card">
      <h2 style="font-size: 22px; font-weight: 800; margin-top: 0;">1. Scoring & Mapping Methodology</h2>
      <p style="font-size: 13px; color: #64748b;">
        Answers are mapped to calibrated numbers, normalized to [0, 1], and averaged across four dimensions to produce quotient scores (0 to 100).
      </p>

      <h3 style="font-size: 16px; font-weight: 700; margin-top: 24px;">Reference Sample Population Norms</h3>
      <table>
        <tr>
          <th>Quotient Dimension</th>
          <th>Items Count</th>
          <th>Reference Sample Mean</th>
          <th>Population SD (ddof=0)</th>
        </tr>
        <tr><td><strong>IQ / CQ</strong> (Cognitive & Study)</td><td>6 items</td><td class="code">{norms['IQ']['mean']}</td><td class="code">{norms['IQ']['sd']}</td></tr>
        <tr><td><strong>EQ</strong> (Emotional Regulation)</td><td>5 items</td><td class="code">{norms['EQ']['mean']}</td><td class="code">{norms['EQ']['sd']}</td></tr>
        <tr><td><strong>SQ</strong> (Social & Family Support)</td><td>9 items</td><td class="code">{norms['SQ']['mean']}</td><td class="code">{norms['SQ']['sd']}</td></tr>
        <tr><td><strong>AQ</strong> (Adversity & Resilience)</td><td>4 items</td><td class="code">{norms['AQ']['mean']}</td><td class="code">{norms['AQ']['sd']}</td></tr>
      </table>

      <h3 style="font-size: 16px; font-weight: 700; margin-top: 24px;">Profile Prototypes (Z-Score Coordinates)</h3>
      <table>
        <tr><th>ID</th><th>Profile Name</th><th>IQ Proto</th><th>EQ Proto</th><th>SQ Proto</th><th>AQ Proto</th></tr>
        {''.join(f"<tr><td>{p['id']}</td><td><strong>{p['name']}</strong></td><td>{p['prototype']['IQ']}</td><td>{p['prototype']['EQ']}</td><td>{p['prototype']['SQ']}</td><td>{p['prototype']['AQ']}</td></tr>" for p in profiles_data['profiles'])}
      </table>
    </div>
  </div>
</body>
</html>"""
    path = PREVIEWS_DIR / "scoring_preview.html"
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    return path


def build_model_preview():
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>Model Info Preview - Psychometric Profiling</title>
  <style>
    body {{ font-family: ui-sans-serif, system-ui, -apple-system, sans-serif; background: #f8fafc; color: #1e293b; margin: 0; padding: 0; }}
    .header {{ background: #ffffff; border-bottom: 1px solid #e2e8f0; padding: 16px 32px; display: flex; justify-content: space-between; align-items: center; }}
    .logo {{ font-weight: 800; font-size: 18px; color: #4f46e5; }}
    .nav-tabs {{ display: flex; gap: 8px; }}
    .tab {{ padding: 8px 16px; border-radius: 6px; font-size: 14px; font-weight: 600; text-decoration: none; }}
    .tab.active {{ background: #eef2ff; color: #4338ca; }}
    .tab.inactive {{ color: #64748b; }}
    .container {{ max-width: 1080px; margin: 32px auto; padding: 0 16px; }}
    .banner {{ background: #fef3c7; border: 2px solid #f59e0b; border-radius: 8px; padding: 16px; margin-bottom: 24px; font-size: 13px; color: #78350f; }}
    .grid-cards {{ display: grid; grid-template-columns: repeat(6, 1fr); gap: 12px; margin-bottom: 24px; }}
    .stat-card {{ background: #ffffff; border: 1px solid #e2e8f0; border-radius: 8px; padding: 16px; }}
    .stat-val {{ font-size: 22px; font-weight: 800; color: #0f172a; margin-top: 4px; }}
    .stat-lbl {{ font-size: 11px; text-transform: uppercase; color: #64748b; font-weight: 600; }}
    .card {{ background: #ffffff; border-radius: 12px; border: 1px solid #e2e8f0; padding: 24px; margin-bottom: 24px; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 12px; }}
    th, td {{ padding: 8px 12px; border: 1px solid #e2e8f0; text-align: left; }}
    th {{ background: #f1f5f9; }}
  </style>
</head>
<body>
  <div class="header">
    <div class="logo">Psychometric Profiling</div>
    <div class="nav-tabs">
      <span class="tab inactive">Assessment</span>
      <span class="tab inactive">Scoring & Mapping</span>
      <span class="tab active">Model Info</span>
    </div>
  </div>

  <div class="container">
    <div class="banner">
      <strong>⚠️ Demo Data Model:</strong> This TabNet model was trained on synthetic benchmark data.
    </div>

    <div class="grid-cards">
      <div class="stat-card"><div class="stat-lbl">Rows Used</div><div class="stat-val">{data_report.get('rows_used', 210)}</div></div>
      <div class="stat-card"><div class="stat-lbl">Features</div><div class="stat-val">24</div></div>
      <div class="stat-card"><div class="stat-lbl">Classes</div><div class="stat-val">7 of 7</div></div>
      <div class="stat-card"><div class="stat-lbl">Test Accuracy</div><div class="stat-val" style="color:#4f46e5;">{round(metrics['accuracy']*100, 1)}%</div></div>
      <div class="stat-card"><div class="stat-lbl">Macro F1</div><div class="stat-val">{metrics['macro_f1']}</div></div>
      <div class="stat-card"><div class="stat-lbl">Val Accuracy</div><div class="stat-val">{round(metrics['val_accuracy']*100, 1)}%</div></div>
    </div>

    <div class="card">
      <h3 style="font-size: 16px; font-weight: 700; margin-top: 0;">Per-Class Evaluation Breakdown</h3>
      <table>
        <tr><th>Profile ID & Name</th><th>Precision</th><th>Recall</th><th>F1-Score</th><th>Support</th></tr>
        {''.join(f"<tr><td><strong>{pc['profile_id']}. {pc['name']}</strong></td><td>{pc['precision']}</td><td>{pc['recall']}</td><td><strong>{pc['f1']}</strong></td><td>{pc['support']}</td></tr>" for pc in metrics['per_class'])}
      </table>
    </div>
  </div>
</body>
</html>"""
    path = PREVIEWS_DIR / "model_info_preview.html"
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    return path


if __name__ == "__main__":
    p1 = build_assessment_preview()
    p2 = build_scoring_preview()
    p3 = build_model_preview()
    print("Generated previews:")
    print(" -", p1)
    print(" -", p2)
    print(" -", p3)
