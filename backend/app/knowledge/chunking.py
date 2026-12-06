# Owner: B
"""
Page-aware chunking (B-012; BLUEPRINT §8.5, D-033).

Input: the text of each page of ONE document. Output: overlapping chunks that keep
page_start/page_end, so citations can point at pages. Chunks never cross a document.

Size: bge-small-en-v1.5 embeds at most 512 tokens and silently truncates the rest, so
chunks target ~400 tokens with a hard cap of ~480 and ~80 tokens of overlap (D-033;
the blueprint's 500-800 would lose text). Token counts are estimated from words
(~1.3 tokens per English word); the embedding model's own tokenizer is not needed here.
A chunk prefers to end at a sentence boundary in the last part of its window.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

TOKENS_PER_WORD = 1.3
TARGET_TOKENS = 400
MAX_TOKENS = 480
OVERLAP_TOKENS = 80

_WS = re.compile(r"\s+")
_HYPHEN_BREAK = re.compile(r"(\w)-\n(\w)")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")  # incl. NUL, which Postgres text rejects
_SENTENCE_END = re.compile(r"[.!?:;][\"')\]]*$")


@dataclass(frozen=True)
class Chunk:
    chunk_index: int
    page_start: int  # 1-based, inclusive
    page_end: int
    content: str
    token_count: int


def normalize_page_text(text: str) -> str:
    """Clean pypdf output: join hyphenated line breaks, drop control chars, collapse whitespace."""
    text = _HYPHEN_BREAK.sub(r"\1\2", text or "")
    text = _CONTROL.sub(" ", text)
    return _WS.sub(" ", text).strip()


def estimate_tokens(text_or_words) -> int:
    n = len(text_or_words.split()) if isinstance(text_or_words, str) else len(text_or_words)
    return math.ceil(n * TOKENS_PER_WORD)


def chunk_pages(pages: list[str], *, target_tokens: int = TARGET_TOKENS, max_tokens: int = MAX_TOKENS,
                overlap_tokens: int = OVERLAP_TOKENS) -> list[Chunk]:
    """pages[i] is the (raw or normalized) text of page i+1. Empty pages are skipped but keep numbering."""
    if not (0 <= overlap_tokens < target_tokens <= max_tokens):
        raise ValueError("need 0 <= overlap < target <= max")
    words: list[str] = []
    page_of: list[int] = []
    for page_no, text in enumerate(pages, start=1):
        for w in normalize_page_text(text).split():
            words.append(w)
            page_of.append(page_no)
    if not words:
        return []

    target_w = max(1, int(target_tokens / TOKENS_PER_WORD))
    max_w = max(target_w, int(max_tokens / TOKENS_PER_WORD))
    overlap_w = int(overlap_tokens / TOKENS_PER_WORD)

    chunks: list[Chunk] = []
    start = 0
    n = len(words)
    while start < n:
        end = min(n, start + target_w)
        if end < n:
            # extend up to max_w to finish the sentence; otherwise look back for a sentence end
            ext = next((j + 1 for j in range(end - 1, min(n, start + max_w))
                        if _SENTENCE_END.search(words[j])), None)
            if ext is None:
                floor = start + max(1, int(target_w * 0.75))
                ext = next((j + 1 for j in range(end - 1, floor - 1, -1)
                            if _SENTENCE_END.search(words[j])), end)
            end = ext
        piece = words[start:end]
        chunks.append(Chunk(chunk_index=len(chunks), page_start=page_of[start], page_end=page_of[end - 1],
                            content=" ".join(piece), token_count=estimate_tokens(piece)))
        if end >= n:
            break
        start = max(start + 1, end - overlap_w)
    return chunks
