# Evaluation datasets

Owner: B for `retrieval*`, `qa*` and `assessment*` files; A for `diagnosis*`, `recurrence*` and `policy*` files
(TEAM_WORKSPACE §2). Method: BLUEPRINT §11.

## Rules

- **Held-out split.** Every item has `split: dev | test`. Thresholds, prompts and few-shot examples are
  tuned on `dev` only, and only `test` is reported.
- **Human gold labels.** If an AI drafted questions or labels, say so in AI_USAGE_LOG and say how a human
  checked them. Double annotation and Cohen's κ for categorical labels follow S-043.
- **No course material in git (D-016).** PDFs stay in `eval/private/pdfs/` (gitignored). This file lists
  only their filenames and SHA-256 hashes, so a run can be reproduced with the same files.
- **Simulated learners are labelled as simulations** wherever results are shown.

## Course documents (manifest)

Generate the rows with `python eval/pdf_manifest.py` (run from `backend/`) and fill in the license column.

| doc_key | filename | sha256 | pages | bytes | license / source |
|---|---|---|---|---|---|
| _(none yet: waiting for the course PDFs, TASK_BOARD B-004)_ | | | | | |

## Files

| File | Owner | Contents | Status |
|---|---|---|---|
| `retrieval.template.yaml` | B | Format for retrieval questions with gold document and pages | Template |
| `qa.template.yaml` | B | Format for grounded-QA items (in-scope flag, reference answer) | Template |
| `grading.template.yaml` | B | Format for grading items (rubric, answer, independent A/B labels, adjudicated gold) | Template |
| `retrieval.yaml` | B | ~30 questions → gold pages (B-004, S-042) | Waiting for PDFs |
| `qa.yaml` | B | ~30 grounded-QA questions (~8 out of scope) with reference answers (S-042) | Waiting for PDFs |
| `assessment_grading.yaml` | B | ~30 student-style answers with human grades (S-042) | Backlog |
