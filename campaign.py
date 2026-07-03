"""
campaign.py — Outbound Campaign Engine (Production Grade)

Manages outbound campaign structures, call context injection, dynamic multilingual 
greeting construction (supporting Marathi, Hindi, English), and callback handling to n8n.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, Optional, Any, List

import httpx

# Shared HTTP client for outbound webhooks & API calls
http_client = httpx.AsyncClient(
    limits=httpx.Limits(max_connections=500, max_keepalive_connections=100),
    timeout=httpx.Timeout(10.0, connect=5.0)
)

logger = logging.getLogger(__name__)

# ══════════════════════════════════════════════════════════════════════════════
# DATA MODELS
# ══════════════════════════════════════════════════════════════════════════════

@dataclass
class CallContext:
    """
    Metadata for a single outbound call, injected by n8n via POST /make-call.
    Provides complete backward compatibility with older schemas.
    """
    to_number:              str
    callback_url:           str = ""
    target_id:              int = 0

    # Campaign Identity
    campaign_name:          str = ""
    campaign_type:          str = "payment_reminder"
    call_purpose:           str = "payment_reminder"
    municipality:           str = "Panvel Municipal Corporation"
    campaign_id:            str = ""

    # Entity/Recipients details (Trade License & Property Tax schemas unified)
    application_no:         str = ""
    applicant_name:         str = ""
    applicant_name_marathi: str = ""
    business_name:          str = ""
    outstanding_amount:     str = ""

    # Legacy fields (for backward compatibility)
    property_no:            str = ""
    owner_name:             str = ""
    owner_name_hi:          str = ""
    outstanding:            str = ""
    due_date:               str = ""
    tax_year:               str = ""
    partial_paid:           str = ""

    # Control
    preferred_lang:         str = "mr"
    max_duration_s:         int = 180
    attempt_number:         int = 1
    custom_instructions:    str = ""

    # Internal Tracking
    call_sid:               str = ""
    registered_at:          float = field(default_factory=time.time)

    def __post_init__(self) -> None:
        """Syncs the unified fields with legacy aliases to prevent downstream failures."""
        # Sync identifier
        if not self.application_no and self.property_no:
            self.application_no = self.property_no
        elif not self.property_no and self.application_no:
            self.property_no = self.application_no

        # Sync applicant/owner name
        if not self.applicant_name and self.owner_name:
            self.applicant_name = self.owner_name
        elif not self.owner_name and self.applicant_name:
            self.owner_name = self.applicant_name

        # Sync regional name (Marathi/Hindi)
        if not self.applicant_name_marathi and self.owner_name_hi:
            self.applicant_name_marathi = self.owner_name_hi
        elif not self.owner_name_hi and self.applicant_name_marathi:
            self.owner_name_hi = self.applicant_name_marathi

        # Sync outstanding amount
        if not self.outstanding_amount and self.outstanding:
            self.outstanding_amount = self.outstanding
        elif not self.outstanding and self.outstanding_amount:
            self.outstanding = self.outstanding_amount

        # Sync campaign ID
        if not self.campaign_id and self.campaign_name:
            self.campaign_id = self.campaign_name

    def to_prompt_context(self) -> str:
        """
        Returns a structured metadata block to be appended to the Gemini Live prompt.
        """
        lines = [
            "=== OUTBOUND CALL CONTEXT ===",
            f"Call Purpose  : {self.call_purpose}",
            f"Campaign Name : {self.campaign_name}",
            f"Campaign Type : {self.campaign_type}",
            f"Municipality  : {self.municipality}",
            f"Attempt       : {self.attempt_number}",
            "",
            "=== RECIPIENT & ACCOUNT DETAILS ===",
            f"Application/Property No: {self.application_no}",
            f"Name                   : {self.applicant_name}",
        ]
        if self.applicant_name_marathi:
            lines.append(f"Name (Marathi/Hindi)   : {self.applicant_name_marathi}")
        if self.business_name:
            lines.append(f"Business Name          : {self.business_name}")
        if self.outstanding_amount:
            lines.append(f"Outstanding Amount     : ₹{self.outstanding_amount}")
        if self.tax_year:
            lines.append(f"Period/Tax Year        : {self.tax_year}")

        return "\n".join(lines)


# ══════════════════════════════════════════════════════════════════════════════
# CONTEXT STORE
# ══════════════════════════════════════════════════════════════════════════════

class CampaignContextStore:
    """Thread-safe, in-memory store linking active call SIDs to contexts."""

    def __init__(self) -> None:
        self._active: Dict[str, CallContext] = {}
        self._completed_count: int = 0
        self._lock = asyncio.Lock()

    def register(self, call_sid: str, ctx: CallContext) -> None:
        ctx.call_sid = call_sid
        self._active[call_sid] = ctx
        logger.info(
            "📋 Campaign call registered: %s | %s | CallSid=%s | attempt=%d",
            ctx.to_number, ctx.campaign_name, call_sid, ctx.attempt_number,
        )

    def get(self, call_sid: str) -> Optional[CallContext]:
        return self._active.get(call_sid)

    def get_by_number(self, phone: str) -> Optional[CallContext]:
        if not phone or phone == "unknown":
            return None
        # Keep only digits for normalized comparison
        clean_phone = "".join(filter(str.isdigit, phone))
        if not clean_phone:
            return None
        for ctx in self._active.values():
            ctx_phone = "".join(filter(str.isdigit, ctx.to_number))
            # Match if one is a suffix/substring of the other (handles country code prefixes like +91 or 91)
            if clean_phone in ctx_phone or ctx_phone in clean_phone:
                return ctx
        return None

    def remap(self, old_sid: str, new_sid: str) -> None:
        if old_sid in self._active:
            ctx = self._active.pop(old_sid)
            ctx.call_sid = new_sid
            self._active[new_sid] = ctx
            logger.info("🔗 Remapped campaign call: %s -> %s", old_sid, new_sid)

    def complete(self, call_sid: str) -> Optional[CallContext]:
        ctx = self._active.pop(call_sid, None)
        if ctx:
            self._completed_count += 1
            logger.info("🟢 Outbound call completed and cleaned up: %s", call_sid)
        return ctx

    def stats(self) -> dict:
        return {
            "pending":   0,
            "active":    len(self._active),
            "completed": self._completed_count,
        }

    def active_call_sids(self) -> List[str]:
        return list(self._active.keys())


# Singleton Instance
campaign_store = CampaignContextStore()


# ══════════════════════════════════════════════════════════════════════════════
# GREETING BUILDER
# ══════════════════════════════════════════════════════════════════════════════

def build_outbound_greeting(ctx: CallContext) -> str:
    """
    Builds the first spoken sentence when the call connects.
    Only greets and asks if speaking to the correct person.
    """
    name = ctx.applicant_name_marathi or ctx.applicant_name or "महोदय/महोदया"
    muni = ctx.municipality or "महानगरपालिका"
    return f"नमस्कार, मी {muni} मधून बोलत आहे. माझी {name} यांच्याशी बोलणे होऊ शकते का?"


# ══════════════════════════════════════════════════════════════════════════════
# WEBHOOK DISPATCHER
# ══════════════════════════════════════════════════════════════════════════════

async def fire_result_webhook(
    ctx:          CallContext,
    outcome:      str,
    duration_s:   int,
    summary:      str   = "",
    payment_date: str   = "",
) -> None:
    """
    Fires a POST to ctx.callback_url with the call result.
    n8n uses this to:
      - Update property record in DB (outcome, last_called, payment_promise)
      - Decide whether to retry
      - Trigger follow-up actions (receipts, escalations, reports)

    Always fire-and-forget — never awaited from the main call path.
    """
    if not ctx.callback_url:
        return

    result = {
        "event":                  "call_completed",
        "call_sid":               ctx.call_sid,
        "to_number":              ctx.to_number,
        "outcome":                outcome,
        "duration_s":             duration_s,
    }

    try:
        r = await http_client.post(ctx.callback_url, json=result, timeout=10.0)
        logger.info(
            "📤 Result webhook fired → %s | outcome=%s | status=%d",
            ctx.callback_url, outcome, r.status_code,
        )
    except Exception as e:
        logger.error("Result webhook failed for %s: %s", ctx.call_sid, e)



async def fire_start_webhook(ctx: CallContext) -> None:
    """
    Sends an immediate mapping update to n8n when the call starts.
    """
    if not ctx.callback_url:
        logger.warning("No callback URL set for call start notification. Skipping start webhook dispatch.")
        return

    payload = {
        "event":                  "call_started",
        "call_sid":               ctx.call_sid,
        "to_number":              ctx.to_number,
        "campaign_name":          ctx.campaign_name,
        "temp_call_id":           ctx.campaign_id,  # Temporary ID (SF-xxxx)
        "application_no":         ctx.application_no,
        "started_at":             datetime.now(timezone.utc).isoformat(),
    }

    try:
        r = await http_client.post(ctx.callback_url, json=payload, timeout=5.0)
        logger.info("📤 Call start notification successfully sent to n8n → %s (status=%d)", ctx.callback_url, r.status_code)
    except Exception as e:
        logger.error("Call start notification delivery failed for %s to %s: %s", ctx.call_sid, ctx.callback_url, e)


# ══════════════════════════════════════════════════════════════════════════════
# OUTCOME CLASSIFICATION
# ══════════════════════════════════════════════════════════════════════════════

def classify_outcome(transcript: list[dict], tool_calls: list[dict], explicit_outcome: str) -> tuple[str, str, str]:
    """
    Infers call outcome from transcript and tool calls when no explicit
    outcome was set during the session.

    Returns: (outcome, summary, payment_date)

    Outcome values:
        answered_resolved       — caller confirmed payment or issue resolved
        answered_callback       — caller asked to call back / committed to a date
        answered_dispute        — caller disputed the amount
        answered_wrong_number   — reached wrong person
        answered_no_commitment  — spoke but got no commitment
        no_answer               — call not answered
        busy                    — line busy
        failed                  — technical failure
        escalated               — handed to human agent
    """
    if explicit_outcome and explicit_outcome != "unknown":
        summary, payment_date = _extract_payment_info(transcript)
        return explicit_outcome, summary, payment_date

    # Build a lowercased text blob from transcript
    full_text = " ".join(
        t.get("text", "") for t in transcript
    ).lower()

    # Check tool calls for strong signals
    tool_names = [t.get("name", "") for t in tool_calls]

    if "escalate" in tool_names or "mark_escalation" in tool_names:
        return "escalated", "Call escalated to human agent", ""

    if "mark_dispute" in tool_names:
        return "answered_dispute", "Caller disputed the outstanding amount", ""

    if "record_payment_promise" in tool_names:
        summary, payment_date = _extract_payment_info(transcript)
        return "answered_callback", summary, payment_date

    if "verify_payment" in tool_names:
        return "answered_resolved", "Payment verified during call", ""

    # Transcript keyword signals
    resolved_signals = ["भुगतान कर दिया", "pay kar diya", "paid", "receipt", "payment done",
                        "जमा कर", "जमा किया", "online pay"]
    dispute_signals  = ["गलत है", "wrong amount", "already paid", "पहले दे चुके", "dispute"]
    callback_signals = ["kal", "कल", "next week", "अगले हफ्ते", "by", "तक", "करूँगा", "karunga"]
    wrong_signals    = ["wrong number", "गलत नंबर", "no such person", "ऐसा कोई"]

    if any(s in full_text for s in resolved_signals):
        summary, payment_date = _extract_payment_info(transcript)
        return "answered_resolved", summary or "Caller indicated payment made", payment_date

    if any(s in full_text for s in dispute_signals):
        return "answered_dispute", "Caller disputes outstanding amount", ""

    if any(s in full_text for s in wrong_signals):
        return "answered_wrong_number", "Reached wrong person", ""

    if any(s in full_text for s in callback_signals):
        summary, payment_date = _extract_payment_info(transcript)
        return "answered_callback", summary or "Caller indicated future payment", payment_date

    if len(transcript) > 2:
        return "answered_no_commitment", "Spoke to caller, no clear commitment obtained", ""

    if len(transcript) == 0:
        return "no_answer", "Call not answered", ""

    return "answered_no_commitment", "Call connected but outcome unclear", ""


def _extract_payment_info(transcript: list[dict]) -> tuple[str, str]:
    """
    Tries to extract a payment commitment summary and date from transcript.
    Very basic — the agent should ideally log these explicitly via tool calls.
    """
    import re
    full_text = " ".join(t.get("text", "") for t in transcript)

    # Look for date patterns (basic)
    date_patterns = [
        r"\b\d{1,2}\s+(?:january|february|march|april|may|june|july|august|september|october|november|december)\b",
        r"\b\d{1,2}/\d{1,2}/\d{2,4}\b",
        r"\b(?:kal|parso|अगले\s+\w+|next\s+\w+)\b",
    ]
    payment_date = ""
    for pattern in date_patterns:
        match = re.search(pattern, full_text, re.IGNORECASE)
        if match:
            payment_date = match.group(0)
            break

    summary = full_text[:200] + "..." if len(full_text) > 200 else full_text
    return summary.strip(), payment_date