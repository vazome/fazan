"""Is a difference between the two sides more than chance? Exact paired tests with the standard library.

Questions of one session share a start, a cache and a tired site, so the session is the safer unit. Both are shown.
"""
from __future__ import annotations

from itertools import product
from math import comb
import random

LEVEL = .05


def sign_test(won: int, lost: int) -> float:
    """The chance of a split at least this uneven, if winning and losing were equally likely (McNemar's exact test)."""
    n = won + lost
    return min(1.0, 2 * sum(comb(n, k) for k in range(min(won, lost) + 1)) / 2 ** n) if n else 1.0


def _means(differences: list[float]) -> list[float]:
    """The mean difference under every way to swap the two sides of the pairs."""
    n = len(differences)
    if n > 16:
        raise ValueError("more than 16 pairs: too many sign patterns for this simple test")
    return [abs(sum(s * d for s, d in zip(signs, differences))) / n for signs in product((1, -1), repeat=n)]


def flip_test(differences: list[float]) -> float:
    seen = abs(sum(differences)) / len(differences)
    means = _means(differences)
    return sum(m >= seen - 1e-12 for m in means) / len(means)


def chance(differences: list[float], tries: int = 20_000) -> float:
    """The same test for any number of pairs: every way to swap the sides when there are few, else many random ones (always the same)."""
    if len(differences) <= 16:
        return flip_test(differences)
    seen, dice = abs(sum(differences)), random.Random(1)
    hits = sum(abs(sum(d if dice.random() < .5 else -d for d in differences)) >= seen - 1e-12 for _ in range(tries))
    return (hits + 1) / (tries + 1)


def least(differences: list[float]) -> float | None:
    """The smallest mean difference that pairs with this much spread could show, or None when so few pairs can show nothing."""
    n = len(differences)
    if 2 / 2 ** n > LEVEL:
        return None
    middle = sum(differences) / n
    means = sorted(_means([d - middle for d in differences]))
    return means[min(len(means) - 1, int((1 - LEVEL) * len(means)))]


def questions(with_: dict[int, bool], without: dict[int, bool]) -> tuple[str, float]:
    won, lost = (sum(a[q] and not b[q] for q in a) for a, b in ((with_, without), (without, with_)))
    p, n = sign_test(won, lost), len(with_)
    room = f"the smallest clean win {n} questions can show is 6 to 0, {600 / n:.0f} points" if n > 5 else f"{n} questions can show nothing"
    return f"by question: {won} right only with Fazan, {lost} only without, p = {p:.3f}{'' if p <= LEVEL else ', no difference shown'}; {room}", p


def sessions(what: str, differences: list[float], unit: str = "{:+.2f}") -> tuple[str, float]:
    """Mean of with minus without, over pairs of sessions."""
    n, p, small = len(differences), flip_test(differences), least(differences)
    room = f"{n} pairs can never pass this test" if small is None else f"the smallest these {n} pairs could show is about {unit.format(small).lstrip('+')}"
    return f"{what} by session: {unit.format(sum(differences) / n)} with Fazan, p = {p:.3f}{'' if p <= LEVEL else ', no difference shown'}; {room}", p
