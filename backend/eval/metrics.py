# Owner: B (P), A (S)
"""Evaluation metrics (BLUEPRINT §11). Pure functions; no I/O."""
from __future__ import annotations

import math
import random
from collections import Counter
from typing import Callable, Hashable, Optional, Sequence


def hit_at_k(ranks: Sequence[Optional[int]], k: int) -> float:
    """ranks: 1-based rank of the first relevant result per query, None if not retrieved."""
    if not ranks:
        return float("nan")
    return sum(1 for r in ranks if r is not None and r <= k) / len(ranks)


def mrr(ranks: Sequence[Optional[int]]) -> float:
    if not ranks:
        return float("nan")
    return sum(1.0 / r for r in ranks if r) / len(ranks)


def mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else float("nan")


def percentile(values: Sequence[float], q: float) -> float:
    """Linear-interpolated percentile, q in [0, 100]."""
    if not values:
        return float("nan")
    xs = sorted(values)
    pos = (len(xs) - 1) * q / 100.0
    lo, hi = math.floor(pos), math.ceil(pos)
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)


def bootstrap_ci(values: Sequence, stat: Callable[[Sequence], float] = mean, *, n_resamples: int = 2000,
                 alpha: float = 0.05, seed: int = 0) -> Optional[tuple[float, float]]:
    """Percentile bootstrap CI. None when n < 5 (too few items to say anything)."""
    vals = list(values)
    if len(vals) < 5:
        return None
    rng = random.Random(seed)
    stats = sorted(stat([rng.choice(vals) for _ in vals]) for _ in range(n_resamples))
    return (round(percentile(stats, 100 * alpha / 2), 4), round(percentile(stats, 100 * (1 - alpha / 2)), 4))


def cohens_kappa(a: Sequence[Hashable], b: Sequence[Hashable]) -> float:
    """Cohen's kappa for two raters over the same items. 1.0 when both raters use a single identical label."""
    if len(a) != len(b):
        raise ValueError("raters must label the same items")
    n = len(a)
    if n == 0:
        return float("nan")
    po = sum(1 for x, y in zip(a, b) if x == y) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[label] * cb[label] for label in set(ca) | set(cb)) / (n * n)
    if pe == 1.0:
        return 1.0 if po == 1.0 else 0.0
    return (po - pe) / (1 - pe)


def confusion(gold: Sequence[Hashable], pred: Sequence[Hashable]) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for g, p in zip(gold, pred):
        out.setdefault(str(g), {}).setdefault(str(p), 0)
        out[str(g)][str(p)] += 1
    return out


def rate(flags: Sequence[bool]) -> float:
    return sum(1 for f in flags if f) / len(flags) if flags else float("nan")


def summary(values: Sequence[float], stat: Callable[[Sequence], float] = mean) -> dict:
    """{value, ci95, n} for a per-item metric."""
    v = stat(values) if values else float("nan")
    return {"value": None if math.isnan(v) else round(v, 4), "ci95": bootstrap_ci(values, stat), "n": len(values)}
