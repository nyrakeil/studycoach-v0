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
- **Descoped for time (2026-12-06): human verification of B's datasets.** `retrieval.yaml`, `qa.yaml` and
  `assessment_grading.yaml` are Claude-drafted and not human-verified (`review_status: draft`,
  `verification: ...`). Their gold pages and grading labels are the drafter's suggestions; there is no
  double annotation or κ (S-043). Run them with `--allow-draft`; every result is labelled
  "draft, not human-verified" (JSON, `_DRAFT` file suffix, console) and must be reported with that label.
- **Label sheets (optional).** A grading dataset may list per-annotator sheets under `label_sheets:`; the
  loader merges them by id. Unused while S-043 is descoped.

## Course documents (manifest)

Generate the rows with `python eval/pdf_manifest.py` (run from `backend/`) and fill in the license column.
Rows generated 2026-12-06 (7 PDFs, 180 pages). Gold pages count physical PDF pages from 1, as pypdf and ingestion do.

| doc_key | filename | sha256 | pages | bytes | license / source |
|---|---|---|---|---|---|
| attention | attention.pdf | `bdfaa68d8984f0dc02beaca527b76f207d99b666d31d1da728ee0728182df697` | 15 | 2215244 | Vaswani et al. 2017, *Attention Is All You Need* (arXiv:1706.03762); Google permits reproducing tables and figures for scholarly work; not redistributed |
| slp3_ch2 | slp3_ch2.pdf | `f50f7fb905c01813c6b3bf688418dc60a2be8d904de604f298e43b9e27cbe931` | 36 | 825830 | Jurafsky & Martin, *Speech and Language Processing* 3rd ed. draft (Aug 19, 2026), © the authors, all rights reserved; private evaluation copy, not redistributed: ch. 2 Words and Tokens |
| slp3_ch3 | slp3_ch3.pdf | `4c49ef5fd5ee99cd4e01d8c755662756daf701bbe3db4da5abf693a64485e60f` | 26 | 221933 | Jurafsky & Martin, *Speech and Language Processing* 3rd ed. draft (Aug 19, 2026), © the authors, all rights reserved; private evaluation copy, not redistributed: ch. 3 N-gram Language Models |
| slp3_ch5 | slp3_ch5.pdf | `6798e04e407798ab1256fd34bfaca2da5227b3b723ec3f32d7820f425f573068` | 27 | 1325956 | Jurafsky & Martin, *Speech and Language Processing* 3rd ed. draft (Aug 19, 2026), © the authors, all rights reserved; private evaluation copy, not redistributed: ch. 5 Embeddings |
| slp3_ch7 | slp3_ch7.pdf | `da163c809e49c3dc1ac5acd6447cb76ef9ff1a75b52617656ce509812a8e6b6b` | 34 | 1273942 | Jurafsky & Martin, *Speech and Language Processing* 3rd ed. draft (Aug 19, 2026), © the authors, all rights reserved; private evaluation copy, not redistributed: ch. 7 Transformers and Pretraining |
| slp3_ch8 | slp3_ch8.pdf | `802ca6462e52530a766ef0c83c1d1d950d8c13c7e508a5d200436a574648e112` | 17 | 694317 | Jurafsky & Martin, *Speech and Language Processing* 3rd ed. draft (Aug 19, 2026), © the authors, all rights reserved; private evaluation copy, not redistributed: ch. 8 Post-training |
| slp3_ch11 | slp3_ch11.pdf | `c7d23a1ebda397cfe1135195b686d6c81a2cdae9c9c9e623487c715befbd7054` | 25 | 569080 | Jurafsky & Martin, *Speech and Language Processing* 3rd ed. draft (Aug 19, 2026), © the authors, all rights reserved; private evaluation copy, not redistributed: ch. 11 Information Retrieval and RAG |

## Files

| File | Owner | Contents | Status |
|---|---|---|---|
| `retrieval.template.yaml` | B | Format for retrieval questions with gold document and pages | Template |
| `qa.template.yaml` | B | Format for grounded-QA items (in-scope flag, reference answer) | Template |
| `grading.template.yaml` | B | Format for grading items (rubric, answer, independent A/B labels, adjudicated gold) | Template |
| `retrieval.yaml` | B | 30 questions → gold pages (B-004, S-042); 11 dev / 19 test | **Draft, not human-verified** (review descoped for time) |
| `qa.yaml` | B | 30 grounded-QA questions (8 out of scope) with reference answers and suggested gold pages (S-042); 11 dev / 19 test | **Draft, not human-verified** (review descoped for time) |
| `assessment_grading.yaml` | B | 30 AI-drafted student-style answers over 15 questions (S-042); 10 dev / 20 test; labels = drafter's intended categories (`draft-ai`, 10/10/10) | **Draft, not human-verified** |
