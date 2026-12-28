"""Central configuration for the field visit workflow.

Everything here is a *proposed demo configuration*, not supplied business policy.
It keeps outlet QR payloads, outcome options, conversation prompt templates and
evidence wording in one place so the API and UI stay aligned.
"""
from __future__ import annotations

from typing import Any, Optional

QR_PREFIX = "VC1|OUTLET|"

RECORDING_CONSENT_VERSION = "demo-consent-v1"
RECORDING_CONSENT_TEXT = (
    "I confirm that I informed the shopkeeper/participant that this conversation will be "
    "recorded on this device for visit follow-up and manager review, and that they gave "
    "explicit consent before recording started. Recording can be stopped or deleted at any time."
)
RECORDING_NOTICE = (
    "Conversation audio is optional and recorded only after explicit consent. Audio is stored "
    "privately on the local server, is never sent to an external service by this demo, and is "
    "transcribed with a clearly labelled deterministic local demo provider. A recording, "
    "transcript or AI output is supporting context only and is not proof of attendance, "
    "a sale, a payment or authenticity."
)
TRANSCRIPTION_PROVIDER_LABEL = (
    "Deterministic local demo transcriber — not real speech recognition"
)
INTELLIGENCE_PROVIDER_LABEL = (
    "Deterministic local rule-based demo analysis — not a production LLM"
)

AI_LIMITATIONS: list[str] = [
    "AI transcriptions, translations, insights, suggestions and follow-up recommendations are AI-generated and may be incomplete or wrong. They are not verified facts.",
    "In the local demo configuration the transcription provider is deterministic and does not perform real speech recognition. The BDM must review and edit the transcript before relying on it.",
    "Every extracted insight, field suggestion and follow-up recommendation cites a transcript excerpt; missing information is not invented and no order, payment or commitment is verified.",
    "AI field suggestions are applied only after BDM review/edit/acceptance. BDM-confirmed visit fields are stored separately from AI suggestions.",
    "Recordings and transcripts are private to the owning demo BDM and authorised manager view; demo authentication headers are spoofable and are not production access control.",
    "Phone numbers and email addresses are automatically masked in stored transcripts/translations where PII redaction is enabled.",
]

CONVERSATION_TEMPLATE_ID = "proposed-field-visit-v1"
CONVERSATION_TEMPLATE_NAME = "Proposed field-visit conversation template"
CONVERSATION_TEMPLATE_NOTICE = (
    "Proposed demo conversation template configured in backend/app/workflow_config.py. "
    "It is not supplied business policy and uses only stored outlet/billing facts."
)

WORKFLOW_OUTCOMES: list[dict[str, Any]] = [
    {
        "value": "conversation_completed",
        "label": "Conversation completed",
        "description": "You spoke with the owner or decision-maker and captured the discussion.",
        "requires_conversation": True,
    },
    {
        "value": "owner_unavailable",
        "label": "Owner unavailable",
        "description": "The outlet was reachable but the owner/decision-maker was not available.",
        "requires_conversation": False,
    },
    {
        "value": "shop_closed",
        "label": "Shop closed",
        "description": "The outlet was closed when you arrived.",
        "requires_conversation": False,
    },
    {
        "value": "visit_not_completed",
        "label": "Visit could not be completed",
        "description": "The visit stopped for another reason (for example access or safety).",
        "requires_conversation": False,
    },
]

OUTCOME_LABELS = {item["value"]: item["label"] for item in WORKFLOW_OUTCOMES}

ORDER_INTEREST_OPTIONS: list[dict[str, str]] = [
    {
        "value": "interested",
        "label": "Interested",
        "description": "Owner expressed interest; this is interest, not a fulfilled order.",
    },
    {
        "value": "needs_follow_up",
        "label": "Needs follow-up",
        "description": "Interest is unclear or depends on a later check.",
    },
    {
        "value": "not_interested",
        "label": "Not interested",
        "description": "Owner declined for now.",
    },
    {
        "value": "not_discussed",
        "label": "Not discussed",
        "description": "Order interest was not discussed in this conversation.",
    },
]
ORDER_INTEREST_LABELS = {item["value"]: item["label"] for item in ORDER_INTEREST_OPTIONS}

COLLECTION_DISCUSSION_OPTIONS: list[dict[str, str]] = [
    {
        "value": "not_discussed",
        "label": "Not discussed",
        "description": "Collection was not discussed in this conversation.",
    },
    {
        "value": "discussed_no_commitment",
        "label": "Discussed — no commitment recorded",
        "description": "Collection was discussed. This does not verify any payment.",
    },
    {
        "value": "discussed_follow_up_needed",
        "label": "Discussed — follow-up needed",
        "description": "Collection needs a later discussion. No outstanding amount is calculated.",
    },
]
COLLECTION_DISCUSSION_LABELS = {
    item["value"]: item["label"] for item in COLLECTION_DISCUSSION_OPTIONS
}

GLOBAL_LIMITATIONS: list[str] = [
    "Static outlet QR labels and optional browser location are supporting signals only; neither proves a conversation occurred or that the BDM was physically present.",
    "Conversation fields and visit outcomes are self-reported demo records and are not proof of attendance.",
    "Live camera photos and server hashing are supporting evidence only. A browser camera cannot prevent every image injection or replay attempt, and hashing does not detect all edited or reused images; duplicate matches are review flags, not fraud findings.",
    "Each photo location is a single device-reported GPS reading (no continuous tracking). Approximate proximity uses Haversine distance and reported accuracy; GPS cannot distinguish neighbouring outlets sharing a wall, and being outside a threshold is a review flag, not proof of fraud.",
    "Shopkeeper OTP acknowledgement in this demo uses a local simulated provider only. No real SMS or WhatsApp message was sent and no real phone number was contacted; a simulated acknowledgement is not a real independent owner acknowledgement.",
    "The demo business date is used for planning and follow-up dates; evidence capture and server receipt timestamps use the actual server clock and are labelled separately.",
    "Order interest is not a fulfilled order or confirmed sale.",
    "Collection discussion is not verified payment, and no outstanding balance is calculated because the source data contains no receivables records.",
    "Imported historical visits remain separate, self-reported records and are not modified by this workflow.",
    "Conversation recordings, transcripts, AI insights and AI suggestions are supporting context only; they are not proof of attendance, a conversation, a sale, a payment or authenticity. AI outputs require BDM review and confirmation.",
]

QR_LABEL_NOTE = (
    "Static outlet label for this demo. Matching the label confirms which outlet's label was "
    "used; it is not proof of a conversation or physical presence."
)
MANUAL_CONFIRMATION_NOTE = (
    "Use when the QR label or camera is unavailable. The reason is stored as a self-reported "
    "manual confirmation and is not independent verification."
)

# Per-outlet-type check, inserted as the third of at most five prompts.
_TYPE_CHECKS: dict[str, tuple[str, str]] = {
    "General Trade": (
        "general_trade_check",
        "General Trade check: confirm counter/shelf visibility, competitor schemes and stock cover for fast-moving iPhone models.",
    ),
    "Mobile Specialist": (
        "mobile_specialist_check",
        "Mobile Specialist check: confirm demo units, accessory attach, trade-in handling and display stock for current iPhone models.",
    ),
    "Premium Reseller": (
        "premium_reseller_check",
        "Premium Reseller check: confirm premium display, latest launch availability, customer waiting list and staff demo readiness.",
    ),
    "Multi-Yard": (
        "multi_yard_check",
        "Multi-Yard check: confirm stock split across counters, bulk-buyer follow-up and replenishment timing.",
    ),
}

_FALLBACK_TYPE_CHECK = (
    "outlet_type_check",
    "Confirm the outlet format, current iPhone stock and who decides purchases at this outlet.",
)


def qr_payload_for(outlet_code: str) -> str:
    return f"{QR_PREFIX}{outlet_code}"


def parse_qr_payload(payload: str) -> Optional[str]:
    """Return the outlet code from a valid Visit Companion payload, else None."""
    cleaned = (payload or "").strip()
    if not cleaned.startswith(QR_PREFIX):
        return None
    code = cleaned[len(QR_PREFIX) :].strip()
    if not code or any(ch.isspace() for ch in code):
        return None
    return code


def _billing_phrase(
    *,
    has_recorded_billing: bool,
    latest_month: Optional[str],
    latest_units: Optional[int],
    latest_value: Optional[int],
    recorded_month_count: int,
    supplied_month_count: int,
    comparison_state: Optional[str],
    comparison_text: Optional[str],
) -> str:
    if has_recorded_billing and latest_month is not None:
        base = (
            f"latest recorded billing month {latest_month} shows {latest_units} units / "
            f"₹{int(latest_value or 0):,} across {recorded_month_count} of "
            f"{supplied_month_count} supplied months"
        )
        if comparison_state and comparison_text:
            base += f"; month-over-month recorded units: {comparison_text}"
        return base
    return (
        "no recorded billing rows in the supplied reporting months (absence of a row "
        "means no recorded billing, not zero)"
    )


def build_conversation_prompts(
    *,
    outlet_type: str,
    town: Optional[str],
    has_recorded_billing: bool,
    latest_month: Optional[str],
    latest_units: Optional[int],
    latest_value: Optional[int],
    recorded_month_count: int,
    supplied_month_count: int,
    comparison_state: Optional[str],
    comparison_text: Optional[str],
    open_follow_ups: int,
) -> list[dict[str, str]]:
    """Build at most five deterministic prompts tailored by outlet type + billing facts."""
    billing = _billing_phrase(
        has_recorded_billing=has_recorded_billing,
        latest_month=latest_month,
        latest_units=latest_units,
        latest_value=latest_value,
        recorded_month_count=recorded_month_count,
        supplied_month_count=supplied_month_count,
        comparison_state=comparison_state,
        comparison_text=comparison_text,
    )
    location = f" in {town}" if town else ""
    type_id, type_check = _TYPE_CHECKS.get(outlet_type, _FALLBACK_TYPE_CHECK)
    follow_up_phrase = (
        f"You have {open_follow_ups} open follow-up(s) recorded here; confirm what changed."
        if open_follow_ups
        else "Confirm whether anything was promised earlier."
    )
    return [
        {
            "id": "review_performance",
            "kind": "performance",
            "label": "Review performance",
            "text": (
                f"Review recorded performance with the {outlet_type} owner{location}: {billing}. "
                "Ask what changed and avoid treating missing months as zero."
            ),
            "basis": "Latest stored billing summary for this outlet.",
        },
        {
            "id": "identify_blocker",
            "kind": "blocker",
            "label": "Identify main blocker",
            "text": (
                "Identify the main blocker for this outlet (for example stock, pricing, "
                "credit terms discussion, display or customer demand)."
            ),
            "basis": "Stored outlet type, status and billing facts only.",
        },
        {
            "id": type_id,
            "kind": "outlet_type_check",
            "label": f"{outlet_type} check",
            "text": type_check,
            "basis": f"Normalized outlet type: {outlet_type}.",
        },
        {
            "id": "order_and_collection",
            "kind": "interest_collection",
            "label": "Order interest & collection discussion",
            "text": (
                "Record order interest (not a fulfilled order) and whether collection was "
                f"discussed (not verified payment). {follow_up_phrase}"
            ),
            "basis": "No orders, payments or outstanding balances are inferred from source data.",
        },
        {
            "id": "agree_next_step",
            "kind": "next_step",
            "label": "Agree action & follow-up",
            "text": (
                "Agree one concrete action, the responsible person and a follow-up date on or "
                "after the demo business date."
            ),
            "basis": "The follow-up is stored as an open commitment in the demo database.",
        },
    ]


def evidence_limitations() -> list[str]:
    return list(GLOBAL_LIMITATIONS)
