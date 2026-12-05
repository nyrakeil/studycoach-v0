# Owner: B
"""B-012: page-aware chunking."""
import pytest

from app.knowledge.chunking import (
    MAX_TOKENS, chunk_pages, estimate_tokens, normalize_page_text,
)


def words(n, prefix="w", sentence_every=0):
    out = []
    for i in range(n):
        w = f"{prefix}{i}"
        if sentence_every and (i + 1) % sentence_every == 0:
            w += "."
        out.append(w)
    return " ".join(out)


def test_normalize_cleans_pdf_artifacts():
    assert normalize_page_text("atten-\ntion  is\n\nall\x00 you\tneed\x07") == "attention is all you need"
    assert normalize_page_text("") == "" and normalize_page_text(None) == ""


def test_empty_document_gives_no_chunks():
    assert chunk_pages([]) == [] and chunk_pages(["", "   ", "\x00"]) == []


def test_short_document_is_one_chunk_with_pages():
    c = chunk_pages(["Hello world.", "", "Third page text."])
    assert len(c) == 1
    assert (c[0].page_start, c[0].page_end, c[0].chunk_index) == (1, 3, 0)
    assert c[0].content == "Hello world. Third page text."


def test_chunks_respect_token_cap_and_overlap_and_cover_everything():
    pages = [words(300, f"p{p}_", sentence_every=12) for p in range(6)]
    chunks = chunk_pages(pages)
    assert len(chunks) > 3
    assert all(c.token_count <= MAX_TOKENS for c in chunks)
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))
    # overlap: each chunk starts with words that ended the previous one
    for a, b in zip(chunks, chunks[1:]):
        assert b.content.split()[0] in a.content.split()
        assert a.page_start <= b.page_start
    # coverage: every word appears in some chunk
    all_words = set(" ".join(pages).split())
    covered = set(" ".join(c.content for c in chunks).split())
    assert all_words == covered
    # page ranges are consistent with content
    for c in chunks:
        first, last = c.content.split()[0], c.content.split()[-1]
        assert first.startswith(f"p{c.page_start - 1}_") and last.startswith(f"p{c.page_end - 1}_")


def test_prefers_sentence_boundaries():
    chunks = chunk_pages([words(2000, sentence_every=20)])
    assert all(c.content.endswith(".") for c in chunks[:-1])


def test_no_sentence_boundaries_still_terminates():
    chunks = chunk_pages([words(5000)])
    assert all(c.token_count <= MAX_TOKENS for c in chunks)
    assert chunks[-1].content.endswith("w4999")


def test_page_boundaries_tracked_across_chunks():
    pages = ["Alpha sentence one. " * 50, "Beta sentence two. " * 50]
    chunks = chunk_pages(pages, target_tokens=60, max_tokens=80, overlap_tokens=10)
    assert chunks[0].page_start == 1 and chunks[-1].page_end == 2
    assert any(c.page_start == 1 and c.page_end == 2 for c in chunks)  # a chunk spanning the boundary


def test_invalid_parameters():
    with pytest.raises(ValueError):
        chunk_pages(["x"], target_tokens=100, max_tokens=50)
    with pytest.raises(ValueError):
        chunk_pages(["x"], target_tokens=100, overlap_tokens=100)


def test_estimate_tokens():
    assert estimate_tokens("a b c d e f g h i j") == 13
    assert estimate_tokens(["a"] * 10) == 13
