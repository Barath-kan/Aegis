import math
from datetime import date

import pytest

from app.services.memory_weighting import (
    TIER_WEIGHTS,
    classify_tier,
    recency_factor,
    rescore,
)


class TestClassifyTier:
    @pytest.mark.parametrize(
        "text,expected",
        [
            ("I believe integrity matters more than success.", "core_value"),
            ("Above all, never compromise on honesty.", "core_value"),
            ("The day I married your grandmother changed everything.", "life_event"),
            ("It was the hardest decision of my career.", "life_event"),
            ("Looking back, I realize I worried far too much.", "reflection"),
            ("I've learned that patience beats speed.", "reflection"),
            ("Had a decent sandwich today. Errands after.", "daily"),
            ("", "daily"),
            ("x", "daily"),
        ],
    )
    def test_classification(self, text, expected):
        assert classify_tier(text) == expected


class TestRecencyFactor:
    def test_core_values_never_decay(self):
        assert recency_factor("1995-01-01", "core_value", 5.0) == 1.0
        assert recency_factor("1995-01-01", "life_event", 5.0) == 1.0

    def test_daily_half_life(self):
        five_years_ago = date.today().replace(year=date.today().year - 5)
        rf = recency_factor(five_years_ago.isoformat(), "daily", 5.0)
        assert math.isclose(rf, 0.5, abs_tol=0.01)

    def test_ten_years_is_quarter(self):
        ten = date.today().replace(year=date.today().year - 10)
        rf = recency_factor(ten.isoformat(), "reflection", 5.0)
        assert math.isclose(rf, 0.25, abs_tol=0.01)

    def test_malformed_and_missing_dates_are_safe(self):
        assert recency_factor("not-a-date", "daily", 5.0) == 1.0
        assert recency_factor(None, "daily", 5.0) == 1.0

    def test_future_date_clamped(self):
        future = date.today().replace(year=date.today().year + 3)
        assert recency_factor(future.isoformat(), "daily", 5.0) == 1.0


class TestRescore:
    def test_core_value_outranks_semantically_closer_daily(self):
        hits = [
            {"semantic_score": 0.90, "memory_tier": "daily",
             "authored_on": date.today().isoformat(), "text": "sandwich"},
            {"semantic_score": 0.70, "memory_tier": "core_value",
             "authored_on": "1995-01-01", "text": "integrity"},
        ]
        out = rescore(hits, top_k=1, half_life_years=5.0)
        assert out[0]["text"] == "integrity"
        # 0.90*0.35 = 0.315 vs 0.70*1.0 = 0.70
        assert math.isclose(out[0]["final_score"], 0.70, abs_tol=1e-9)

    def test_core_value_floor_guarantee(self):
        hits = [
            {"semantic_score": 0.95, "memory_tier": "daily", "authored_on": None, "text": "a"},
            {"semantic_score": 0.94, "memory_tier": "daily", "authored_on": None, "text": "b"},
            {"semantic_score": 0.10, "memory_tier": "core_value", "authored_on": None, "text": "core"},
        ]
        out = rescore(hits, top_k=2, half_life_years=5.0)
        assert any(h["memory_tier"] == "core_value" for h in out)
        assert len(out) == 2

    def test_results_are_always_sorted_by_final_score(self):
        # The returned order is a contract: the UI cites sources in score
        # order, so a force-included core value must be ranked, not appended.
        hits = [
            {"semantic_score": 0.95, "memory_tier": "daily", "authored_on": None, "text": "a"},
            {"semantic_score": 0.94, "memory_tier": "daily", "authored_on": None, "text": "b"},
            {"semantic_score": 0.60, "memory_tier": "core_value", "authored_on": None, "text": "core"},
        ]
        out = rescore(hits, top_k=2, half_life_years=5.0)
        scores = [h["final_score"] for h in out]
        assert scores == sorted(scores, reverse=True), scores
        # core (0.60*1.00=0.60) must outrank the surviving daily (0.95*0.35=0.3325)
        assert out[0]["text"] == "core"

    def test_sorted_without_floor_intervention(self):
        hits = [
            {"semantic_score": 0.50, "memory_tier": "core_value", "authored_on": None, "text": "c"},
            {"semantic_score": 0.99, "memory_tier": "daily", "authored_on": None, "text": "d"},
        ]
        out = rescore(hits, top_k=2, half_life_years=5.0)
        scores = [h["final_score"] for h in out]
        assert scores == sorted(scores, reverse=True)

    def test_no_core_available_no_crash(self):
        hits = [
            {"semantic_score": 0.9, "memory_tier": "daily", "authored_on": None, "text": "a"},
        ]
        out = rescore(hits, top_k=3, half_life_years=5.0)
        assert len(out) == 1

    def test_empty_input(self):
        assert rescore([], top_k=5, half_life_years=5.0) == []

    def test_unknown_tier_treated_as_daily(self):
        hits = [{"semantic_score": 1.0, "memory_tier": "??", "authored_on": None, "text": "x"}]
        out = rescore(hits, top_k=1, half_life_years=5.0)
        assert math.isclose(out[0]["final_score"], TIER_WEIGHTS["daily"], abs_tol=1e-9)
