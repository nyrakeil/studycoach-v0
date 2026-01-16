import re
from typing import Optional

def _slug(s: str) -> str:
    s = (s or "").strip().lower()
    s = re.sub(r"[^a-z0-9]+", "_", s)
    s = re.sub(r"_+", "_", s).strip("_")
    return s or "unknown_pattern"

def derive_pattern_key(mistake_type: str, root_cause: Optional[str] = None) -> str:
    """
    Make pattern_key stable + reusable.
    v0 rule: mostly based on mistake_type (deterministic).
    You can evolve this later into richer buckets.
    """
    mt = _slug(mistake_type)

    # Optional tiny refinement examples (keep SMALL for v0)
    rc = (root_cause or "").lower()
    if mt in {"arithmetic_error", "computation_error"}:
        if "off by one" in rc or "off-by-one" in rc:
            return "arithmetic_off_by_one"
        return "arithmetic_basic_error"

    return mt
