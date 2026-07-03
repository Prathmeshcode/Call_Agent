"""
outbound_routes.py — Campaign Dialing Endpoints (Smartflo)

Endpoints:
    POST /make-call          — Initiate a single outbound campaign call
    POST /campaigns/bulk     — Fire a batch of calls (up to 200 per request)
    GET  /campaigns/status   — Overall campaign engine stats
    GET  /calls/active       — List currently active call sessions
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Optional

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from campaign import campaign_store, CallContext, http_client

logger = logging.getLogger(__name__)

router = APIRouter()

# ── Module-level state (injected at startup via init_router) ─────────────────
_smartflo_api_key: str = ""
_from_number:      str = ""
_public_url:       str = ""
_rate_limiter            = None
_admin_token:      str = ""
_max_concurrent_calls: int = 10


def init_router(
    smartflo_api_key:    str,
    from_number:         str,
    public_url:          str,
    rate_limiter,
    admin_token:         str = "",
    max_concurrent_calls: int = 10,
) -> None:
    """Inject shared dependencies before mounting the router."""
    global _smartflo_api_key, _from_number, _public_url
    global _rate_limiter, _admin_token, _max_concurrent_calls

    _smartflo_api_key      = smartflo_api_key
    _from_number           = from_number
    _public_url            = public_url
    _rate_limiter          = rate_limiter
    _admin_token           = admin_token
    _max_concurrent_calls  = max_concurrent_calls


# ── Authentication helper ─────────────────────────────────────────────────────

def _is_authenticated(request: Request) -> bool:
    """Validate Bearer token from Authorization header or ?token= query param."""
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer ") and auth_header.split(" ", 1)[1] == _admin_token:
        return True
    return request.query_params.get("token", "") == _admin_token


# ── Smartflo dialer ───────────────────────────────────────────────────────────

async def _dial_via_smartflo(to_number: str) -> str:
    """
    Initiate an outbound call via Smartflo's Click-to-Call API.

    Smartflo connects the answered call to our wss:// media-stream endpoint
    (configured once in the Smartflo portal under the Voice Bot endpoint).

    Returns the call_id assigned by Smartflo, which will appear as callSid
    in the WebSocket 'start' event so we can look up campaign context.

    Raises httpx.HTTPError or ValueError on failure.
    """
    host = _public_url.replace("https://", "").replace("http://", "")

    r = await http_client.post(
        "https://api-smartflo.tatateleservices.com/v1/click_to_call_support",
        headers={
            "Authorization": f"Bearer {_smartflo_api_key}",
            "Content-Type":  "application/json",
            "accept":        "application/json",
        },
        json={
            "api_key":         _smartflo_api_key,
            "customer_number": to_number.replace("+", ""),
            "caller_id":       _from_number.replace("+", ""),
            "async":           1,
            "custom_field1":   f"wss://{host}/media-stream",
        },
        timeout=15.0
    )

    if r.status_code not in (200, 201, 202):
        raise ValueError(
            f"Smartflo Click-to-Call API returned HTTP {r.status_code}: {r.text[:300]}"
        )

    payload = r.json()
    # Smartflo returns call_id in the response (or via webhook when async=1)
    call_id = payload.get("call_id") or payload.get("callId") or payload.get("id", "")
    if not call_id:
        # When async=1 and call_id is omitted, generate a tracking ID.
        # The real ID will arrive in the WebSocket 'start' event's callSid field.
        call_id = f"SF-{int(time.time() * 1000)}"
        logger.warning(
            "Smartflo did not return call_id (async mode) — using temporary id=%s", call_id
        )

    return call_id


# ══════════════════════════════════════════════════════════════════════════════
# POST /make-call  — single outbound call
# ══════════════════════════════════════════════════════════════════════════════

@router.post("/make-call")
async def make_call(request: Request):
    """
    Initiate a single outbound campaign call via Smartflo.

    Requires Authorization: Bearer <ADMIN_TOKEN> header.

    Payload:
    {
        "to_number":    "+919876543210",
        "callback_url": "https://n8n.example.com/webhook/call-result",
        "context": {
            "campaign_id":    "tax_reminder_2026",
            "campaign_name":  "Property Tax Reminder",
            "call_purpose":   "payment_reminder",
            "property_no":    "PCM-00123",
            "owner_name":     "Rajesh Sharma",
            "owner_name_hi":  "राजेश शर्मा",
            "outstanding":    "4200",
            "due_date":       "31 May 2026",
            "tax_year":       "2025-26",
            "partial_paid":   "1000",
            "preferred_lang": "hi",
            "attempt_number": 1
        }
    }
    """
    if not _is_authenticated(request):
        ok, info = _rate_limiter.check_http(request)
        if not ok:
            return JSONResponse(
                {"error": "Too many requests"},
                status_code=429,
                headers={"Retry-After": str(info.get("retry_after", 60))},
            )
        return JSONResponse({"error": "Unauthorized"}, status_code=401)

    try:
        data      = await request.json()
        to_number = data.get("to_number", "").strip()

        if not to_number:
            return JSONResponse({"error": "to_number is required"}, status_code=400)

        # Per-number call rate limit
        ok, info = _rate_limiter.check_call(to_number)
        if not ok:
            return JSONResponse(
                {
                    "error":       "Call rate limit exceeded for this number",
                    "retry_after": info.get("retry_after", 3600),
                },
                status_code=429,
            )

        # Concurrency gate
        active_count = len(campaign_store.active_call_sids())
        if active_count >= _max_concurrent_calls:
            return JSONResponse(
                {
                    "error": (
                        f"Maximum concurrent calls reached "
                        f"({active_count}/{_max_concurrent_calls}). Retry in 30s."
                    )
                },
                status_code=503,
                headers={"Retry-After": "30"},
            )

        # Build CallContext
        raw_ctx      = data.get("context", {})
        callback_url = data.get("callback_url", "")
        target_id_raw = (
            data.get("target_id")
            or data.get("targetId")
            or (raw_ctx.get("target_id") or raw_ctx.get("targetId") if isinstance(raw_ctx, dict) else None)
        )
        target_id = int(target_id_raw) if target_id_raw else 0

        if isinstance(raw_ctx, str):
            ctx = CallContext(
                to_number=to_number,
                callback_url=callback_url,
                call_purpose="general",
                target_id=target_id,
            )
        else:
            ctx = CallContext(
                to_number              = to_number,
                callback_url           = callback_url,
                target_id              = target_id,
                campaign_name          = raw_ctx.get("campaign_name", ""),
                campaign_type          = raw_ctx.get("campaign_type", "payment_reminder"),
                call_purpose           = raw_ctx.get("call_purpose", "payment_reminder"),
                municipality           = raw_ctx.get("municipality", "Panvel Municipal Corporation"),
                application_no         = raw_ctx.get("application_no") or raw_ctx.get("applicationNo") or raw_ctx.get("property_no", ""),
                applicant_name         = raw_ctx.get("applicant_name") or raw_ctx.get("applicantName") or raw_ctx.get("owner_name", ""),
                applicant_name_marathi = raw_ctx.get("applicant_name_marathi") or raw_ctx.get("applicantNameInMarathi") or raw_ctx.get("owner_name_hi", ""),
                business_name          = raw_ctx.get("business_name") or raw_ctx.get("businessName") or raw_ctx.get("NameOfBusiness", ""),
                outstanding_amount     = raw_ctx.get("outstanding_amount") or raw_ctx.get("outstandingAmount") or raw_ctx.get("outstanding", ""),
                preferred_lang         = raw_ctx.get("preferred_lang", "mr"),
                attempt_number         = int(raw_ctx.get("attempt_number", 1)),
                max_duration_s         = int(raw_ctx.get("max_duration_s", 180)),
                custom_instructions    = raw_ctx.get("custom_instructions") or raw_ctx.get("customInstructions", ""),
            )

        # Dial via Smartflo
        call_id = await _dial_via_smartflo(to_number)

        # Register context keyed by Smartflo call_id
        campaign_store.register(call_id, ctx)

        logger.info(
            "📞 Outbound call initiated | to=%s | campaign=%s | call_id=%s",
            to_number, ctx.campaign_name or "direct", call_id,
        )

        return JSONResponse({
            "status":          "initiated",
            "temp_call_id":    call_id,
            "to_number":       to_number,
            "campaign_name":   ctx.campaign_name,
            "application_no":  ctx.application_no,
        })

    except Exception as e:
        logger.error("make_call error: %s", e, exc_info=True)
        return JSONResponse({"error": str(e)}, status_code=500)


# ══════════════════════════════════════════════════════════════════════════════
# POST /campaigns/bulk  — batch outbound campaign
# ══════════════════════════════════════════════════════════════════════════════

@router.post("/campaigns/bulk")
async def bulk_campaign(request: Request):
    """
    Fire a batch of outbound calls from a single API call (max 200).
    Returns immediately with a job_id; individual results are delivered
    to callback_url as each call ends.

    Payload:
    {
        "campaign_id":      "tax_reminder_2026",
        "campaign_name":    "Property Tax Bulk Reminder",
        "call_purpose":     "payment_reminder",
        "callback_url":     "https://n8n.example.com/webhook/call-result",
        "concurrency":      5,
        "inter_call_delay": 2,
        "calls": [
            {
                "to_number":     "+919876543210",
                "property_no":   "PCM-00123",
                "owner_name":    "Rajesh Sharma",
                "owner_name_hi": "राजेश शर्मा",
                "outstanding":   "4200",
                "due_date":      "31 May 2026",
                "tax_year":      "2025-26"
            }
        ]
    }
    """
    if not _is_authenticated(request):
        ok, info = _rate_limiter.check_http(request)
        if not ok:
            return JSONResponse(
                {"error": "Too many requests"},
                status_code=429,
                headers={"Retry-After": str(info.get("retry_after", 60))},
            )
        return JSONResponse({"error": "Unauthorized"}, status_code=401)

    try:
        data  = await request.json()
        calls = data.get("calls", [])

        if not calls:
            return JSONResponse({"error": "calls list is required"}, status_code=400)

        if len(calls) > 200:
            return JSONResponse(
                {"error": "Maximum 200 calls per bulk request. Use n8n for larger campaigns."},
                status_code=400,
            )

        campaign_id   = data.get("campaign_id",   f"bulk_{int(time.time())}")
        campaign_name = data.get("campaign_name", "Bulk Campaign")
        call_purpose  = data.get("call_purpose",  "payment_reminder")
        callback_url  = data.get("callback_url",  "")
        concurrency   = min(int(data.get("concurrency",      5)), 20)
        inter_delay   = min(float(data.get("inter_call_delay", 2)), 10)

        job_id = f"job_{campaign_id}_{int(time.time())}"
        asyncio.create_task(
            _run_bulk_campaign(
                job_id        = job_id,
                campaign_id   = campaign_id,
                campaign_name = campaign_name,
                call_purpose  = call_purpose,
                callback_url  = callback_url,
                calls         = calls,
                concurrency   = concurrency,
                inter_delay   = inter_delay,
            )
        )

        logger.info(
            "🚀 Bulk campaign started | job=%s | campaign=%s | calls=%d | concurrency=%d",
            job_id, campaign_id, len(calls), concurrency,
        )

        return JSONResponse({
            "status":      "started",
            "job_id":      job_id,
            "campaign_id": campaign_id,
            "total_calls": len(calls),
            "concurrency": concurrency,
        })

    except Exception as e:
        logger.error("bulk_campaign error: %s", e, exc_info=True)
        return JSONResponse({"error": str(e)}, status_code=500)


async def _run_bulk_campaign(
    job_id:        str,
    campaign_id:   str,
    campaign_name: str,
    call_purpose:  str,
    callback_url:  str,
    calls:         list,
    concurrency:   int,
    inter_delay:   float,
) -> None:
    """
    Execute a bulk campaign with concurrency-controlled sequential dialing.
    Each call is staggered by inter_delay seconds to avoid rate-limiting.
    """
    semaphore = asyncio.Semaphore(concurrency)

    async def _dial_one(call_data: dict, index: int) -> None:
        to_number = call_data.get("to_number", "").strip()
        if not to_number:
            logger.warning("Skipping call %d — no to_number", index)
            return

        # Wait if global concurrency limit is hit
        while len(campaign_store.active_call_sids()) >= _max_concurrent_calls:
            await asyncio.sleep(1.0)

        # Per-number rate check
        ok, _ = _rate_limiter.check_call(to_number)
        if not ok:
            logger.warning("Rate limit hit for %s — skipping", to_number)
            return

        target_id = int(
            call_data.get("target_id") or call_data.get("targetId") or 0
        )

        ctx = CallContext(
            to_number              = to_number,
            callback_url           = callback_url,
            target_id              = target_id,
            campaign_name          = campaign_name,
            campaign_type          = call_data.get("campaign_type", "payment_reminder"),
            call_purpose           = call_purpose,
            municipality           = call_data.get("municipality", "Panvel Municipal Corporation"),
            application_no         = call_data.get("application_no") or call_data.get("applicationNo") or call_data.get("property_no", ""),
            applicant_name         = call_data.get("applicant_name") or call_data.get("applicantName") or call_data.get("owner_name", ""),
            applicant_name_marathi = call_data.get("applicant_name_marathi") or call_data.get("applicantNameInMarathi") or call_data.get("owner_name_hi", ""),
            business_name          = call_data.get("business_name") or call_data.get("businessName") or call_data.get("NameOfBusiness", ""),
            outstanding_amount     = call_data.get("outstanding_amount") or call_data.get("outstandingAmount") or call_data.get("outstanding", ""),
            preferred_lang         = call_data.get("preferred_lang", "mr"),
            attempt_number         = int(call_data.get("attempt_number", 1)),
            max_duration_s         = int(call_data.get("max_duration_s", 180)),
        )

        async with semaphore:
            try:
                call_id = await _dial_via_smartflo(to_number)
                campaign_store.register(call_id, ctx)
                logger.info(
                    "📞 [%s] Dialling %d/%d: %s | %s | call_id=%s",
                    job_id, index + 1, len(calls),
                    to_number, ctx.application_no, call_id,
                )
            except Exception as e:
                logger.error("Dial error for %s: %s", to_number, e)

        await asyncio.sleep(inter_delay)

    tasks = [_dial_one(c, i) for i, c in enumerate(calls)]
    await asyncio.gather(*tasks)
    logger.info("✅ Bulk campaign %s completed: %d calls dialled", job_id, len(calls))


# ══════════════════════════════════════════════════════════════════════════════
# GET /campaigns/status
# ══════════════════════════════════════════════════════════════════════════════

@router.get("/campaigns/status")
async def campaigns_status():
    """Overall campaign engine stats."""
    return JSONResponse({
        "campaign_store": campaign_store.stats(),
        "active_calls":   campaign_store.active_call_sids(),
    })


# ══════════════════════════════════════════════════════════════════════════════
# GET /calls/active
# ══════════════════════════════════════════════════════════════════════════════

@router.get("/calls/active")
async def active_calls():
    """List all currently active call sessions with their campaign context."""
    active = []
    for sid in campaign_store.active_call_sids():
        ctx = campaign_store.get(sid)
        if ctx:
            active.append({
                "call_id":         sid,
                "to_number":       ctx.to_number,
                "campaign_name":   ctx.campaign_name,
                "application_no":  ctx.application_no,
                "applicant_name":  ctx.applicant_name,
                "business_name":   ctx.business_name,
                "call_purpose":    ctx.call_purpose,
                "started_at":      datetime.fromtimestamp(
                    ctx.registered_at, tz=timezone.utc
                ).isoformat(),
            })
    return JSONResponse({"count": len(active), "calls": active})