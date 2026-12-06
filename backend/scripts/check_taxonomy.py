# Owner: B (P), A (S)
"""
Validate a course taxonomy offline (B-002): concepts.yaml (IDs, acyclic prerequisites)
and misconceptions.yaml against it (A's validator). Prints the topological order.

    python scripts/check_taxonomy.py --course llm

Exit code 0 = valid, 1 = problems found. Touches no database.
"""
from __future__ import annotations

import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from app.intelligence import taxonomy as misconceptions  # noqa: E402  (A's validator, public functions only)
from app.knowledge import concepts  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("--course", default="llm")
    args = ap.parse_args(argv)
    try:
        tax = concepts.load_concepts(args.course)
    except ValueError as e:
        print(f"concepts.yaml: {e}")
        return 1
    order = concepts.topological_order(tax.edges, tax.ids)
    print(f"{tax.course_id}: {len(tax.concepts)} concepts, {len(tax.edges)} prerequisite edges, acyclic")
    print("topological order (prerequisites first):")
    for i, cid in enumerate(order, 1):
        prereqs = next(c.prerequisites for c in tax.concepts if c.id == cid)
        print(f"  {i:2d}. {cid}" + (f"  <- {', '.join(prereqs)}" if prereqs else ""))
    try:
        refs = misconceptions.load_misconceptions(args.course)  # re-checks concept_ids against concepts.yaml
    except FileNotFoundError:
        print("misconceptions.yaml: not present (skipped)")
        return 0
    except ValueError as e:
        print(f"misconceptions.yaml: {e}")
        return 1
    used = {r.concept_id for r in refs}
    print(f"misconceptions.yaml: {len(refs)} active misconceptions, all reference known concepts; "
          f"concepts without misconceptions: {sorted(set(tax.ids) - used) or 'none'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
