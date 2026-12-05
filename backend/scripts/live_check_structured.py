"""
M4: bounded live check of structured outputs (output_config.format) on the real API.

Makes exactly two logical calls through the production code path:
  1. diagnosis.diagnose  (DiagnosisLLMOut schema)
  2. explain.explain     (ExplanationLLMOut schema, citations validated)
Each logical call may use one repair turn; the SDK may retry 429/5xx up to 2 times.

Inputs are SYNTHETIC (two invented course-material snippets, one invented student
answer): no course PDFs, no student data. The API key is read from backend/.env by
the app's own settings and is never printed. Output: model, stop_reason, latency,
token usage and validation results, as JSON on stdout.

Usage (from backend/):  python scripts/live_check_structured.py --live
"""
from __future__ import annotations

import json
import logging
import os
import pathlib
import re
import sys
import time
import uuid

BACKEND = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
os.environ.setdefault("DATABASE_URL", "postgresql://placeholder:placeholder@127.0.0.1:1/placeholder")

LOG_RE = re.compile(r"llm task=(\S+) model=(\S+) attempt=(\d+) stop_reason=(\S+) input_tokens=(\S+) "
                    r"output_tokens=(\S+) ms=(\d+)")


class Capture(logging.Handler):
    def __init__(self):
        super().__init__()
        self.calls, self.warnings = [], []

    def emit(self, record):
        msg = record.getMessage()
        m = LOG_RE.search(msg)
        if m:
            task, model, attempt, stop, it, ot, ms = m.groups()
            self.calls.append({"task": task, "model": model, "attempt": int(attempt), "stop_reason": stop,
                               "input_tokens": int(it) if it.isdigit() else None,
                               "output_tokens": int(ot) if ot.isdigit() else None, "latency_ms": int(ms)})
        elif record.levelno >= logging.WARNING:
            self.warnings.append(msg[:200])


def main() -> int:
    if "--live" not in sys.argv:
        print("refusing: pass --live to call the real API", file=sys.stderr)
        return 2

    from app.contracts.diagnosis import DiagnosisResult
    from app.contracts.orchestration import Intervention
    from app.contracts.retrieval import CitationReport, RetrievalResult, RetrievedChunk
    from app.intelligence import diagnosis, explain
    from app.llm.models import build_request_params, resolve_model

    cap = Capture()
    for name in ("app.llm.client",):
        lg = logging.getLogger(name)
        lg.setLevel(logging.INFO)
        lg.addHandler(cap)

    doc = uuid.uuid4()
    c1, c2 = uuid.uuid4(), uuid.uuid4()
    retrieval = RetrievalResult(sufficient=True, reason="ok", top_score=0.8, chunks=[
        RetrievedChunk(chunk_id=c1, document_id=doc, filename="synthetic-notes.pdf", page_start=4, page_end=4,
                       score=0.8, text="Scaled dot-product attention divides QK^T by sqrt(d_k). Without the "
                       "scaling, dot products grow in variance with d_k, pushing softmax into regions with "
                       "extremely small gradients. The scaling is about numerical stability, not speed."),
        RetrievedChunk(chunk_id=c2, document_id=doc, filename="synthetic-notes.pdf", page_start=5, page_end=5,
                       score=0.7, text="Multi-head attention runs several attention functions in parallel on "
                       "projected queries, keys and values and concatenates the results."),
    ])
    question = "Why is the dot product divided by sqrt(d_k) in scaled dot-product attention?"
    answer = "To make attention faster to compute, because smaller numbers are cheaper."

    model = resolve_model()
    params = build_request_params(model, json_schema={"type": "object"})
    sent = sorted((params.get("extra_body") or {}).get("output_config", {}).keys())

    out: dict = {"model_configured": model, "output_config_keys_sent": sent, "results": {}}
    t0 = time.perf_counter()
    try:
        d = diagnosis.diagnose(None, course_id="llm", question=question, student_answer=answer, retrieval=retrieval)
        out["results"]["diagnosis"] = {"ok": True, "status": d.status, "misconception_id": d.misconception_id,
                                       "confidence": d.confidence, "evidence_valid": len(d.evidence_chunk_ids),
                                       "rationale_chars": len(d.rationale)}
    except Exception as e:  # recorded, not hidden
        d = DiagnosisResult(status="unclassified", confidence=0.0, rationale="", evidence_chunk_ids=[])
        out["results"]["diagnosis"] = {"ok": False, "error": type(e).__name__, "kind": getattr(e, "kind", None)}

    def validator(cites, r):
        allowed = {x.chunk_id for x in r.chunks}
        valid = [x for x in cites if x.chunk_id in allowed]
        invalid = [x for x in cites if x.chunk_id not in allowed]
        status = "grounded" if valid and not invalid else ("partially_grounded" if valid else "ungrounded")
        return CitationReport(status=status, valid=valid, invalid=invalid)

    try:
        exp, grounding = explain.explain(
            question=question, student_answer=answer,
            intervention=Intervention(type="targeted_contrast", reason="live check", target_concept_id="llm.sdpa"),
            diagnosis=d, retrieval=retrieval, validate_citations=validator)
        out["results"]["explanation"] = {"ok": True, "grounding": grounding, "citations_valid": len(exp.citations),
                                         "text_chars": len(exp.text)}
    except Exception as e:
        out["results"]["explanation"] = {"ok": False, "error": type(e).__name__, "kind": getattr(e, "kind", None)}

    out["wall_s"] = round(time.perf_counter() - t0, 2)
    out["api_calls"] = cap.calls
    out["warnings"] = cap.warnings
    out["totals"] = {"requests_logged": len(cap.calls),
                     "input_tokens": sum(c["input_tokens"] or 0 for c in cap.calls),
                     "output_tokens": sum(c["output_tokens"] or 0 for c in cap.calls)}
    print(json.dumps(out, indent=2))
    return 0 if all(r.get("ok") for r in out["results"].values()) else 1


if __name__ == "__main__":
    sys.exit(main())
