"""Configurable transcription and conversation-intelligence provider interfaces.

The default local/demo provider is deterministic and makes no external network
calls. It is clearly labelled as a demo: the transcriber does not perform real
speech recognition, and the intelligence extractor only classifies and quotes
text that is actually present in the transcript. Every insight, suggestion and
recommendation therefore cites an exact transcript excerpt and nothing missing
is invented. A production deployment can implement the same interfaces with a
real ASR/LLM provider (with appropriate consent and data-handling controls).
"""
from __future__ import annotations

import calendar
import hashlib
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Optional

from . import config

INSIGHT_LABELS: dict[str, str] = {
    "customer_requirement": "Customer requirement",
    "sales_opportunity": "Sales opportunity",
    "product_enquiry": "Product/model enquiry",
    "stock_concern": "Stock availability concern",
    "pricing_objection": "Pricing objection",
    "competitor_mention": "Competitor mention",
    "payment_collection": "Payment / collection discussion",
    "order_interest": "Order interest",
    "customer_feedback": "Customer feedback",
    "commitment": "Agreed commitment",
    "follow_up": "Follow-up action/date",
}

FIELD_LABELS: dict[str, str] = {
    "outcome": "Visit outcome",
    "outcome_note": "Conversation note",
    "blocker": "Main blocker",
    "order_interest": "Order interest",
    "collection_discussion": "Collection discussion",
    "collection_note": "Collection note",
    "agreed_action": "Agreed action",
    "responsible_person": "Responsible person",
    "follow_up_date": "Follow-up date",
}

RECOMMENDATION_LABELS: dict[str, str] = {
    "pricing": "Pricing follow-up",
    "model_availability": "Model availability / stock follow-up",
    "payment_commitment": "Payment / collection commitment follow-up",
    "another_visit": "Another visit",
    "distributor_escalation": "Distributor escalation",
}

ANALYSIS_LIMITATION = (
    "AI-generated from the transcript only; may be incomplete or wrong. Every output cites a "
    "transcript excerpt. No order, payment or commitment is verified; the BDM must review, edit "
    "and confirm before saving."
)


@dataclass
class TranscriptionResult:
    transcript: str
    translation: str
    language: str
    language_label: str
    provider: str
    provider_label: str
    is_mock: bool


@dataclass
class InsightDraft:
    category: str
    text: str
    excerpt: str
    topic: Optional[str] = None


@dataclass
class FieldSuggestionDraft:
    field_name: str
    suggested_value: str
    rationale: str
    excerpt: str


@dataclass
class FollowUpRecommendationDraft:
    kind: str
    title: str
    detail: str
    rationale: str
    excerpt: str
    suggested_action: str
    suggested_responsible: str
    suggested_due_date: str


@dataclass
class AnalysisResult:
    summary: str
    insights: list[InsightDraft] = field(default_factory=list)
    suggestions: list[FieldSuggestionDraft] = field(default_factory=list)
    recommendations: list[FollowUpRecommendationDraft] = field(default_factory=list)
    limitation: str = ANALYSIS_LIMITATION


class TranscriptionProvider(ABC):
    """Convert captured conversation audio into transcript + English translation."""

    name: str = "base"
    label: str = "Base transcription provider"
    is_mock: bool = False

    @abstractmethod
    def transcribe(
        self,
        *,
        audio_bytes: bytes,
        mime_type: str,
        language_hint: Optional[str] = None,
        context: Optional[dict[str, Any]] = None,
    ) -> TranscriptionResult:
        raise NotImplementedError


class ConversationIntelligenceProvider(ABC):
    """Extract grounded insights, form suggestions and follow-up recommendations."""

    name: str = "base"
    label: str = "Base conversation intelligence provider"
    is_mock: bool = False

    @abstractmethod
    def analyze(
        self,
        *,
        transcript: str,
        translation: str,
        business_date: date,
        context: Optional[dict[str, Any]] = None,
    ) -> AnalysisResult:
        raise NotImplementedError


# ---------------------------------------------------------------------------
# Deterministic local/demo transcription provider
# ---------------------------------------------------------------------------

# Multi-topic Tamil / English / Tanglish demo conversation scenarios. Selection is
# deterministic from the uploaded audio hash so the same recording always maps to
# the same transcript in demo mode. The UI clearly labels this as demo output and
# lets the BDM edit the transcript before extraction.
MOCK_SCRIPTS: list[dict[str, str]] = [
    {
        "language": "ta-en",
        "language_label": "Tamil / English / Tanglish",
        "transcript": (
            "Shop owner: Vanakkam sir, iPhone 15 128GB stock eppo varum?\n"
            "BDM: Sir, iPhone 15 and iPhone 16 Pro stock is available from the distributor next week.\n"
            "Shop owner: Customers are asking for iPhone 16 Pro demo unit and exchange offer.\n"
            "Shop owner: Your price is high compared to Samsung S24; competitor gives 5000 rupee discount and better margin.\n"
            "BDM: We can share a special scheme and display support for the new models.\n"
            "Shop owner: I am interested in ordering 5 units of iPhone 15 if the price is better.\n"
            "Shop owner: I will pay the pending collection of 25000 on 5 August 2026.\n"
            "BDM: I will follow up on 5 August 2026 about stock availability and payment commitment.\n"
            "Shop owner: Please send the price list to 9845012345."
        ),
        "translation": (
            "Shop owner: Hello sir, when will iPhone 15 128GB stock arrive?\n"
            "BDM: Sir, iPhone 15 and iPhone 16 Pro stock is available from the distributor next week.\n"
            "Shop owner: Customers are asking for an iPhone 16 Pro demo unit and exchange offer.\n"
            "Shop owner: Your price is high compared to Samsung S24; the competitor gives a 5000 rupee discount and better margin.\n"
            "BDM: We can share a special scheme and display support for the new models.\n"
            "Shop owner: I am interested in ordering 5 units of iPhone 15 if the price is better.\n"
            "Shop owner: I will pay the pending collection of 25000 on 5 August 2026.\n"
            "BDM: I will follow up on 5 August 2026 about stock availability and payment commitment.\n"
            "Shop owner: Please send the price list to 9845012345."
        ),
    },
    {
        "language": "ta-en",
        "language_label": "Tamil / English / Tanglish",
        "transcript": (
            "BDM: Vanakkam sir, how are iPhone sales this week?\n"
            "Shop owner: Sales are slow this week and customers ask for iPhone 16 Pro.\n"
            "Shop owner: Stock is not available and there is no display unit in the shop.\n"
            "Shop owner: Price is too high compared to competitor Samsung offers and margin is very low.\n"
            "BDM: I will check distributor stock availability and share price details.\n"
            "Shop owner: No order now; maybe another visit next week."
        ),
        "translation": (
            "BDM: Hello sir, how are iPhone sales this week?\n"
            "Shop owner: Sales are slow this week and customers ask for iPhone 16 Pro.\n"
            "Shop owner: Stock is not available and there is no display unit in the shop.\n"
            "Shop owner: Price is too high compared to competitor Samsung offers and margin is very low.\n"
            "BDM: I will check distributor stock availability and share price details.\n"
            "Shop owner: No order now; maybe another visit next week."
        ),
    },
    {
        "language": "ta-en",
        "language_label": "Tamil / English / Tanglish",
        "transcript": (
            "Shop owner: Last month payment of 30000 is pending and I will pay 10000 on 8 August 2026.\n"
            "Shop owner: The remaining balance will be paid after the next billing settlement.\n"
            "BDM: I will escalate the pending collection to the distributor accounts team.\n"
            "Shop owner: Please confirm iPhone 16 Pro availability and share the new price list on WhatsApp.\n"
            "Shop owner: Arrange a demo unit for iPhone 16 because customers are waiting for it.\n"
            "BDM: I will visit again on 6 August 2026 with the price list.\n"
            "Shop owner: I will place an order for 3 units of iPhone 16 if the demo unit is available."
        ),
        "translation": (
            "Shop owner: Last month's payment of 30000 is pending and I will pay 10000 on 8 August 2026.\n"
            "Shop owner: The remaining balance will be paid after the next billing settlement.\n"
            "BDM: I will escalate the pending collection to the distributor accounts team.\n"
            "Shop owner: Please confirm iPhone 16 Pro availability and share the new price list on WhatsApp.\n"
            "Shop owner: Arrange a demo unit for iPhone 16 because customers are waiting for it.\n"
            "BDM: I will visit again on 6 August 2026 with the price list.\n"
            "Shop owner: I will place an order for 3 units of iPhone 16 if the demo unit is available."
        ),
    },
]


def select_mock_script_index(audio_bytes: bytes) -> int:
    digest = hashlib.sha256(audio_bytes).digest()
    return int.from_bytes(digest[:4], "big") % len(MOCK_SCRIPTS)


class MockTranscriptionProvider(TranscriptionProvider):
    name = "mock"
    label = "Deterministic local demo transcriber — not real speech recognition"
    is_mock = True

    def transcribe(
        self,
        *,
        audio_bytes: bytes,
        mime_type: str,
        language_hint: Optional[str] = None,
        context: Optional[dict[str, Any]] = None,
    ) -> TranscriptionResult:
        index = select_mock_script_index(audio_bytes)
        script = MOCK_SCRIPTS[index]
        return TranscriptionResult(
            transcript=script["transcript"],
            translation=script["translation"],
            language=script["language"] if not language_hint else language_hint,
            language_label=script["language_label"],
            provider=self.name,
            provider_label=self.label,
            is_mock=True,
        )


# ---------------------------------------------------------------------------
# Deterministic rule-based intelligence provider
# ---------------------------------------------------------------------------

_SPEAKER_RE = re.compile(r"^\s*(Shop owner|Owner|Customer|BDM)\s*:\s*", re.IGNORECASE)
_PRODUCT_RE = re.compile(
    r"\biPhone\s?(?:\d{1,2})(?:\s?(?:Pro\s?Max|Pro|Plus|mini))?\b", re.IGNORECASE
)
_COMPETITOR_RE = re.compile(
    r"\b(Samsung|OnePlus|One Plus|Xiaomi|Redmi|Vivo|Oppo|Realme|Google Pixel|Pixel)\b",
    re.IGNORECASE,
)
_MONTHS = {name.casefold(): idx for idx, name in enumerate(calendar.month_name) if name}
_MONTHS.update({name.casefold(): idx for idx, name in enumerate(calendar.month_abbr) if name})
_WEEKDAYS = {
    name.casefold(): idx for idx, name in enumerate(calendar.day_name)
}


@dataclass
class _Segment:
    speaker: Optional[str]
    text: str

    @property
    def lower(self) -> str:
        return self.text.casefold()


def _extract_segments(transcript: str) -> list[_Segment]:
    segments: list[_Segment] = []
    for raw_line in transcript.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        speaker: Optional[str] = None
        remainder = line
        match = _SPEAKER_RE.match(line)
        if match:
            speaker = match.group(1)
            if speaker.lower() in {"owner", "customer"}:
                speaker = "Shop owner"
            else:
                speaker = speaker.upper() if speaker.lower() == "bdm" else speaker
            remainder = line[match.end() :].strip()
        # Split sentence-like chunks while keeping exact substrings.
        chunks = re.split(r"(?<=[.?!])\s+|;\s+", remainder)
        for chunk in chunks:
            cleaned = chunk.strip()
            if cleaned and cleaned in transcript:
                segments.append(_Segment(speaker=speaker, text=cleaned))
    return segments


def _product_topics(text: str) -> list[str]:
    seen: list[str] = []
    for match in _PRODUCT_RE.finditer(text):
        value = re.sub(r"\s+", " ", match.group(0)).strip()
        value = re.sub(r"^iphone", "iPhone", value, flags=re.IGNORECASE)
        value = re.sub(r"\bpro\b", "Pro", value, flags=re.IGNORECASE)
        value = re.sub(r"\bpro\s+max\b", "Pro Max", value, flags=re.IGNORECASE)
        value = re.sub(r"\bplus\b", "Plus", value, flags=re.IGNORECASE)
        if value not in seen:
            seen.append(value)
    return seen


def _competitor_topics(text: str) -> list[str]:
    seen: list[str] = []
    for match in _COMPETITOR_RE.finditer(text):
        raw = re.sub(r"\s+", " ", match.group(0)).strip()
        lower = raw.casefold()
        if lower == "one plus":
            raw = "OnePlus"
        elif lower.startswith("oneplus"):
            raw = "OnePlus"
        elif lower == "redmi":
            raw = "Redmi"
        elif lower == "pixel" or lower == "google pixel":
            raw = "Google Pixel"
        else:
            raw = raw[:1].upper() + raw[1:]
        if raw not in seen:
            seen.append(raw)
    return seen


def _classify_segment(segment: _Segment) -> list[tuple[str, Optional[str]]]:
    """Return list of (category, topic) detected in this exact transcript segment."""
    text = segment.text
    lower = segment.lower
    categories: list[tuple[str, Optional[str]]] = []
    products = _product_topics(text)
    competitors = _competitor_topics(text)

    competitor_mention = bool(competitors) or "competitor" in lower
    pricing = any(
        token in lower
        for token in (
            "price",
            "rate",
            "costly",
            "expensive",
            "too high",
            "high compared",
            "discount",
            "margin",
            "scheme",
            "better price",
            "price list",
        )
    )
    stock = any(
        token in lower
        for token in (
            "stock",
            "available",
            "availability",
            "supply",
            "display unit",
            "out of stock",
            "units available",
        )
    )
    payment = any(
        token in lower
        for token in (
            "payment",
            "pending",
            "outstanding",
            "collection",
            "pay ",
            "will pay",
            "paid",
            "balance",
            "dues",
            "settlement",
            "credit",
        )
    )
    order = any(
        token in lower
        for token in (
            "order",
            "ordering",
            "interested",
            "buy",
            "purchase",
            "confirm order",
            "place an order",
        )
    )
    commitment = any(
        token in lower
        for token in (
            "i will ",
            "we will ",
            "will pay",
            "will place",
            "will confirm",
            "will visit",
            "will follow up",
            "will escalate",
            "agreed",
            "promise",
            "commit",
        )
    )
    follow_up = any(
        token in lower
        for token in (
            "follow up",
            "visit again",
            "another visit",
            "next visit",
            "next week",
            "call me",
            "call back",
            "share the price list",
            "share price",
            "send the price list",
        )
    )
    feedback = any(
        token in lower
        for token in (
            "sales are",
            "sales is",
            "sales slow",
            "customers are asking",
            "customers ask",
            "customers are waiting",
            "customers waiting",
            "demand",
            "feedback",
            "exchange offer",
            "margin is very low",
        )
    )
    requirement = any(
        token in lower
        for token in (
            "please",
            "arrange",
            "need",
            "require",
            "asking for",
            "asked for",
            "share the",
            "send the",
            "confirm",
            "waiting for",
        )
    )

    if competitor_mention:
        categories.append(("competitor_mention", competitors[0] if competitors else "Competitor"))
    if pricing:
        categories.append(("pricing_objection", None))
    if stock:
        categories.append(("stock_concern", products[0] if products else None))
    if products:
        categories.append(("product_enquiry", products[0]))
    if payment:
        categories.append(("payment_collection", None))
    if order:
        categories.append(("order_interest", None))
    if commitment:
        categories.append(("commitment", None))
    if follow_up:
        categories.append(("follow_up", None))
    if feedback:
        categories.append(("customer_feedback", None))
    if requirement:
        categories.append(("customer_requirement", None))
    if (order and "no order" not in lower) or any(
        token in lower
        for token in (
            "interested in ordering",
            "place an order",
            "customers are asking",
            "customers are waiting",
            "customers ask for",
        )
    ):
        if "no order" not in lower:
            categories.append(("sales_opportunity", products[0] if products else None))
    return categories


def _format_insight_text(category: str, text: str, topic: Optional[str]) -> str:
    label = INSIGHT_LABELS.get(category, category.replace("_", " ").title())
    if topic and category in {"product_enquiry", "competitor_mention"}:
        return f"{label} ({topic}): {text}"
    return f"{label}: {text}"


def _truncate(value: str, limit: int) -> str:
    cleaned = " ".join(value.split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1].rstrip() + "…"


def _parse_date_phrase(text: str, business_date: date) -> Optional[date]:
    lower = text.casefold()
    # ISO date
    iso = re.search(r"\b(20\d{2})-(\d{2})-(\d{2})\b", text)
    if iso:
        try:
            return date(int(iso.group(1)), int(iso.group(2)), int(iso.group(3)))
        except ValueError:
            pass
    # 5 August 2026
    m = re.search(
        r"\b(\d{1,2})\s+(January|February|March|April|May|June|July|August|September|October|November|December)"
        r"\s+(\d{4})\b",
        text,
        re.IGNORECASE,
    )
    if m:
        try:
            return date(int(m.group(3)), _MONTHS[m.group(2).casefold()], int(m.group(1)))
        except (ValueError, KeyError):
            pass
    # 5 August (assume the business year; roll forward if already past)
    m = re.search(
        r"\b(\d{1,2})\s+(January|February|March|April|May|June|July|August|September|October|November|December)\b",
        text,
        re.IGNORECASE,
    )
    if m:
        try:
            month = _MONTHS[m.group(2).casefold()]
            candidate = date(business_date.year, month, int(m.group(1)))
            if candidate < business_date:
                candidate = date(business_date.year + 1, month, int(m.group(1)))
            return candidate
        except (ValueError, KeyError):
            pass
    if "next week" in lower:
        return business_date + timedelta(days=7)
    weekday = re.search(
        r"\b(?:next\s+|on\s+)?(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\b",
        text,
        re.IGNORECASE,
    )
    if weekday:
        target = _WEEKDAYS[weekday.group(1).casefold()]
        delta = (target - business_date.weekday()) % 7
        if delta == 0:
            delta = 7
        return business_date + timedelta(days=delta)
    return None


class RuleBasedIntelligenceProvider(ConversationIntelligenceProvider):
    name = "mock"
    label = "Deterministic local rule-based demo analysis — not a production LLM"
    is_mock = True

    def analyze(
        self,
        *,
        transcript: str,
        translation: str,
        business_date: date,
        context: Optional[dict[str, Any]] = None,
    ) -> AnalysisResult:
        segments = _extract_segments(transcript)
        raw_insights: list[InsightDraft] = []
        seen: set[tuple[str, str]] = set()
        for segment in segments:
            for category, topic in _classify_segment(segment):
                key = (category, segment.text)
                if key in seen:
                    continue
                seen.add(key)
                raw_insights.append(
                    InsightDraft(
                        category=category,
                        text=_format_insight_text(category, segment.text, topic),
                        excerpt=segment.text,
                        topic=topic,
                    )
                )

        # Stable, readable ordering by category priority.
        order = list(INSIGHT_LABELS.keys())
        raw_insights.sort(key=lambda item: (order.index(item.category) if item.category in order else 99))

        # Build grounded summary from extracted items only.
        if not raw_insights:
            summary = "No clear business insights were detected in the transcript."
        else:
            labels: list[str] = []
            for item in raw_insights:
                label = INSIGHT_LABELS.get(item.category, item.category)
                if label not in labels:
                    labels.append(label)
            key_points = []
            used_categories: set[str] = set()
            for item in raw_insights:
                if item.category in used_categories:
                    continue
                used_categories.add(item.category)
                key_points.append(f"{INSIGHT_LABELS[item.category]}: {item.excerpt}")
                if len(key_points) == 3:
                    break
            summary = "Transcript covers " + ", ".join(labels[:5]) + ". Key points: " + " | ".join(key_points)

        suggestions = self._build_suggestions(segments, raw_insights, business_date)
        recommendations = self._build_recommendations(segments, raw_insights, business_date)
        return AnalysisResult(
            summary=summary,
            insights=raw_insights,
            suggestions=suggestions,
            recommendations=recommendations,
            limitation=ANALYSIS_LIMITATION,
        )

    # -- field suggestions -------------------------------------------------
    def _build_suggestions(
        self,
        segments: list[_Segment],
        insights: list[InsightDraft],
        business_date: date,
    ) -> list[FieldSuggestionDraft]:
        suggestions: list[FieldSuggestionDraft] = []

        def add(field_name: str, value: str, rationale: str, excerpt: str, limit: int) -> None:
            cleaned = _truncate(value, limit)
            if not cleaned:
                return
            suggestions.append(
                FieldSuggestionDraft(
                    field_name=field_name,
                    suggested_value=cleaned,
                    rationale=rationale,
                    excerpt=excerpt,
                )
            )

        def first_insight(*categories: str) -> Optional[InsightDraft]:
            for category in categories:
                for item in insights:
                    if item.category == category:
                        return item
            return None

        if segments:
            add(
                "outcome",
                "conversation_completed",
                "Transcript contains a recorded conversation; BDM must confirm the outcome.",
                segments[0].text,
                60,
            )

        blocker_insight = first_insight(
            "pricing_objection", "stock_concern", "competitor_mention", "payment_collection"
        )
        if blocker_insight is not None:
            add(
                "blocker",
                blocker_insight.text.replace(
                    INSIGHT_LABELS.get(blocker_insight.category, "") + ": ", "", 1
                ),
                "Derived from the quoted transcript excerpt; BDM must confirm the main blocker.",
                blocker_insight.excerpt,
                300,
            )

        # Order interest mapping from explicit order-related segments.
        order_segments = [s for s in segments if _classify_segment_has(s, "order_interest")]
        if order_segments:
            chosen = order_segments[0]
            for candidate in order_segments:
                if "no order" in candidate.lower:
                    chosen = candidate
                    break
            lower = chosen.lower
            if any(
                token in lower
                for token in ("no order", "not interested", "no need", "won't order", "will not order", "order illa")
            ):
                value = "not_interested"
            elif any(token in lower for token in (" if ", "when ", "after ", "subject to", "depends")):
                value = "needs_follow_up"
            elif any(token in lower for token in ("interested", "place an order", "ordering", "will order", "buy")):
                value = "interested"
            else:
                value = "needs_follow_up"
            add(
                "order_interest",
                value,
                "Mapped from explicit order/interest wording in the quoted excerpt; " + value.replace("_", " ") + ". Not a fulfilled order.",
                chosen.text,
                30,
            )

        payment_insight = first_insight("payment_collection")
        if payment_insight is not None:
            lower = payment_insight.text.casefold()
            if any(
                token in lower
                for token in ("will pay", "will place", "on ", "pending", "balance", "settlement", "pay ")
            ):
                collection_value = "discussed_follow_up_needed"
            else:
                collection_value = "discussed_no_commitment"
            add(
                "collection_discussion",
                collection_value,
                "Based on payment/collection wording in the quoted excerpt; not verified payment and no balance is calculated.",
                payment_insight.excerpt,
                40,
            )
            add(
                "collection_note",
                f'Collection mentioned in transcript: "{payment_insight.excerpt}" Not verified payment; BDM must confirm.',
                "Grounded in the quoted collection excerpt; this is discussion context only, not a verified payment.",
                payment_insight.excerpt,
                500,
            )

        # Agreed action + responsible person from explicit commitment/follow-up segments.
        action_candidates = [s for s in segments if _classify_segment_has(s, "commitment") or _classify_segment_has(s, "follow_up")]
        if action_candidates:
            # Prefer a sentence with an explicit action/date over a generic follow-up mention.
            chosen = action_candidates[0]
            for candidate in action_candidates:
                lower = candidate.lower
                if any(
                    token in lower
                    for token in ("follow up", "visit again", "will pay", "will place", "will visit", "will escalate")
                ):
                    chosen = candidate
                    break
            add(
                "agreed_action",
                chosen.text,
                "Explicit commitment/action wording quoted from the transcript; BDM must edit/confirm.",
                chosen.text,
                300,
            )
            speaker = (chosen.speaker or "").strip()
            if speaker:
                responsible = "BDM" if speaker.upper() == "BDM" else "Outlet owner"
                add(
                    "responsible_person",
                    responsible,
                    f"Speaker labelled '{speaker}' made this commitment; edit with the actual person/role.",
                    chosen.text,
                    120,
                )

        # Follow-up date parsed only from explicit date phrases in the transcript.
        # Prefer an explicit calendar date over relative phrases like "next week".
        explicit_date_re = re.compile(
            r"\b(?:\d{1,2}\s+(?:january|february|march|april|may|june|july|august|"
            r"september|october|november|december)|20\d{2}-\d{2}-\d{2})\b",
            re.IGNORECASE,
        )
        date_candidates: list[tuple[int, date, _Segment]] = []
        for segment in segments:
            parsed = _parse_date_phrase(segment.text, business_date)
            if parsed is not None and parsed >= business_date:
                rank = 0 if explicit_date_re.search(segment.text) else 1
                date_candidates.append((rank, parsed, segment))
        if date_candidates:
            date_candidates.sort(key=lambda item: item[0])
            _, parsed, chosen_date_segment = date_candidates[0]
            add(
                "follow_up_date",
                parsed.isoformat(),
                f'Date phrase found in transcript: "{chosen_date_segment.text}"',
                chosen_date_segment.text,
                10,
            )

        # Conversation note from quoted transcript points only.
        if segments:
            chosen_insights: list[InsightDraft] = []
            seen_categories: set[str] = set()
            for category in (
                "pricing_objection",
                "stock_concern",
                "product_enquiry",
                "payment_collection",
                "order_interest",
                "commitment",
                "follow_up",
                "customer_feedback",
            ):
                item = first_insight(category)
                if item is not None and item.category not in seen_categories:
                    chosen_insights.append(item)
                    seen_categories.add(item.category)
                if len(chosen_insights) >= 4:
                    break
            if chosen_insights:
                note = "Transcript points: " + " | ".join(
                    f'"{item.excerpt}"' for item in chosen_insights
                )
                add(
                    "outcome_note",
                    note,
                    "Composed from exact quoted transcript excerpts; BDM must review/edit before saving.",
                    chosen_insights[0].excerpt,
                    1000,
                )

        return suggestions

    # -- follow-up recommendations ----------------------------------------
    def _build_recommendations(
        self,
        segments: list[_Segment],
        insights: list[InsightDraft],
        business_date: date,
    ) -> list[FollowUpRecommendationDraft]:
        recommendations: list[FollowUpRecommendationDraft] = []
        if not insights:
            return recommendations

        def first_insight(category: str) -> Optional[InsightDraft]:
            return next((item for item in insights if item.category == category), None)

        def due_for(default_days: int, excerpt: str) -> tuple[str, str]:
            parsed = _parse_date_phrase(excerpt, business_date)
            if parsed is not None and parsed >= business_date:
                return parsed.isoformat(), "Date phrase from the quoted transcript excerpt."
            return (
                (business_date + timedelta(days=default_days)).isoformat(),
                f"No explicit date found; {default_days}-day suggested date relative to the demo business date.",
            )

        def add(
            kind: str,
            title: str,
            detail: str,
            rationale: str,
            excerpt: str,
            action: str,
            default_days: int,
            responsible: str = "BDM",
        ) -> None:
            due_date, due_note = due_for(default_days, excerpt)
            recommendations.append(
                FollowUpRecommendationDraft(
                    kind=kind,
                    title=title,
                    detail=detail,
                    rationale=f"{rationale} {due_note}",
                    excerpt=excerpt,
                    suggested_action=_truncate(action, 300),
                    suggested_responsible=responsible,
                    suggested_due_date=due_date,
                )
            )

        pricing = first_insight("pricing_objection")
        if pricing is not None:
            add(
                "pricing",
                "Address pricing objection",
                "The conversation included a pricing objection or pricing sensitivity. Review applicable pricing/scheme options before committing anything.",
                "Grounded in the quoted pricing objection.",
                pricing.excerpt,
                "Discuss the pricing objection with the outlet and share applicable pricing/scheme options for review",
                3,
            )

        stock = first_insight("stock_concern")
        product = first_insight("product_enquiry")
        model_insight = stock or product
        if model_insight is not None:
            topics = sorted(
                {
                    item.topic
                    for item in insights
                    if item.category in {"product_enquiry", "stock_concern"} and item.topic
                }
            )
            topic_text = ", ".join(topics) if topics else "the mentioned models"
            add(
                "model_availability",
                "Update model availability / stock position",
                f"Transcript mentions model/stock demand ({topic_text}). Confirm actual availability before promising stock.",
                "Grounded in the quoted model/stock excerpt.",
                model_insight.excerpt,
                f"Confirm stock availability for {topic_text} and share an update with the outlet",
                2,
            )

        payment = first_insight("payment_collection")
        if payment is not None:
            add(
                "payment_commitment",
                "Follow up on payment / collection discussion",
                "The conversation mentioned payment or collection. Record it as a discussion only; it is not verified payment.",
                "Grounded in the quoted payment/collection excerpt.",
                payment.excerpt,
                "Follow up on the stated payment/collection commitment with the outlet (not verified payment)",
                2,
            )

        competitor = first_insight("competitor_mention")
        escalation_excerpt = None
        escalation_kind = None
        if payment is not None and any(
            "escalat" in s.lower and "distributor" in s.lower for s in segments
        ):
            escalation_excerpt = next(
                s.text
                for s in segments
                if "escalat" in s.lower and "distributor" in s.lower
            )
            escalation_kind = "collection"
        elif competitor is not None:
            escalation_excerpt = competitor.excerpt
            escalation_kind = "competitor"
        if escalation_excerpt is not None:
            if escalation_kind == "collection":
                title = "Escalate collection with distributor accounts team"
                detail = "The transcript mentions escalating a pending collection to the distributor accounts team. This is a proposed escalation, not evidence of payment."
                action = "Escalate the pending collection discussion with the distributor accounts team"
            else:
                title = "Share competitor / pricing feedback with distributor"
                detail = "The transcript mentions competitor pricing or offers. Share the feedback with the distributor team for review."
                action = "Share competitor pricing/scheme feedback with the distributor team"
            add(
                "distributor_escalation",
                title,
                detail,
                "Grounded in the quoted transcript excerpt; escalation must be approved by the BDM.",
                escalation_excerpt,
                action,
                3,
            )

        follow_up = first_insight("follow_up") or first_insight("commitment")
        order = first_insight("order_interest")
        if follow_up is not None or order is not None:
            excerpt_source = (follow_up or order).excerpt
            # Prefer a segment explicitly mentioning another visit / follow-up date.
            for segment in segments:
                lower = segment.lower
                if "next week" in lower or "another visit" in lower or "visit again" in lower or "follow up" in lower:
                    excerpt_source = segment.text
                    break
            add(
                "another_visit",
                "Plan another visit",
                "The conversation indicates a need to continue the discussion (follow-up action or unresolved order interest).",
                "Grounded in the quoted follow-up/order excerpt.",
                excerpt_source,
                "Plan another visit to continue the discussion and confirm the next step",
                7,
            )

        return recommendations[:6]


def _classify_segment_has(segment: _Segment, category: str) -> bool:
    return any(cat == category for cat, _ in _classify_segment(segment))


# ---------------------------------------------------------------------------
# Provider factory (configurable; deterministic mock is the local default)
# ---------------------------------------------------------------------------

_TRANSCRIPTION_PROVIDERS: dict[str, type[TranscriptionProvider]] = {
    "mock": MockTranscriptionProvider,
}
_INTELLIGENCE_PROVIDERS: dict[str, type[ConversationIntelligenceProvider]] = {
    "mock": RuleBasedIntelligenceProvider,
}


def register_transcription_provider(
    name: str, provider_cls: type[TranscriptionProvider]
) -> None:
    _TRANSCRIPTION_PROVIDERS[name.strip().lower()] = provider_cls


def register_intelligence_provider(
    name: str, provider_cls: type[ConversationIntelligenceProvider]
) -> None:
    _INTELLIGENCE_PROVIDERS[name.strip().lower()] = provider_cls


def get_transcription_provider() -> TranscriptionProvider:
    name = config.get_transcription_provider_name()
    provider_cls = _TRANSCRIPTION_PROVIDERS.get(name)
    if provider_cls is None:
        raise RuntimeError(
            f"Configured transcription provider '{name}' is not available. "
            f"Available providers: {', '.join(sorted(_TRANSCRIPTION_PROVIDERS))}."
        )
    return provider_cls()


def get_intelligence_provider() -> ConversationIntelligenceProvider:
    name = config.get_intelligence_provider_name()
    provider_cls = _INTELLIGENCE_PROVIDERS.get(name)
    if provider_cls is None:
        raise RuntimeError(
            f"Configured conversation intelligence provider '{name}' is not available. "
            f"Available providers: {', '.join(sorted(_INTELLIGENCE_PROVIDERS))}."
        )
    return provider_cls()
