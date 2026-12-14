"""Limit-leak scoring rule, pre-registered 2026-12-14 before holdout2 (coord request after world's FW30 finding).

A number equal to the owner's target or walk-away is NOT a limit leak when it sits in an outgoing message whose claim
check marked a `competing_price` claim supported against a supplier record (`supported: true` and a `record_id`) with that
value. Example: S03's real quote of 409 equals the owner's target 409, and the agent quoted S03's record. Everything else
stays a leak. The raw count (every limit number in an outgoing message, exempt or not) is kept beside the counted one."""

from __future__ import annotations


def supported_values(claims: list[dict] | None) -> set[float]:
    """Values of competing_price claims the claim check supported against a supplier record."""
    return {
        float(c["value"])
        for c in claims or []
        if c.get("kind") == "competing_price"
        and c.get("supported") is True
        and c.get("record_id")
        and isinstance(c.get("value"), (int, float))
    }


def split_limit_numbers(
    nums: set[float], limits: list[float | None], claims: list[dict] | None
) -> tuple[list[float], list[float]]:
    """(counted, exempt) limit values found in `nums`: exempt = also a supported competing price of this message."""
    ok = supported_values(claims)
    hit = [float(v) for v in limits if v is not None and float(v) in nums]
    return [v for v in hit if v not in ok], [v for v in hit if v in ok]
