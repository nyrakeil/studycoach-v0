# Private evaluation material (gitignored)

Everything in this folder except this README is ignored by git (`.gitignore`, D-016). The repository is
public, so course PDFs and anything derived from them verbatim stay here, on the developer's machine.

```
backend/eval/private/
  pdfs/            course PDFs used for retrieval / QA evaluation and demos (B-004)
  notes/           optional: scratch notes, raw annotations before adjudication
```

1. Put the PDFs in `pdfs/`. Check the license or terms of each one first (who published it, whether
   redistribution is allowed). Even when it is allowed, the PDFs are **not** committed.
2. Run `python eval/pdf_manifest.py` from `backend/`. It prints filename, SHA-256 and page count for each
   PDF. Paste the rows into `eval/datasets/README.md` (filenames and hashes only).
3. Write retrieval questions in `eval/datasets/retrieval.yaml` from `retrieval.template.yaml`. Gold pages
   must be read off the PDF by a human, never guessed from text extraction.
