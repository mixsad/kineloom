"""Reusable motion curves for editorial graphics, type and camera movement.

The curves are deterministic and resolution-independent. Keeping them in one
module makes motion feel authored rather than assembled from unrelated fades.
"""

from __future__ import annotations

import math
from typing import Callable


def clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def cubic_bezier(x1: float, y1: float, x2: float, y2: float) -> Callable[[float], float]:
    """Return a CSS-style cubic-bezier easing function solved by bisection."""
    def bezier(u: float, a: float, b: float) -> float:
        return 3 * (1 - u) ** 2 * u * a + 3 * (1 - u) * u ** 2 * b + u ** 3

    def solve(x: float) -> float:
        x = clamp01(x)
        if x <= 0.0:
            return 0.0
        if x >= 1.0:
            return 1.0
        lo, hi = 0.0, 1.0
        for _ in range(20):
            mid = (lo + hi) * 0.5
            if bezier(mid, x1, x2) < x:
                lo = mid
            else:
                hi = mid
        return bezier((lo + hi) * 0.5, y1, y2)

    return solve


# Motion vocabulary: long graceful settles for arrival, quicker acceleration
# on exit, and a short bridge for object-to-object transformations.
EMPHASIZED_DECELERATE = cubic_bezier(0.05, 0.70, 0.10, 1.00)
EMPHASIZED_ACCELERATE = cubic_bezier(0.30, 0.00, 0.80, 0.15)
EMPHASIZED_STANDARD = cubic_bezier(0.20, 0.00, 0.00, 1.00)
EDITORIAL_OUT = cubic_bezier(0.16, 1.00, 0.30, 1.00)
CAMERA_GLIDE = cubic_bezier(0.37, 0.00, 0.63, 1.00)


def spring_out(x: float, damping: float = 6.2, cycles: float = 1.32, amplitude: float = 1.0) -> float:
    """A compact under-damped spring settled at 1 for normalized time x."""
    x = clamp01(x)
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    residual = math.exp(-damping * x) * math.cos(2 * math.pi * cycles * x)
    return 1.0 - amplitude * residual * (1.0 - x) ** 0.35


def overshoot_out(x: float, amount: float = 0.06, attack: float = 0.72) -> float:
    """Fast rise then a restrained one-time overshoot without ringing."""
    x = clamp01(x)
    if x < attack:
        return EDITORIAL_OUT(x / attack)
    tail = (x - attack) / max(1e-6, 1.0 - attack)
    return 1.0 + amount * math.sin(tail * math.pi) * (1.0 - tail) ** 2


def staggered(index: int, count: int, span: float) -> float:
    """Normalized delay for one item in an evenly staggered group."""
    if count <= 1:
        return 0.0
    return span * index / (count - 1)


def remap_window(t: float, start: float, end: float) -> float:
    if end <= start:
        return 1.0 if t >= end else 0.0
    return clamp01((t - start) / (end - start))
