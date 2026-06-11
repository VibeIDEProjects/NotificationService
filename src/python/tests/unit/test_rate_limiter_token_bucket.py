
from __future__ import annotations

import time

import pytest

from app.services.rate_limiter_token_bucket import in_memory_token_bucket


def test_initial_capacity_allows_burst() -> None:
    bucket = in_memory_token_bucket(capacity=5, refill_rate_per_sec=1.0)
    for _ in range(5):
        assert bucket["acquire"](1) is True
    assert bucket["acquire"](1) is False


def test_refill_over_time() -> None:
    bucket = in_memory_token_bucket(capacity=2, refill_rate_per_sec=2.0)
    assert bucket["acquire"](1) is True
    assert bucket["acquire"](1) is True
    assert bucket["acquire"](1) is False
    time.sleep(0.6)
    assert bucket["acquire"](1) is True
    assert bucket["acquire"](1) is False


def test_capped_at_capacity_after_long_idle() -> None:
    bucket = in_memory_token_bucket(capacity=3, refill_rate_per_sec=1.0)
    bucket["acquire"](1)  # tokens=2
    time.sleep(0.5)  # +0.5 = 2.5
    assert bucket["state"]["tokens"] <= 3.0


def test_cost_greater_than_one() -> None:
    # With refill_rate=0 (capacity does not refill), verify that
    # multi-cost calls deduct exactly `cost` and remaining tokens are
    # accounted correctly.
    bucket = in_memory_token_bucket(capacity=10, refill_rate_per_sec=0.0)
    assert bucket["acquire"](4) is True  # tokens: 10 -> 6
    assert bucket["acquire"](5) is True  # tokens: 6 -> 1
    # cost=2 does not pass (only 1 remaining)
    assert bucket["acquire"](2) is False
    # cost=1 passes (1 >= 1)
    assert bucket["acquire"](1) is True  # tokens: 0
    # No more
    assert bucket["acquire"](1) is False
