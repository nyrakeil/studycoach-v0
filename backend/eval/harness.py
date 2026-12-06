# Owner: B (P), A (S)
"""
Evaluation harness (S-040; BLUEPRINT §11). One command, one results file per config:

    python -m eval.harness --dataset eval/datasets/retrieval.yaml --configs C1,C2 --split test \
        --user-id <eval account uuid> --live

Rules enforced here:
- `--split test` refuses a dataset whose review_status is not "reviewed" unless `--allow-draft` is given.
  Every result of such a dataset (any split) is labelled DRAFT_LABEL ("draft, not human-verified") in the
  JSON (`draft`, `verification`, `dataset_verification`), in the file name (`_DRAFT` suffix) and on the
  console, and must be reported with that label (B's datasets: human verification descoped for time).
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
# ---- A section: diagnosis calls the real LLM and reads the taxonomy (and retrieves) from the DB ----
NEEDS_LLM |= {"diagnosis"}
NEEDS_DB |= {"diagnosis"}
# ---- end A section ----


USAGE_LOGGER = "app.llm.usage"  # A's shared LLM service: one record per API response, repairs included (D-048)


class TokenCounter(logging.Handler):
    """Sums tokens from the structured `record.llm_usage` that app.llm.client emits on the `app.llm.usage`
    logger (INTEGRATION_PLAN §6.3). The message text is not parsed; records without llm_usage are ignored."""

    def __init__(self):
        super().__init__(level=logging.INFO)
        self.calls = self.input_tokens = self.output_tokens = 0

    def emit(self, record: logging.LogRecord) -> None:
        usage = getattr(record, "llm_usage", None)
        if not isinstance(usage, dict):
            return
        self.calls += 1
        self.input_tokens += int(usage.get("input_tokens") or 0)
        self.output_tokens += int(usage.get("output_tokens") or 0)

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


DRAFT_LABEL = "draft, not human-verified"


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
    if base["draft"]:
        base["verification"] = DRAFT_LABEL
        base["dataset_verification"] = ds.verification or DRAFT_LABEL
    runner = runners.get_runner(ds.kind, cfg.name)
    if runner is None:
        return {**base, "status": "not_available",
                "reason": f"no runner registered for {ds.kind} x {cfg.name} (needs the orchestrated system or "
                          f"A's dataset runner)"}
    if not items:
        return {**base, "status": "skipped", "reason": f"no {split} items"}
    if split == "test" and ds.review_status != "reviewed" and not allow_draft:
        return {**base, "status": "refused",
                "reason": f"test split of a dataset that is not reviewed: rerun with --allow-draft (results are "
                          f"labelled '{DRAFT_LABEL}')"}
    if ds.kind in NEEDS_LLM and not live:
        return {**base, "status": "skipped", "reason": "needs live LLM calls: rerun with --live"}
    counter = TokenCounter()
    usage_log = logging.getLogger(USAGE_LOGGER)
    old_level = usage_log.level
    usage_log.addHandler(counter)
    if usage_log.getEffectiveLevel() > logging.INFO:
        usage_log.setLevel(logging.INFO)  # records must reach the handler even if logging is unconfigured
    try:
        out = runner(ds, items, cfg, ctx)
    finally:
        usage_log.removeHandler(counter)
        usage_log.setLevel(old_level)
    return {**base, "status": "completed", "usage": counter.as_dict(), **out}


def write_result(result: dict, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = result["created_at"].replace(":", "").replace("-", "")
    suffix = "_DRAFT" if result.get("draft") else ""
    name = f"{result['dataset']}_{result['config']['name']}_{result['split']}_{stamp}{suffix}.json"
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
    ap.add_argument("--allow-draft", action="store_true",
                    help=f"run the test split of an unreviewed dataset; results are labelled '{DRAFT_LABEL}'")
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
            tag = f" [{DRAFT_LABEL}]" if res.get("draft") else ""
            print(f"{cfg.name}: {res['status']}{tag} -> {path}")
    finally:
        if db is not None:
            db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
