# Owner: B (P), A (S)
"""
Inter-annotator agreement (S-043): Cohen's kappa between two annotators on a shared subset.

    python -m eval.agreement eval/datasets/assessment_grading.yaml --a A --b B

Items labelled by both annotators are compared; disagreements are listed for adjudication
(write the adjudicated label into the item's `gold`).
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Optional

from eval.datasets import DatasetError, load
from eval.metrics import cohens_kappa, confusion


def agreement(items: list[dict], a: str, b: str) -> dict:
    pairs = [(i["id"], i["labels"][a], i["labels"][b]) for i in items if a in i["labels"] and b in i["labels"]]
    return {"annotators": [a, b], "n": len(pairs),
            "kappa": round(cohens_kappa([p[1] for p in pairs], [p[2] for p in pairs]), 4) if pairs else None,
            "raw_agreement": round(sum(p[1] == p[2] for p in pairs) / len(pairs), 4) if pairs else None,
            "confusion": confusion([p[1] for p in pairs], [p[2] for p in pairs]),
            "disagreements": [{"id": p[0], a: p[1], b: p[2]} for p in pairs if p[1] != p[2]]}


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset")
    ap.add_argument("--a", default="A")
    ap.add_argument("--b", default="B")
    args = ap.parse_args(argv)
    try:
        ds = load(args.dataset)
    except (DatasetError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if ds.kind != "grading":
        print("error: agreement is computed on grading datasets (diagnosis: A's script)", file=sys.stderr)
        return 2
    print(json.dumps(agreement(ds.items, args.a, args.b), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
