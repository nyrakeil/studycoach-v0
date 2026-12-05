# Owner: B (P), A (S)
"""
Evaluation harness (S-040; BLUEPRINT §11). One command, one results file per config:

    python -m eval.harness --dataset eval/datasets/retrieval.yaml --configs C1,C2 --split test \
        --user-id <eval account uuid> --live

Rules enforced here:
- `--split test` refuses a dataset whose review_status is draft (use --allow-draft only for dry runs;
  the result is then marked draft and must not be reported).
- Without `--live` no LLM is called: runners that need one are skipped and say so. Live calls are
  for explicit evaluation only (CLAUDE.md); token usage is captured from the shared LLM service log.
- Results are written by the harness only (eval/results/), with the git commit, model, dataset
  SHA-256, config flags, n, bootstrap 95% CIs, failure rate, latency and token usage.
- Config/dataset pairs without a registered runner are written as status "not_available", never
  estimated (A's runners for diagnosis, recurrence, policy and orchestrated QA plug in via
  eval.runners.register_runner).
"""
from __future__ import annotations

import argparse
import json
import logging
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from uuid import UUID

from eval import runners
from eval.configs import EvalConfig, parse_configs
from eval.datasets import Dataset, DatasetError, load

RESULTS_DIR = Path(__file__).parent / "results"
NEEDS_LLM = {"grading", "qa"}
NEEDS_DB = {"retrieval", "qa"}


class TokenCounter(logging.Handler):
    """Sums input/output tokens from the shared LLM service's per-call log line (no change to A's code)."""

    def __init__(self):
        super().__init__(level=logging.INFO)
        self.calls = self.input_tokens = self.output_tokens = 0

    def emit(self, record: logging.LogRecord) -> None:
        if not str(record.msg).startswith("claude call model="):
            return
        self.calls += 1
        args = record.args if isinstance(record.args, tuple) else ()
        if len(args) >= 4:
            self.input_tokens += int(args[2] or 0)
            self.output_tokens += int(args[3] or 0)

    def as_dict(self) -> dict:
        return {"llm_calls": self.calls, "input_tokens": self.input_tokens, "output_tokens": self.output_tokens}


def git_commit() -> Optional[str]:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, timeout=10,
                              cwd=Path(__file__).parent).stdout.strip() or None
    except Exception:
        return None


def model_id() -> str:
    from app.learning.ports import model_id as mid
    return mid()


def run_one(ds: Dataset, cfg: EvalConfig, split: str, ctx: runners.RunContext, *, live: bool,
            allow_draft: bool) -> dict[str, Any]:
    items = ds.split(split)
    base: dict[str, Any] = {
        "dataset": ds.kind, "dataset_path": Path(ds.path).name, "dataset_sha256": ds.sha256,
        "review_status": ds.review_status, "split": split, "config": cfg.as_dict(), "n_items": len(items),
        "git_commit": git_commit(), "model": model_id(),
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "draft": ds.review_status != "reviewed",
    }
    runner = runners.get_runner(ds.kind, cfg.name)
    if runner is None:
        return {**base, "status": "not_available",
                "reason": f"no runner registered for {ds.kind} x {cfg.name} (needs the orchestrated system or "
                          f"A's dataset runner)"}
    if not items:
        return {**base, "status": "skipped", "reason": f"no {split} items"}
    if split == "test" and ds.review_status != "reviewed" and not allow_draft:
        return {**base, "status": "refused", "reason": "test split of a dataset that is not reviewed"}
    if ds.kind in NEEDS_LLM and not live:
        return {**base, "status": "skipped", "reason": "needs live LLM calls: rerun with --live"}
    counter = TokenCounter()
    logging.getLogger("app.services.claude_json").addHandler(counter)
    try:
        out = runner(ds, items, cfg, ctx)
    finally:
        logging.getLogger("app.services.claude_json").removeHandler(counter)
    return {**base, "status": "completed", "usage": counter.as_dict(), **out}


def write_result(result: dict, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = result["created_at"].replace(":", "").replace("-", "")
    name = f"{result['dataset']}_{result['config']['name']}_{result['split']}_{stamp}.json"
    path = out_dir / name
    path.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    return path


def main(argv: Optional[list[str]] = None, *, session_factory=None, call_llm=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--configs", default="C0,C1,C2,A1,A2,A3,A4")
    ap.add_argument("--split", choices=["dev", "test"], default="dev")
    ap.add_argument("--user-id", type=UUID, help="eval account owning the ingested course PDFs")
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--live", action="store_true", help="allow real LLM calls")
    ap.add_argument("--allow-draft", action="store_true")
    ap.add_argument("--out-dir", default=str(RESULTS_DIR))
    a = ap.parse_args(argv)

    try:
        ds = load(a.dataset)
        cfgs = parse_configs(a.configs)
    except (DatasetError, ValueError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if ds.kind in NEEDS_DB and a.user_id is None:
        print("error: --user-id is required for this dataset", file=sys.stderr)
        return 2

    db = None
    if ds.kind in NEEDS_DB:
        if session_factory is None:
            from app.database import SessionLocal as session_factory  # noqa: N813
        db = session_factory()
    if call_llm is None:
        from app.learning.ports import call_structured as call_llm
    ctx = runners.RunContext(db=db, user_id=a.user_id, k=a.k, call_llm=call_llm)
    try:
        for cfg in cfgs:
            res = run_one(ds, cfg, a.split, ctx, live=a.live, allow_draft=a.allow_draft)
            path = write_result(res, Path(a.out_dir))
            print(f"{cfg.name}: {res['status']} -> {path}")
    finally:
        if db is not None:
            db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
