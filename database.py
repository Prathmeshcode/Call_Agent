# -*- coding: utf-8 -*-
"""
database.py - Lightweight Supabase Integration
Uses direct REST HTTP requests (PostgREST) via httpx to avoid heavy external dependencies.
Falls back to log warnings if database credentials are not supplied, allowing demo runs.
"""

import os
import logging
import httpx
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("database")

SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip()
SUPABASE_KEY = os.getenv("SUPABASE_KEY", "").strip()

# Remove trailing slash if present
if SUPABASE_URL.endswith("/"):
    SUPABASE_URL = SUPABASE_URL[:-1]

IS_DB_CONFIGURED = bool(SUPABASE_URL and SUPABASE_KEY)

# Shared HTTP Client for Supabase REST queries (reuses TCP connections)
db_client = httpx.AsyncClient(timeout=5.0)

if not IS_DB_CONFIGURED:
    logger.warning("⚠️ Supabase credentials not configured in .env. Database operations will run in Mock/No-Op mode.")

def _get_headers() -> dict:
    return {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
        "Prefer": "return=minimal"
    }

async def db_create_call(call_sid: str, direction: str, caller_phone: str) -> bool:
    """Insert a new call record into the 'calls' table."""
    if not IS_DB_CONFIGURED:
        logger.info(f"💾 [Mock DB] Create Call Session: {call_sid} | {direction} | {caller_phone}")
        return True

    url = f"{SUPABASE_URL}/rest/v1/calls"
    payload = {
        "call_sid": call_sid,
        "direction": direction,
        "caller_phone": caller_phone,
        "status": "initiated"
    }

    try:
        resp = await db_client.post(url, headers=_get_headers(), json=payload)
        if resp.status_code in (200, 201, 204):
            logger.info(f"✓ Supabase: Logged call session {call_sid}")
            return True
        else:
            logger.error(f"✗ Supabase error logging call session {call_sid}: Status {resp.status_code} - {resp.text}")
            return False
    except Exception as e:
        logger.error(f"✗ Supabase exception logging call session {call_sid}: {e}")
        return False

async def db_update_call_status(call_sid: str, status: str, outcome: str = None, duration_s: int = None) -> bool:
    """Update metadata and state of an existing call session."""
    if not IS_DB_CONFIGURED:
        logger.info(f"💾 [Mock DB] Update Call: {call_sid} | status={status} | outcome={outcome} | duration={duration_s}s")
        return True

    url = f"{SUPABASE_URL}/rest/v1/calls?call_sid=eq.{call_sid}"
    payload = {"status": status}
    if outcome is not None:
        payload["outcome"] = outcome
    if duration_s is not None:
        payload["duration_s"] = duration_s

    try:
        resp = await db_client.patch(url, headers=_get_headers(), json=payload)
        if resp.status_code in (200, 201, 204):
            logger.info(f"✓ Supabase: Updated call {call_sid} to status={status}")
            return True
        else:
            logger.error(f"✗ Supabase error updating call status {call_sid}: Status {resp.status_code} - {resp.text}")
            return False
    except Exception as e:
        logger.error(f"✗ Supabase exception updating call status {call_sid}: {e}")
        return False

async def db_save_message(call_sid: str, role: str, content: str, latency_ms: int = None) -> bool:
    """Insert a new transcript message into the 'messages' table."""
    if not IS_DB_CONFIGURED:
        logger.info(f"💾 [Mock DB] Save Message: {call_sid} | {role.upper()}: {content[:60]}...")
        return True

    url = f"{SUPABASE_URL}/rest/v1/messages"
    payload = {
        "call_sid": call_sid,
        "role": role,
        "content": content
    }
    if latency_ms is not None:
        payload["latency_ms"] = latency_ms

    try:
        resp = await db_client.post(url, headers=_get_headers(), json=payload)
        if resp.status_code in (200, 201, 204):
            logger.info(f"✓ Supabase: Logged {role} message for {call_sid}")
            return True
        else:
            logger.error(f"✗ Supabase error logging message: Status {resp.status_code} - {resp.text}")
            return False
    except Exception as e:
        logger.error(f"✗ Supabase exception logging message: {e}")
        return False
