"""Deduplication across runs and sources (TDD §7.2 step 2).

1. ``drop_seen``: a URL already in ``seen.json`` with the same content hash was processed
   before (kept or dropped) and is skipped. A changed hash (page edited, new App Store notes)
   is processed again.
2. ``merge_candidates`` (same company, same run): same canonical URL, or titles matching
   ≥ 85 (``rapidfuzz.token_sort_ratio``, see ``titles_match``), or the same release in another
   language (bunq's feed carries each release in several languages, same day). The best source is kept
   (newsroom > rss > app_store); the others go to ``also_seen_in``. App Store items are
   never merged by title (their titles are just "App 1.2.3").
3. ``merge_updates``: after extraction the English titles are compared once more, which
   catches translations the pre-LLM step missed. Same company and same day: ≥ 75 is enough
   (bunq's German and English Wero releases became "bunq launches/adds Wero payments across
   the EU", 82; Klarna's different same-day releases score ≤ 61).
"""

from __future__ import annotations

import re

from rapidfuzz import fuzz

from radar.extract import Item
from radar.models import Candidate, SeenIndex, SourceType, Update

TITLE_MATCH = 85
SAME_DAY_TITLE_MATCH = 75  # after extraction, same company and same publication date
SOURCE_RANK = {SourceType.newsroom: 0, SourceType.rss: 1, SourceType.app_store: 2}

_EN_WORDS = {"the", "and", "to", "of", "for", "with", "is", "are", "our", "you", "your", "this", "that",
             "will", "from", "can", "now", "new", "has", "have", "it", "on", "in", "by", "be", "as", "at"}


def english_score(text: str) -> float:
    words = re.findall(r"[a-zäöüßéèàçñ]+", text[:3000].lower())
    if not words:
        return 0.0
    return sum(w in _EN_WORDS for w in words) / len(words)


def looks_english(text: str) -> bool:
    return english_score(text) >= 0.12


def titles_match(a: str, b: str) -> bool:
    """Word-order-insensitive similarity ≥ 85. Uses ``token_sort_ratio`` rather than the TDD's
    ``token_set_ratio``: the latter scores ~90–100 whenever one title's words are mostly a subset
    of the other's ("Revolut launches new card" vs "Revolut launches new card in Austria and
    Germany"), which would merge different news from the same company."""
    a, b = a.lower().strip(), b.lower().strip()
    return bool(a and b) and fuzz.token_sort_ratio(a, b) >= TITLE_MATCH


def drop_seen(cands: list[Candidate], seen: SeenIndex) -> tuple[list[Candidate], list[Candidate]]:
    """→ (new or changed, already processed)."""
    new, old = [], []
    for c in cands:
        (old if seen.get(c.url) == c.content_hash else new).append(c)
    return new, old


def _norm_url(url: str) -> str:
    return url.lower().rstrip("/").removeprefix("https://").removeprefix("http://").removeprefix("www.")


def _same(a: Candidate, b: Candidate) -> bool:
    if _norm_url(a.url) == _norm_url(b.url):
        return True
    if SourceType.app_store in (a.source_type, b.source_type):
        return False
    if titles_match(a.title, b.title):
        return True
    # same release in another language: same source, same day, exactly one of them in English
    if (a.source_type == b.source_type and a.published and a.published == b.published
            and looks_english(a.text) != looks_english(b.text)):
        la, lb = len(a.text), len(b.text)
        return min(la, lb) / max(la, lb, 1) >= 0.5
    return False


def _better(a: Candidate, b: Candidate) -> bool:
    """True if ``a`` should be kept over ``b``: better source, then English, then longer text."""
    ka = (SOURCE_RANK[a.source_type], not looks_english(a.text), -len(a.text))
    kb = (SOURCE_RANK[b.source_type], not looks_english(b.text), -len(b.text))
    return ka < kb


def merge_candidates(cands: list[Candidate]) -> list[Item]:
    """Group duplicates per company; order of first appearance is kept."""
    groups: list[list[Candidate]] = []
    for c in cands:
        for g in groups:
            if g[0].company == c.company and any(_same(c, o) for o in g):
                g.append(c)
                break
        else:
            groups.append([c])
    items = []
    for g in groups:
        best = g[0]
        for c in g[1:]:
            if _better(c, best):
                best = c
        others = [c.url for c in g if c is not best and _norm_url(c.url) != _norm_url(best.url)]
        items.append(Item(best, list(dict.fromkeys(others))))
    return items


def merge_updates(updates: list[Update]) -> tuple[list[Update], list[Update]]:
    """Merge kept updates of the same company whose (English) titles match.
    → (kept, merged-away). The kept one gains the others' URLs in ``also_seen_in``."""
    kept: list[Update] = []
    gone: list[Update] = []
    for u in sorted(updates, key=lambda u: (SOURCE_RANK[u.source_type], u.date, u.id)):
        twin = next((k for k in kept if k.company == u.company and k.source_type != SourceType.app_store
                     and u.source_type != SourceType.app_store
                     and (titles_match(k.title, u.title)
                          or (k.date == u.date and fuzz.token_sort_ratio(k.title.lower(), u.title.lower())
                              >= SAME_DAY_TITLE_MATCH))), None)
        if twin is None:
            kept.append(u)
            continue
        extra = [x for x in [u.source_url, *u.also_seen_in] if x != twin.source_url]
        idx = kept.index(twin)
        also = list(dict.fromkeys([*twin.also_seen_in, *extra]))
        kept[idx] = twin.model_copy(update={"also_seen_in": also})
        gone.append(u)
    order = {u.id: i for i, u in enumerate(updates)}
    kept.sort(key=lambda u: order[u.id])
    return kept, gone
