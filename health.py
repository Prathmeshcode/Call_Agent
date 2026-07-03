"""
health.py — Deep Health Checks

Provides two levels of health checks:

1. GET /health  (shallow — always fast)
   Returns immediately with server status + circuit breaker states.
   Used by load balancers for routing decisions.
   Never makes external calls.

2. GET /health/deep  (comprehensive — may take up to 5s)
   Probes all external dependencies:
     • Gemini API reachability
     • Smartflo API reachability
     • Pinecone reachability
     • Disk space for logs
     • Memory usage
   Returns per-dependency status and overall verdict.
   Protected by ADMIN_TOKEN.

Response schema:
{
    "status":    "ok" | "degraded" | "down",
    "version":   "5.0.0",
    "uptime_s":  12345,
    "checks": {
        "gemini":   { "status": "ok",      "latency_ms": 210 },
        "smartflo": { "status": "ok",      "latency_ms": 180 },
        "pinecone": { "status": "degraded","latency_ms": 950, "detail": "slow" },
        "disk":     { "status": "ok",      "free_gb": 42.1  },
        "memory":   { "status": "ok",      "used_pct": 34   },
    },
    "circuit_breakers": { ... },
    "rate_limiter":     { ... },
    "active_alerts":    2,
}
"""

from __future__ import annotations

import logging
import os
import time
from typing import Dict

import httpx

logger = logging.getLogger(__name__)

_started_at = time.monotonic()
VERSION     = "5.0.0"


# ══════════════════════════════════════════════════════════════════════════════
# DEPENDENCY PROBES
# ══════════════════════════════════════════════════════════════════════════════

async def _probe_gemini(api_key: str) -> dict:
    """Ping the Google Generative Language models list endpoint as a lightweight reachability check."""
    t0 = time.monotonic()
    if not api_key:
        return {"status": "error", "detail": "GOOGLE_API_KEY not set"}
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.get(
                f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}"
            )
        latency = int((time.monotonic() - t0) * 1000)
        if r.status_code == 200:
            return {"status": "ok", "latency_ms": latency}
        elif r.status_code == 400 or r.status_code == 403:
            return {"status": "error", "latency_ms": latency, "detail": "invalid API key or permission denied"}
        else:
            return {"status": "degraded", "latency_ms": latency, "detail": f"HTTP {r.status_code}"}
    except Exception as e:
        return {"status": "error", "latency_ms": int((time.monotonic() - t0) * 1000), "detail": str(e)}



async def _probe_smartflo(api_key: str) -> dict:
    """Ping the Smartflo API to verify credential validity and reachability."""
    t0 = time.monotonic()
    if not api_key:
        return {"status": "error", "detail": "SMARTFLO_API_KEY not set"}
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.get(
                "https://api.smartflo.tatatelebusiness.com/v1/account",
                headers={"Authorization": f"Bearer {api_key}"},
            )
        latency = int((time.monotonic() - t0) * 1000)
        if r.status_code == 200:
            return {"status": "ok", "latency_ms": latency}
        elif r.status_code == 401:
            return {"status": "error", "latency_ms": latency, "detail": "invalid API key"}
        else:
            return {"status": "degraded", "latency_ms": latency, "detail": f"HTTP {r.status_code}"}
    except Exception as e:
        return {"status": "error", "latency_ms": int((time.monotonic() - t0) * 1000), "detail": str(e)}


async def _probe_pinecone(host: str, api_key: str) -> dict:
    """Ping the Pinecone describe_index_stats endpoint."""
    t0 = time.monotonic()
    if not host or not api_key:
        return {"status": "skipped", "detail": "PINECONE_HOST or PINECONE_API_KEY not set"}
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.get(
                f"{host}/describe_index_stats",
                headers={"Api-Key": api_key},
            )
        latency = int((time.monotonic() - t0) * 1000)
        if r.status_code == 200:
            status = "ok" if latency < 800 else "degraded"
            detail = "slow response" if status == "degraded" else None
            result = {"status": status, "latency_ms": latency}
            if detail:
                result["detail"] = detail
            return result
        else:
            return {"status": "error", "latency_ms": latency, "detail": f"HTTP {r.status_code}"}
    except Exception as e:
        return {"status": "error", "latency_ms": int((time.monotonic() - t0) * 1000), "detail": str(e)}


def _check_disk(log_dir: str = "logs") -> dict:
    """Check available disk space on the log partition."""
    try:
        import shutil
        total, used, free = shutil.disk_usage(log_dir if os.path.exists(log_dir) else ".")
        free_gb   = round(free  / (1024 ** 3), 1)
        total_gb  = round(total / (1024 ** 3), 1)
        used_pct  = round(used / total * 100, 1)
        status    = "ok"
        if free_gb < 1.0:
            status = "error"
        elif free_gb < 5.0:
            status = "degraded"
        return {
            "status":   status,
            "free_gb":  free_gb,
            "total_gb": total_gb,
            "used_pct": used_pct,
        }
    except Exception as e:
        return {"status": "error", "detail": str(e)}


def _check_memory() -> dict:
    """Check process memory usage via /proc/self/status (Linux) or psutil."""
    try:
        import resource
        mem_kb   = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        mem_mb   = round(mem_kb / 1024, 1)   # Linux returns kB
        status   = "ok" if mem_mb < 512 else ("degraded" if mem_mb < 1024 else "error")
        return {"status": status, "used_mb": mem_mb}
    except Exception:
        pass

    try:
        import psutil
        proc     = psutil.Process()
        mem_mb   = round(proc.memory_info().rss / (1024 * 1024), 1)
        used_pct = round(psutil.virtual_memory().percent, 1)
        status   = "ok" if used_pct < 80 else ("degraded" if used_pct < 90 else "error")
        return {"status": status, "used_mb": mem_mb, "system_pct": used_pct}
    except Exception as e:
        return {"status": "unknown", "detail": str(e)}


# ══════════════════════════════════════════════════════════════════════════════
# SHALLOW HEALTH (fast, no external calls)
# ══════════════════════════════════════════════════════════════════════════════

def build_shallow_health(
    circuit_breakers: dict,
    rate_limiter_stats: dict,
    active_alerts: int,
) -> dict:
    """
    Assembles a shallow health response that never makes external I/O.
    Used by load balancers — must return in <10ms.
    """
    # Determine overall status from circuit breakers
    cb_states = [v.get("state", "closed") for v in circuit_breakers.values()]
    if any(s == "open" for s in cb_states):
        status = "degraded"
    else:
        status = "ok"

    return {
        "status":           status,
        "version":          VERSION,
        "uptime_s":         int(time.monotonic() - _started_at),
        "circuit_breakers": circuit_breakers,
        "rate_limiter":     rate_limiter_stats,
        "active_alerts":    active_alerts,
    }


# ══════════════════════════════════════════════════════════════════════════════
# DEEP HEALTH  (probes all dependencies)
# ══════════════════════════════════════════════════════════════════════════════

async def build_deep_health(
    gemini_api_key:     str,
    smartflo_api_key:   str,
    pinecone_host:      str,
    pinecone_api_key:   str,
    circuit_breakers:   dict,
    rate_limiter_stats: dict,
    active_alerts:      int,
    log_dir:            str = "logs",
) -> dict:
    """
    Run all dependency probes concurrently and return a full health report.
    """
    import asyncio

    gemini_result, smartflo_result, pinecone_result = await asyncio.gather(
        _probe_gemini(gemini_api_key),
        _probe_smartflo(smartflo_api_key),
        _probe_pinecone(pinecone_host, pinecone_api_key),
        return_exceptions=True,
    )

    disk_result   = _check_disk(log_dir)
    memory_result = _check_memory()

    def _safe(r):
        if isinstance(r, Exception):
            return {"status": "error", "detail": str(r)}
        return r

    checks = {
        "gemini":   _safe(gemini_result),
        "smartflo": _safe(smartflo_result),
        "pinecone": _safe(pinecone_result),
        "disk":     disk_result,
        "memory":   memory_result,
    }

    statuses = [c.get("status", "unknown") for c in checks.values()]
    if "error" in statuses:
        overall = "down"
    elif "degraded" in statuses:
        overall = "degraded"
    else:
        overall = "ok"

    return {
        "status":           overall,
        "version":          VERSION,
        "uptime_s":         int(time.monotonic() - _started_at),
        "checks":           checks,
        "circuit_breakers": circuit_breakers,
        "rate_limiter":     rate_limiter_stats,
        "active_alerts":    active_alerts,
    }
