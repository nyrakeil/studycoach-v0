# Owner: B
"""B-003/B-004 tooling: synthetic PDFs are extractable; the PDF manifest hashes files without copying them."""
import hashlib
import io

import pypdf

from eval import pdf_manifest
from eval.synthetic_pdf import make_pdf, make_pdf_from_pages


def test_synthetic_pdf_pages_and_text_are_extractable():
    data = make_pdf(pages=5, words_per_page=120, seed=1)
    reader = pypdf.PdfReader(io.BytesIO(data))
    assert len(reader.pages) == 5
    texts = [p.extract_text() for p in reader.pages]
    assert all(len(t.split()) >= 100 for t in texts)
    assert texts[2].startswith("Lecture notes page 3")
    assert make_pdf(pages=5, words_per_page=120, seed=1) == data  # deterministic


def test_synthetic_pdf_escapes_special_characters():
    reader = pypdf.PdfReader(io.BytesIO(make_pdf_from_pages(["a (b) c \ d", ""])))
    assert reader.pages[0].extract_text() == "a (b) c \ d"
    assert len(reader.pages) == 2


def test_manifest(tmp_path, capsys):
    data = make_pdf(pages=3, words_per_page=50)
    (tmp_path / "Lecture 1.pdf").write_bytes(data)
    (tmp_path / "broken.pdf").write_bytes(b"%PDF-1.4 not really")
    rows = pdf_manifest.manifest(tmp_path)
    by_name = {r["filename"]: r for r in rows}
    assert by_name["Lecture 1.pdf"]["sha256"] == hashlib.sha256(data).hexdigest()
    assert by_name["Lecture 1.pdf"]["pages"] == 3
    assert str(by_name["broken.pdf"]["pages"]).startswith("unreadable")
    assert pdf_manifest.main(["x", str(tmp_path)]) == 0
    assert "| lecture_1 | Lecture 1.pdf |" in capsys.readouterr().out
    empty = tmp_path / "empty"
    empty.mkdir()
    assert pdf_manifest.main(["x", str(empty)]) == 1
