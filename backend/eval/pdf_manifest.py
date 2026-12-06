# Owner: B
"""
B-004: print the manifest (filename, SHA-256, pages, bytes) of the private evaluation PDFs.

    python eval/pdf_manifest.py [folder]      # default: eval/private/pdfs

Prints a markdown table for eval/datasets/README.md. Reads files only; never copies them.
"""
from __future__ import annotations

import hashlib
import pathlib
import sys

DEFAULT_DIR = pathlib.Path(__file__).resolve().parent / "private" / "pdfs"


def manifest(folder: pathlib.Path) -> list[dict]:
    import pypdf

    rows = []
    for path in sorted(folder.glob("*.pdf")):
        data = path.read_bytes()
        try:
            pages = len(pypdf.PdfReader(path).pages)
        except Exception as e:  # report, don't crash, on a broken file
            pages = f"unreadable ({type(e).__name__})"
        rows.append({"filename": path.name, "sha256": hashlib.sha256(data).hexdigest(),
                     "pages": pages, "bytes": len(data)})
    return rows


def main(argv: list[str]) -> int:
    folder = pathlib.Path(argv[1]) if len(argv) > 1 else DEFAULT_DIR
    rows = manifest(folder)
    if not rows:
        print(f"no PDFs in {folder}")
        return 1
    print("| doc_key | filename | sha256 | pages | bytes | license / source |")
    print("|---|---|---|---|---|---|")
    for r in rows:
        key = pathlib.Path(r["filename"]).stem.lower().replace(" ", "_")[:40]
        print(f"| {key} | {r['filename']} | `{r['sha256']}` | {r['pages']} | {r['bytes']} | TODO |")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
