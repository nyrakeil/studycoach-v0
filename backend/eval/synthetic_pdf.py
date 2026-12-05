# Owner: B
"""
Deterministic synthetic PDFs for tests and benchmarks (B-003, B-012).

Generated text only, never course material (D-016). Dependency-free: writes a
minimal PDF 1.4 with Helvetica text that pypdf can extract page by page.

    make_pdf(pages=50, words_per_page=450, seed=7) -> bytes
    make_pdf_from_pages(["page 1 text", "page 2 text"]) -> bytes
"""
from __future__ import annotations

import random
import textwrap

_TOPICS = {
    "attention": "query key value softmax scaled dot product attention weights heads projection variance "
                 "saturation gradient dimension matrix sequence token context".split(),
    "training": "pretraining corpus next token prediction loss optimizer learning rate batch gradient "
                "descent cross entropy perplexity data compute parameters scaling".split(),
    "alignment": "instruction tuning supervised examples preference reward model human feedback policy "
                 "optimisation helpful harmless honest behaviour fine tuning".split(),
    "generation": "decoding greedy beam search sampling temperature nucleus top probability distribution "
                  "logits randomness diversity repetition output".split(),
    "retrieval": "retrieval augmented generation embedding vector similarity cosine chunk passage index "
                 "grounding citation hallucination context window".split(),
}
_GLUE = "the a of to in and is that for with as by this which model can be on are we it from".split()


def _sentence(rng: random.Random, topic: list[str]) -> str:
    n = rng.randint(9, 18)
    words = [rng.choice(topic) if rng.random() < 0.55 else rng.choice(_GLUE) for _ in range(n)]
    return " ".join(words).capitalize() + "."


def page_text(page_no: int, words_per_page: int, rng: random.Random) -> str:
    name = sorted(_TOPICS)[page_no % len(_TOPICS)]
    topic = _TOPICS[name]
    out = [f"Lecture notes page {page_no + 1}: {name}."]
    count = len(out[0].split())
    while count < words_per_page:
        s = _sentence(rng, topic)
        out.append(s)
        count += len(s.split())
    return " ".join(out)


def _escape(line: str) -> str:
    return line.replace("\\", "\\\\").replace("(", r"\(").replace(")", r"\)")


def make_pdf_from_pages(pages: list[str], *, font_size: int = 9) -> bytes:
    """One PDF page per string. Lines are wrapped at ~100 characters; very long pages overflow
    the visible area but stay extractable, which is all tests need."""
    objects: list[bytes] = []

    def add(obj: bytes) -> int:
        objects.append(obj)
        return len(objects)  # object number

    catalog = add(b"")   # placeholders, filled once page ids are known
    pages_id = add(b"")
    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    page_ids = []
    for text in pages:
        lines = textwrap.wrap(text, 100) or [""]
        body = [f"BT /F1 {font_size} Tf {font_size + 2} TL 40 800 Td"]
        body += [f"({_escape(l)}) '" for l in lines]
        body.append("ET")
        stream = "\n".join(body).encode("latin-1", "replace")
        content = add(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        page_ids.append(add(
            b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 %d 0 R >> >> "
            b"/Contents %d 0 R >>" % (pages_id, font, content)))
    objects[catalog - 1] = b"<< /Type /Catalog /Pages %d 0 R >>" % pages_id
    kids = b" ".join(b"%d 0 R" % p for p in page_ids)
    objects[pages_id - 1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, len(page_ids))

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + obj + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, catalog, xref)
    return bytes(out)


def make_pdf(pages: int = 50, words_per_page: int = 450, seed: int = 7) -> bytes:
    rng = random.Random(seed)
    return make_pdf_from_pages([page_text(i, words_per_page, rng) for i in range(pages)])


if __name__ == "__main__":  # python eval/synthetic_pdf.py out.pdf [pages]
    import sys
    data = make_pdf(int(sys.argv[2]) if len(sys.argv) > 2 else 50)
    with open(sys.argv[1], "wb") as f:
        f.write(data)
    print(f"wrote {len(data)} bytes")
