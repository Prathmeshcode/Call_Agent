"""
CALL LOGGER 

Records every call session to structured JSON logs so you can:
  • Debug issues by replaying the full call transcript
  • Measure tool call success / failure rates
  • Track how often the KB returns useful context
  • Build dashboards and reports later

Log files are written to:
    logs/
    └── YYYY-MM-DD/
        └── <call_sid>.json

Each file contains:
    {
      "call_sid":       "CA...",
      "stream_sid":     "MZ...",
      "direction":      "inbound" | "outbound",
      "started_at":     "2025-05-13T10:30:00Z",
      "ended_at":       "2025-05-13T10:34:22Z",
      "duration_secs":  262,
      "transcript":     [...],     # list of {role, text, timestamp}
      "tool_calls":     [...],     # list of {name, input, result, duration_ms}
      "kb_retrievals":  [...],     # list of {query, sources, char_count}
      "outcome":        "resolved" | "escalated" | "unknown",
      "errors":         [...]
    }

Usage in main_live.py:
    logger_session = CallLogger(call_sid, stream_sid, direction)
    logger_session.add_transcript("caller", "What's my balance?")
    logger_session.add_tool_call("check_account_balance", {...}, {...}, 120)
    logger_session.add_kb_retrieval("balance inquiry", ["billing.txt"], 450)
    await logger_session.save()
"""

from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Dict, Optional

logger = logging.getLogger(__name__)

LOG_DIR = Path(os.getenv("LOG_DIR", "logs"))


class CallLogger:
    """
    Accumulates structured data about a single call session
    and persists it to disk when the call ends.
    """

    def __init__(
        self,
        call_sid: str,
        stream_sid: str = "",
        direction: str = "unknown",
    ):
        self.call_sid   = call_sid or "unknown"
        self.stream_sid = stream_sid
        self.direction  = direction

        self._started_at: float   = time.time()
        self._ended_at:   float   = 0.0

        self.transcript:    List[Dict] = []
        self.tool_calls:    List[Dict] = []
        self.latencies:     List[int]  = [] # Latency in ms for each response turn
        self.kb_retrievals: List[Dict] = []
        self.errors:        List[str]  = []
        self.outcome:       str        = "unknown"

    # ── Public API ─────────────────────────────────────────────────────────────

    def add_latency(self, ms: int) -> None:
        """Record the conversational latency for a turn."""
        if ms > 0:
            self.latencies.append(ms)

    def add_transcript(self, role: str, text: str) -> None:
        """
        Record one turn of the conversation.

        Args:
            role:  "caller" | "agent"
            text:  Transcribed text
        """
        if not text.strip():
            return
        self.transcript.append({
            "role":      role,
            "text":      text.strip(),
            "timestamp": self._iso_now(),
        })
        logger.info("[%s] %s", role.upper(), text.strip()[:120])

    def add_tool_call(
        self,
        tool_name:   str,
        tool_input:  dict,
        tool_result: dict,
        duration_ms: int = 0,
    ) -> None:
        """
        Record one tool execution.

        Args:
            tool_name:   Name of the tool that was called
            tool_input:  Arguments passed to the tool
            tool_result: JSON result returned by the tool
            duration_ms: How long the tool took (milliseconds)
        """
        success = "error" not in tool_result
        self.tool_calls.append({
            "name":        tool_name,
            "input":       tool_input,
            "result":      tool_result,
            "success":     success,
            "duration_ms": duration_ms,
            "timestamp":   self._iso_now(),
        })
        status = "✅" if success else "❌"
        logger.info(
            "%s Tool: %s | %dms | success=%s",
            status, tool_name, duration_ms, success,
        )

    def add_kb_retrieval(
        self,
        query:      str,
        sources:    List[str],
        char_count: int = 0,
    ) -> None:
        """
        Record one KB retrieval event.

        Args:
            query:      The utterance used to query the KB
            sources:    List of document sources that matched
            char_count: Total characters of context returned
        """
        self.kb_retrievals.append({
            "query":      query[:200],   # truncate long queries
            "sources":    sources,
            "char_count": char_count,
            "timestamp":  self._iso_now(),
        })

    def add_error(self, error: str) -> None:
        """Record an error that occurred during the call."""
        self.errors.append(f"{self._iso_now()} — {error}")
        logger.error("Call error: %s", error)

    def set_outcome(self, outcome: str) -> None:
        """
        Mark the call outcome.

        Args:
            outcome: "resolved" | "escalated" | "abandoned" | "unknown"
        """
        self.outcome = outcome

    @property
    def log_dir(self) -> Path:
        """Returns the directory where this call's log will be stored."""
        date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        path = LOG_DIR / date_str
        path.mkdir(parents=True, exist_ok=True)
        return path

    async def save(self, rec_meta: dict = None) -> Path:
        """
        Persist the call log to disk.
        
        Args:
            rec_meta: Optional recording metadata to include in the log.
        """
        self._ended_at = time.time()
        duration = int(self._ended_at - self._started_at)

        payload = {
            "call_sid":       self.call_sid,
            "stream_sid":     self.stream_sid,
            "direction":      self.direction,
            "started_at":     self._iso(self._started_at),
            "ended_at":       self._iso(self._ended_at),
            "duration_secs":  duration,
            "outcome":        self.outcome,
            "recording":      rec_meta, # Store recording info if available
            "transcript":     self.transcript,
            "tool_calls":     self.tool_calls,
            "latencies":      self.latencies,
            "kb_retrievals":  self.kb_retrievals,
            "errors":         self.errors,
            # ── summary stats ──
            "stats": {
                "turns":              len(self.transcript),
                "tool_calls_total":   len(self.tool_calls),
                "tool_calls_success": sum(1 for t in self.tool_calls if t["success"]),
                "kb_retrievals":      len(self.kb_retrievals),
                "avg_tool_ms":        self._avg_tool_ms(),
                "avg_latency_ms":     round(sum(self.latencies) / len(self.latencies)) if self.latencies else 0,
            },
        }

        log_path = self.log_dir / f"{self.call_sid}.json"
        log_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

        logger.info(
            "📝 Call log saved: %s | %ds | turns=%d | tools=%d | outcome=%s",
            log_path, duration,
            len(self.transcript),
            len(self.tool_calls),
            self.outcome,
        )
        return log_path

    # ── Private helpers ────────────────────────────────────────────────────────

    @staticmethod
    def _iso_now() -> str:
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _iso(ts: float) -> str:
        return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()

    def _avg_tool_ms(self) -> int:
        if not self.tool_calls:
            return 0
        total = sum(t.get("duration_ms", 0) for t in self.tool_calls)
        return total // len(self.tool_calls)

    @staticmethod
    def purge_old_logs(retain_days: int = 90) -> int:
        """
        Delete log directories older than retain_days.
        Returns the number of directories deleted.
        """
        if not LOG_DIR.exists():
            return 0

        from datetime import timedelta
        cutoff  = datetime.now(timezone.utc) - timedelta(days=retain_days)
        deleted = 0

        for date_dir in LOG_DIR.iterdir():
            if not date_dir.is_dir():
                continue
            try:
                dir_date = datetime.strptime(date_dir.name, "%Y-%m-%d").replace(
                    tzinfo=timezone.utc
                )
            except ValueError:
                continue

            if dir_date < cutoff:
                import shutil
                shutil.rmtree(date_dir, ignore_errors=True)
                deleted += 1
                logger.info("🗑️  Purged old log dir: %s", date_dir)

        return deleted
