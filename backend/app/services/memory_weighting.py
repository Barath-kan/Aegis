"""Memory weighting: the heart of Aegis.

A persona is not a pile of equally-important text. A line like
"I believe integrity matters more than success" must outrank
"had a decent sandwich today" even when the sandwich chunk is
semantically closer to the query.

Design
------
1. Every chunk is assigned a **memory tier** at ingest time
   (explicitly by the archivist, or auto-classified):

       core_value  (w=1.00)  foundational beliefs, principles, ethics
       life_event  (w=0.80)  formative experiences, major decisions
       reflection  (w=0.60)  considered opinions, lessons learned
       daily       (w=0.35)  passing thoughts, logistics, small talk

2. At query time we OVER-FETCH (fetch_k >> top_k) by pure cosine
   similarity, then re-score:

       final = semantic_score * tier_weight * recency_factor

   where recency uses exponential half-life decay in years —
   but ONLY for `daily` and `reflection` tiers. Core values and
   life events are deliberately exempt: a belief written in 1995
   is not less true in 2076. That asymmetry is what makes the
   persona feel like a person rather than a news feed.

3. A **floor guarantee**: if re-scoring left no core_value chunk in
   the final top_k, we force-include the best-matching one. The
   persona should never answer a values question without its values.
"""
from __future__ import annotations

import math
import re
from datetime import date
from typing import Any

TIER_WEIGHTS: dict[str, float] = {
    "core_value": 1.00,
    "life_event": 0.80,
    "reflection": 0.60,
    "daily": 0.35,
}

# Tiers whose relevance genuinely fades with time.
DECAYING_TIERS = {"daily", "reflection"}

_CORE_VALUE_PATTERNS = re.compile(
    r"\b(i believe|i've always believed|what matters most|my principle|"
    r"never compromise|the most important thing|i value|above all|"
    r"my philosophy|i stand for|non-negotiable|integrity|what i'd tell my (kids|children|grandchildren))\b",
    re.IGNORECASE,
)
_LIFE_EVENT_PATTERNS = re.compile(
    r"\b(the day i|when i (married|lost|left|moved|quit|started)|turning point|"
    r"changed my life|i'll never forget|hardest decision|proudest moment|"
    r"was born|passed away|we buried|i survived)\b",
    re.IGNORECASE,
)
_REFLECTION_PATTERNS = re.compile(
    r"\b(looking back|i('ve| have) learned|in hindsight|i realize[d]?|"
    r"if i could do it again|the lesson|i used to think|now i understand)\b",
    re.IGNORECASE,
)


def classify_tier(text: str) -> str:
    """Cheap, deterministic first-pass tier classifier.

    Runs at ingest when the archivist selects tier="auto". Deliberately
    conservative: unmatched text lands in `daily`, and an optional
    LLM re-classification pass (see ingestion.py) can promote chunks later.
    Heuristics-first keeps bulk ingestion fast and cost-free.
    """
    if _CORE_VALUE_PATTERNS.search(text):
        return "core_value"
    if _LIFE_EVENT_PATTERNS.search(text):
        return "life_event"
    if _REFLECTION_PATTERNS.search(text):
        return "reflection"
    return "daily"


def recency_factor(
    authored_on: str | None,
    tier: str,
    half_life_years: float,
    today: date | None = None,
) -> float:
    """Exponential half-life decay for decaying tiers; 1.0 otherwise."""
    if tier not in DECAYING_TIERS or not authored_on:
        return 1.0
    today = today or date.today()
    try:
        authored = date.fromisoformat(authored_on)
    except ValueError:
        return 1.0
    age_years = max((today - authored).days, 0) / 365.25
    return math.pow(0.5, age_years / half_life_years)


def rescore(
    hits: list[dict[str, Any]],
    top_k: int,
    half_life_years: float,
) -> list[dict[str, Any]]:
    """Re-rank over-fetched hits by weighted score, with core-value floor.

    Each hit dict must contain: `semantic_score`, and payload keys
    `memory_tier`, `authored_on`. Adds `final_score` and returns top_k.
    """
    for h in hits:
        tier = h.get("memory_tier", "daily")
        weight = TIER_WEIGHTS.get(tier, TIER_WEIGHTS["daily"])
        rf = recency_factor(h.get("authored_on"), tier, half_life_years)
        h["final_score"] = h["semantic_score"] * weight * rf

    ranked = sorted(hits, key=lambda h: h["final_score"], reverse=True)
    selected = ranked[:top_k]

    # Floor guarantee: values questions must see values context.
    if not any(h.get("memory_tier") == "core_value" for h in selected):
        best_core = next(
            (h for h in ranked if h.get("memory_tier") == "core_value"), None
        )
        if best_core is not None:
            # Drop the weakest selection, then re-sort: the returned list is
            # a contract (the UI cites sources in score order), so the forced
            # core value must land in its rightful rank, not appended last.
            selected = sorted(
                selected[:-1] + [best_core],
                key=lambda h: h["final_score"],
                reverse=True,
            )

    return selected
