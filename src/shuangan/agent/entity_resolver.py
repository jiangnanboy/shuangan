"""Entity resolver — map natural language references to domain entities.

When a technician says "the pump in building A" or "P-201", the entity
resolver finds the matching asset(s) in the plant registry.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from itertools import pairwise
from typing import TYPE_CHECKING

import structlog

if TYPE_CHECKING:
    from collections.abc import Sequence

    from shuangan.domain.asset import Asset
    from shuangan.domain.plant import Plant

logger = structlog.get_logger(__name__)

_PUNCT_RE = re.compile(r"[^\w\s]", re.UNICODE)

# Below this confidence, a resolved asset is treated as a weak guess rather than
# the definitive referent: the runtime does not commit to it (no prefetch, no
# ``context["asset"]``) and the agent is nudged to ask the user which asset is
# meant instead of acting on it (U5 — resolution-confidence gate). The bands the
# resolver emits: exact_id=1.0, name=0.9, name_keywords≤0.7, location≤0.6,
# fuzzy_keyword≤0.4 — so this floor admits id/name/strong matches and withholds
# the weakest keyword guesses.
RESOLUTION_MIN_CONFIDENCE = 0.4

# Floor of the ``high`` band — a match the runtime may act on without hedging.
# Split out from :data:`RESOLUTION_MIN_CONFIDENCE` so the partition below is
# closed: ``[0.7, ∞)`` high, ``[0.4, 0.7)`` mid, ``(-∞, 0.4)`` low.
RESOLUTION_HIGH_CONFIDENCE = 0.7

# Band labels. Plain strings rather than an enum: ``entity_resolver`` is
# imported on every ``shuangan describe`` and stays deliberately thin.
BAND_HIGH = "high"
BAND_MID = "mid"
BAND_LOW = "low"

# ``match_reason`` that marks a whole-token asset-ID hit. Several candidates at
# this reason means the user named several distinct assets ("compare P-201 and
# P-202") — multiplicity, not ambiguity.
_EXACT_ID_REASON = "exact_id"

# How many candidates a disambiguation question puts in front of the user.
# Shared by the prompt renderer, the runtime's disambiguation store, and the
# positional tiers below so the offered set and the shown set agree.
MAX_RENDERED_CANDIDATES = 3


def _id_occurs_in(asset_id: str, text: str) -> bool:
    """Whether ``asset_id`` occurs in ``text`` as a whole token.

    Raw substring containment makes a short ID match inside a longer one —
    ``P-2`` hits inside ``P-201`` — and stage 1 hands that back at confidence
    1.0, i.e. the wrong asset presented as the definitive referent. Anchoring
    with non-word lookarounds on both sides rejects that while staying
    permissive about the surrounding punctuation technicians actually type
    (``P-201,`` / ``(P-201)`` / end of message).

    ``Asset.id`` is free-form (only non-empty is enforced), so the ID is
    escaped and matched literally rather than parsed against any ID grammar.

    Lookarounds are used instead of ``\\b`` because ``\\b`` is defined relative
    to the adjacent character and misbehaves for IDs that start or end with a
    non-word character.

    Known limitation, accepted: ``/`` is a non-word character, so ``P-201``
    still matches inside ``P-201/A``.
    """
    pattern = rf"(?<!\w){re.escape(asset_id)}(?!\w)"
    return re.search(pattern, text, re.IGNORECASE) is not None


def _alias_occurs_in(asset: Asset, text: str) -> bool:
    """Whether any curated alias of ``asset`` occurs in ``text`` as a whole token.

    Routed through :func:`_id_occurs_in` — the SAME anchoring, for the same
    reason. Aliases are exactly the short shop-floor acronyms that raw
    containment mangles (``CWP`` inside ``CWPS``, ``bomba`` inside
    ``bombardamento``). Every one of those lands at confidence 0.9 with
    ``match_reason="alias_match"`` — a high-band commit, so the runtime
    prefetches and the write gate authorises.

    ``asset.aliases`` is read structurally, via ``getattr``, on purpose: this
    module keeps its ``Asset`` import ``TYPE_CHECKING``-only, and a duck-typed
    asset without the attribute degrades to "no aliases" rather than raising.
    """
    aliases = getattr(asset, "aliases", None) or ()
    return any(alias and _id_occurs_in(alias, text) for alias in aliases)


# Common Chinese industrial terms for segmentation
_CN_INDUSTRIAL_WORDS: set[str] = {
    "冷却", "水泵", "循环", "压缩机", "电机", "风机", "泵", "阀门",
    "换热器", "锅炉", "管道", "轴承", "齿轮", "变频器", "变压器",
    "发电机", "汽轮机", "反应釜", "储罐", "冷凝器", "蒸发器",
    "塔", "炉", "罐", "泵站", "车间", "装置", "系统", "机组",
    "栋", "楼", "层", "区", "线", "站", "厂", "房",
    "压力", "温度", "流量", "振动", "转速", "电流", "电压",
    "频率", "功率", "液位", "浓度", "湿度",
}


def _segment_chinese(text: str) -> set[str]:
    """Segment Chinese text using a simple dictionary-based approach.

    Uses longest-match for known industrial terms, and includes
    individual characters as fallback for unknown words.
    """
    segments: set[str] = set()
    i = 0
    while i < len(text):
        matched = False
        # Try longest match first (max 4 chars for industrial terms)
        for length in range(min(4, len(text) - i), 1, -1):
            candidate = text[i : i + length]
            if candidate in _CN_INDUSTRIAL_WORDS:
                segments.add(candidate)
                i += length
                matched = True
                break
        if not matched:
            # Add single character as fallback (only if CJK)
            if "\u4e00" <= text[i] <= "\u9fff":
                segments.add(text[i])
            i += 1

    return segments


def _tokenise(text: str) -> set[str]:
    """Tokenise text into lowercase words with punctuation stripped.

    Supports both English (whitespace-split) and Chinese (dictionary-based
    segmentation with character fallback).
    """
    cleaned = _PUNCT_RE.sub(" ", text.lower())

    tokens: set[str] = set()
    for part in cleaned.split():
        if not part:
            continue
        # Check if part contains Chinese characters
        if any("\u4e00" <= c <= "\u9fff" for c in part):
            # Chinese text: try dictionary-based segmentation
            tokens.update(_segment_chinese(part))
        else:
            tokens.add(part)

    return tokens


@dataclass
class ResolvedEntity:
    """Result of entity resolution.

    ``confidence`` is required. It previously defaulted to ``1.0``, which made
    an entity built without a stated confidence *maximally* confident — the
    authority gate then acted on a match nobody had scored. Omitting it is now
    a ``TypeError`` at construction rather than silent full trust.

    Args:
        asset: The matched asset.
        confidence: Confidence score (0.0-1.0).
        match_reason: How the match was determined.
    """

    asset: Asset
    confidence: float
    match_reason: str = ""

    def __repr__(self) -> str:
        return (
            f"ResolvedEntity(asset={self.asset.id!r}, "
            f"confidence={self.confidence:.2f}, reason={self.match_reason!r})"
        )


@dataclass(frozen=True)
class _ResolutionVerdict:
    """How much authority a resolution result carries.

    Private by design: the verdict is an internal contract between the runtime
    gate and the prompt renderer, not something callers construct. Read it via
    :func:`resolution_verdict`.

    Attributes:
        band: :data:`BAND_HIGH`, :data:`BAND_MID`, :data:`BAND_LOW`, or ``None``
            when there were no candidates at all.
        ambiguous: The top two candidates have identical confidence and the top
            match is not a whole-token ID hit.
    """

    band: str | None
    ambiguous: bool

    @property
    def confident(self) -> bool:
        """Whether the top match may be treated as the definitive referent."""
        return self.band in (BAND_HIGH, BAND_MID)

    @property
    def commits(self) -> bool:
        """Whether the runtime may commit to the top candidate as THE asset."""
        return self.confident and not self.ambiguous


def _band_for(confidence: object) -> str:
    """Classify a raw confidence value into a closed, exhaustive band.

    The partition is stated as three positive tests with no ``else`` branch, so
    no unassigned range can be swept into the permissive tier. Anything that
    fails all three — ``NaN``, ``None``, a string, a mock without a real score —
    is indeterminable, and an indeterminable confidence is *not* confidence:
    it lands in :data:`BAND_LOW`.
    """
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
        return BAND_LOW
    value = float(confidence)
    if value >= RESOLUTION_HIGH_CONFIDENCE:
        return BAND_HIGH
    if RESOLUTION_MIN_CONFIDENCE <= value < RESOLUTION_HIGH_CONFIDENCE:
        return BAND_MID
    if value < RESOLUTION_MIN_CONFIDENCE:
        return BAND_LOW
    return BAND_LOW  # NaN and other non-comparables — fail closed.


def resolution_verdict(entities: Sequence[ResolvedEntity]) -> _ResolutionVerdict:
    """Derive the authority verdict for a resolution result.

    Ambiguity is an **exact confidence tie at the top**, not a shared band. The
    defect being fixed is ``resolved[0]`` picking *arbitrarily* among candidates
    of identical confidence — that is the only case where the runtime has no
    basis to choose.

    Ambiguity is also not the same as multiplicity. A tie at
    :data:`_EXACT_ID_REASON` means the user typed several whole-token asset IDs
    that each matched a distinct asset ("compare P-201 and P-202") — a
    well-posed question about several assets, and classifying it ambiguous would
    turn it into an unanswerable refusal.
    """
    if not entities:
        return _ResolutionVerdict(band=None, ambiguous=False)

    top = entities[0]
    top_confidence = getattr(top, "confidence", None)
    band = _band_for(top_confidence)

    tied_at_top = (
        len(entities) > 1
        and isinstance(top_confidence, (int, float))
        and not isinstance(top_confidence, bool)
        and getattr(entities[1], "confidence", None) == top_confidence
    )
    ambiguous = tied_at_top and getattr(top, "match_reason", "") != _EXACT_ID_REASON
    return _ResolutionVerdict(band=band, ambiguous=ambiguous)


# Ordinal vocabulary the disambiguation reply matcher accepts, IT/EN — plus
# Chinese ordinals for the Chinese-market fork. Deliberately ORDINALS ONLY, no
# cardinals: "one" / "uno" / "一" are the dangerous ones — an indefinite article
# or a bare numeral embedded in prose must never select a candidate.
_ORDINALS: dict[str, int] = {
    # EN
    "first": 1,
    "1st": 1,
    "second": 2,
    "2nd": 2,
    "third": 3,
    "3rd": 3,
    "fourth": 4,
    "4th": 4,
    "fifth": 5,
    "5th": 5,
    # IT
    "primo": 1,
    "prima": 1,
    "secondo": 2,
    "seconda": 2,
    "terzo": 3,
    "terza": 3,
    "quarto": 4,
    "quarta": 4,
    "quinto": 5,
    "quinta": 5,
}

# Chinese ordinals — matched by direct substring (Chinese has no word
# boundaries), kept separate from the token-based IT/EN ordinal tier.
_CN_ORDINALS: dict[str, int] = {
    "第一": 1,
    "第1": 1,
    "第二": 2,
    "第2": 2,
    "第三": 3,
    "第3": 3,
    "第四": 4,
    "第4": 4,
    "第五": 5,
    "第5": 5,
}

# Chinese numerals for the bare-index tier (whole-reply only).
_CN_NUMERALS: dict[str, int] = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5}

# Glue words that may accompany an ordinal in a reply that is still *only* an
# ordinal — "la seconda", "the second one", "il primo grazie", "第二个". Anything
# outside this set means the ordinal is embedded in a sentence with its own
# subject, and the positional reading is withdrawn.
_ORDINAL_REPLY_STOPWORDS: frozenset[str] = frozenset(
    {
        # IT articles / glue
        "la",
        "il",
        "lo",
        "l",
        "le",
        "i",
        "gli",
        "quella",
        "quello",
        "per",
        "favore",
        "grazie",
        # EN articles / glue
        "the",
        "one",
        "please",
        "thanks",
        # ZH glue
        "的",
        "个",
        "是",
        "就",
        "要",
        "请",
        "谢谢",
    }
)

# Chinese glue characters stripped from a bare Chinese ordinal/number reply.
_CN_REPLY_GLUE = frozenset("的个是就要请谢谢")


def match_disambiguation_reply(text: str, candidates: Sequence[ResolvedEntity]) -> int | None:
    """Resolve a reply to "which asset?" against the candidates that were offered.

    Four ways to name a candidate, tried in descending authority: whole-token
    asset ID, full asset name, an ordinal (IT/EN/ZH), and a bare index.
    Whichever tier first produces any match decides the outcome — a tier that
    matches **more than one** candidate returns ``None`` rather than falling
    through to a weaker tier.

    The two POSITIONAL tiers read a position relative to ``candidates``, so the
    "never introduces an asset the user was not shown" guarantee is only as good
    as the caller's list. Callers pass the *rendered* slice — see
    :data:`MAX_RENDERED_CANDIDATES`.

    Args:
        text: The user's reply.
        candidates: The candidates recorded when the question was asked, in the
            order they were shown.

    Returns:
        The index into ``candidates`` the reply selects, or ``None`` when the
        reply names none of them or more than one.
    """
    if not candidates:
        return None

    def _sole(indices: list[int]) -> int | None:
        return indices[0] if len(indices) == 1 else None

    by_id = [i for i, c in enumerate(candidates) if _id_occurs_in(c.asset.id, text)]
    if by_id:
        return _sole(by_id)

    lowered = text.lower()
    by_name = [
        i for i, c in enumerate(candidates) if c.asset.name and c.asset.name.lower() in lowered
    ]
    if by_name:
        # Longest name wins among nested matches.
        names = {i: candidates[i].asset.name.lower() for i in by_name}
        by_name = [
            i
            for i in by_name
            if not any(names[i] != names[j] and names[i] in names[j] for j in by_name)
        ]
        return _sole(by_name)

    # Ordinal — only when the WHOLE reply is that ordinal, modulo articles and
    # politeness. A digit/word embedded in prose is describing the plant, not
    # picking from a list.
    reply_tokens = _tokenise(text)
    ordinal_tokens = reply_tokens & _ORDINALS.keys()
    if ordinal_tokens and (reply_tokens - ordinal_tokens) <= _ORDINAL_REPLY_STOPWORDS:
        positions = {_ORDINALS[token] for token in ordinal_tokens}
        if len(positions) > 1:
            return None
        position = positions.pop()
        return position - 1 if 1 <= position <= len(candidates) else None

    # Chinese ordinal — same whole-reply discipline, but matched by substring
    # because Chinese does not tokenise on whitespace.
    for word, position in _CN_ORDINALS.items():
        if word in text:
            rest = text.replace(word, "")
            rest = _PUNCT_RE.sub("", rest).strip()
            if rest == "" or all(ch in _CN_REPLY_GLUE for ch in rest):
                return position - 1 if 1 <= position <= len(candidates) else None

    # Bare index — only when the WHOLE reply is that number.
    bare = _PUNCT_RE.sub("", text).strip()
    if bare.isdigit():
        position = int(bare)
        if 1 <= position <= len(candidates):
            return position - 1

    # Bare Chinese numeral — whole reply is a single Chinese number.
    if bare in _CN_NUMERALS and 1 <= _CN_NUMERALS[bare] <= len(candidates):
        return _CN_NUMERALS[bare] - 1
    return None


class EntityResolver:
    """Resolves natural language references to assets in a plant.

    Uses a cascading strategy:
    1. Exact ID match (e.g. ``"P-201"``), whole-token anchored
    2. Name match (e.g. ``"cooling water pump"`` / ``"冷却水泵"``), including
       any curated ``Asset.aliases`` — the plant's own words for the machine,
       searched at the same authority as the registered name
    3. Location match (e.g. ``"building A"`` / ``"车间 A"``)
    4. Keyword match — verbatim token containment across all asset fields
       (no typo tolerance)

    Args:
        plant: The plant containing the asset registry.
    """

    def __init__(self, plant: Plant) -> None:
        self._plant = plant

    def resolve(self, text: str) -> list[ResolvedEntity]:
        """Resolve a natural language reference to zero or more assets.

        Args:
            text: User input that may reference an asset.

        Returns:
            List of :class:`ResolvedEntity` results, ordered by confidence
            (highest first). Empty if no matches found.
        """
        assets = self._plant.list_assets()
        if not assets:
            return []

        results: list[ResolvedEntity] = []

        # 1. Exact ID match — look for asset IDs embedded in the text as whole
        # tokens (``P-2`` must not match inside ``P-201``).
        for asset in assets:
            if _id_occurs_in(asset.id, text):
                results.append(ResolvedEntity(asset, confidence=1.0, match_reason="exact_id"))
                logger.debug(
                    "entity_resolved",
                    operation="resolve",
                    asset_id=asset.id,
                    match_reason="exact_id",
                )

        if results:
            return results

        # 2. Name match — check if the asset name appears in the text
        text_lower = text.lower()
        text_tokens = _tokenise(text)
        # Ordered query tokens and their adjacent pairs — used below to tell a
        # named trailing discriminator ("… circuit A") from a bare article.
        query_seq = _PUNCT_RE.sub(" ", text_lower).split()
        query_bigrams = set(pairwise(query_seq))
        for asset in assets:
            name_lower = asset.name.lower()
            # Check full name match
            if name_lower in text_lower:
                results.append(ResolvedEntity(asset, confidence=0.9, match_reason="name_match"))
            elif _alias_occurs_in(asset, text):
                # Curated aliases sit at NAME-level authority, deliberately —
                # a plant's own word for a machine is not a weaker signal than
                # the name in the registry, it is usually the stronger one.
                results.append(ResolvedEntity(asset, confidence=0.9, match_reason="alias_match"))
            else:
                # Check significant name words (skip short words)
                name_words = {w for w in name_lower.split() if len(w) > 2}
                overlap = name_words & text_tokens
                if overlap and len(overlap) >= len(name_words) * 0.5:
                    matched, total = len(overlap), len(name_words)
                    # Fold a trailing one/two-character token back into the
                    # score WITHOUT letting it become a false discriminator.
                    cleaned = _PUNCT_RE.sub(" ", name_lower).split()
                    if cleaned and len(cleaned[-1]) <= 2:
                        total += 1
                        if len(cleaned) >= 2 and (cleaned[-2], cleaned[-1]) in query_bigrams:
                            matched += 1
                    results.append(
                        ResolvedEntity(
                            asset,
                            confidence=round(0.7 * (matched / total), 2),
                            match_reason="name_keywords",
                        )
                    )

        # Chinese name matching: try matching Chinese characters in asset name.
        # Only when the space-based name stage found nothing — Chinese names have
        # no spaces, so the word-overlap logic above cannot see them.
        if not results:
            for asset in assets:
                name_lower = asset.name.lower()
                cn_chars_in_text = {c for c in text_lower if "\u4e00" <= c <= "\u9fff"}
                cn_chars_in_name = {c for c in name_lower if "\u4e00" <= c <= "\u9fff"}
                if cn_chars_in_text and cn_chars_in_name:
                    overlap = cn_chars_in_text & cn_chars_in_name
                    if len(overlap) >= 2:  # At least 2 Chinese chars match
                        score = len(overlap) / len(cn_chars_in_name)
                        results.append(
                            ResolvedEntity(
                                asset,
                                confidence=round(0.75 * score, 2),
                                match_reason="chinese_name_match",
                            )
                        )

        if results:
            results.sort(key=lambda r: r.confidence, reverse=True)
            return results

        # 3. Location match
        for asset in assets:
            if asset.location:
                loc_lower = asset.location.lower()
                loc_parts = re.split(r"[/\-,\s]+", loc_lower)
                # Keep every non-empty part, single characters included — plant
                # location strings put the discriminator in exactly those
                # (building letter, floor number, bay number).
                loc_parts = [p for p in loc_parts if p]
                overlap = set(loc_parts) & text_tokens
                if overlap:
                    score = len(overlap) / max(len(loc_parts), 1)
                    results.append(
                        ResolvedEntity(
                            asset,
                            confidence=round(0.6 * score, 2),
                            match_reason="location_match",
                        )
                    )
                else:
                    # Chinese location matching
                    cn_chars_in_text = {c for c in text_lower if "\u4e00" <= c <= "\u9fff"}
                    cn_chars_in_loc = {c for c in loc_lower if "\u4e00" <= c <= "\u9fff"}
                    if cn_chars_in_text and cn_chars_in_loc:
                        cn_overlap = cn_chars_in_text & cn_chars_in_loc
                        if len(cn_overlap) >= 1:  # At least 1 Chinese char matches
                            score = len(cn_overlap) / max(len(cn_chars_in_loc), 1)
                            results.append(
                                ResolvedEntity(
                                    asset,
                                    confidence=round(0.55 * score, 2),
                                    match_reason="chinese_location_match",
                                )
                            )

        if results:
            results.sort(key=lambda r: r.confidence, reverse=True)
            return results

        # 4. Keyword match — exact substring containment of each query token in
        # the asset's concatenated fields. No edit-distance or typo tolerance.
        for asset in assets:
            searchable = " ".join(
                [
                    asset.id,
                    asset.name,
                    asset.location,
                    asset.manufacturer,
                    asset.model,
                    asset.type.value,
                ]
            ).lower()

            text_tokens_list = [t for t in text_tokens if len(t) > 2]
            if not text_tokens_list:
                continue

            matches = sum(1 for token in text_tokens_list if token in searchable)
            if matches > 0:
                score = matches / len(text_tokens_list)
                results.append(
                    ResolvedEntity(
                        asset,
                        confidence=round(0.4 * score, 2),
                        match_reason="keyword_match",
                    )
                )

        results.sort(key=lambda r: r.confidence, reverse=True)
        return results
