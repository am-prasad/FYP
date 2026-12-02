# Data Directory

Place your Google Form exported Excel file here named `responses.xlsx`.

## Expected Format
- Format: Excel workbook (`.xlsx`), read from the first sheet.
- Headers: Row 1 must contain question headers matching the survey questions.
- Rows: One row per student response.
- Columns like `Timestamp` or `Email Address` are ignored and never read into artifacts.
- Synthetic demo data can be generated via `python scripts/make_demo_xlsx.py` which writes `data/demo_responses.xlsx`.

