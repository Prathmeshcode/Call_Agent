"""
recording.py — Call Recording (Smartflo / Local Stream Capture)

Records calls by capturing the raw µ-law audio bytes received from the
Smartflo WebSocket media stream and writing them to disk as WAV files.
This is fully provider-agnostic — it does not depend on any external
telephony API for recording.

Recording pipeline:
  1. start_recording(call_sid)  → returns a RecordingSession handle
  2. write_chunk(session, data) → append raw µ-law bytes per media event
  3. stop_and_archive(session)  → flush buffer, write WAV, return metadata

WAV format:
  • Encoding : µ-law (CCITT)
  • Channels : 1 (mono)
  • Sample rate: 8000 Hz
  • Bit depth : 8-bit

Env vars:
  RECORDING_ENABLED=true          Master on/off switch
  RECORDING_DIR=recordings        Local storage directory
  RECORDING_RETAIN_DAYS=90        Purge recordings older than N days
  RECORDING_ANNOUNCE=true         Play consent announcement at call start
"""

from __future__ import annotations

import audioop
import logging
import os
import time
import wave
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

RECORDING_ENABLED     = os.getenv("RECORDING_ENABLED",     "true").lower() == "true"
RECORDING_DIR         = Path(os.getenv("RECORDING_DIR",    "recordings"))
RECORDING_RETAIN_DAYS = int(os.getenv("RECORDING_RETAIN_DAYS", "90"))
RECORDING_ANNOUNCE    = os.getenv("RECORDING_ANNOUNCE",    "true").lower() == "true"

_SAMPLE_RATE = 8000
_CHANNELS    = 1
_SAMPWIDTH   = 1   # µ-law is 1 byte per sample


# ── Recording session dataclass ───────────────────────────────────────────────

@dataclass
class RecordingSession:
    call_sid:   str
    started_at: float  = field(default_factory=time.monotonic)
    _buffer:    bytearray = field(default_factory=bytearray, repr=False)

    def append(self, mulaw_bytes: bytes) -> None:
        """Accumulate raw µ-law audio bytes from the Smartflo media stream."""
        self._buffer.extend(mulaw_bytes)

    @property
    def duration_s(self) -> int:
        return int(time.monotonic() - self.started_at)

    @property
    def has_audio(self) -> bool:
        return len(self._buffer) > 0


# ── Recording manager ─────────────────────────────────────────────────────────

class RecordingManager:
    """
    Manages per-call audio capture directly from the WebSocket stream.
    All I/O is synchronous (file writes), called from the async bridge
    via run_in_executor where needed to avoid blocking the event loop.
    """

    def __init__(self) -> None:
        RECORDING_DIR.mkdir(parents=True, exist_ok=True)
        logger.info(
            "RecordingManager: enabled=%s  retain=%dd  dir=%s",
            RECORDING_ENABLED, RECORDING_RETAIN_DAYS, RECORDING_DIR,
        )

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def start_recording(self, call_sid: str) -> Optional[RecordingSession]:
        """
        Create and return a RecordingSession for the given call.
        Returns None if recording is disabled.
        """
        if not RECORDING_ENABLED:
            return None
        session = RecordingSession(call_sid=call_sid)
        logger.info("⏺ Recording session started for call: %s", call_sid)
        return session

    def write_chunk(self, session: Optional[RecordingSession], mulaw_bytes: bytes) -> None:
        """
        Append a µ-law audio chunk to the recording buffer.
        Called on every 'media' WebSocket event while recording is active.
        No-op if session is None.
        """
        if session is not None:
            session.append(mulaw_bytes)

    def stop_and_archive(
        self,
        session:  Optional[RecordingSession],
        log_dir:  Optional[Path] = None,
    ) -> Optional[dict]:
        """
        Flush the audio buffer and write it to a WAV file on disk.
        Returns metadata dict, or None if recording is disabled/empty.
        """
        if session is None or not session.has_audio:
            return None

        try:
            date_str  = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            date_dir  = RECORDING_DIR / date_str
            date_dir.mkdir(parents=True, exist_ok=True)
            dest_path = date_dir / f"{session.call_sid}.wav"

            # Write WAV with µ-law encoding
            with wave.open(str(dest_path), "wb") as wf:
                wf.setnchannels(_CHANNELS)
                wf.setsampwidth(_SAMPWIDTH)
                wf.setframerate(_SAMPLE_RATE)
                wf.setcomptype("ULAW", "CCITT µ-law")
                wf.writeframes(bytes(session._buffer))

            size_bytes = dest_path.stat().st_size
            metadata = {
                "call_sid":   session.call_sid,
                "duration_s": session.duration_s,
                "local_path": str(dest_path),
                "size_bytes": size_bytes,
                "status":     "completed",
            }

            # Save metadata JSON alongside the call log when log_dir is given
            if log_dir:
                import json
                meta_path = Path(log_dir) / f"{session.call_sid}.recording.json"
                meta_path.write_text(
                    json.dumps(metadata, indent=2, ensure_ascii=False),
                    encoding="utf-8",
                )

            logger.info(
                "📼 Recording archived: %s | %ds | %d bytes | %s",
                session.call_sid, session.duration_s, size_bytes, dest_path,
            )
            return metadata

        except Exception as e:
            logger.error("Recording archive error for %s: %s", session.call_sid, e)
            return None

    # ── Purge old recordings ──────────────────────────────────────────────────

    def purge_old_recordings(self) -> int:
        """
        Delete recording directories older than RECORDING_RETAIN_DAYS.
        Intended to be called from the daily maintenance task.
        Returns the number of directories deleted.
        """
        if not RECORDING_DIR.exists():
            return 0

        cutoff  = datetime.now(timezone.utc) - timedelta(days=RECORDING_RETAIN_DAYS)
        deleted = 0

        for date_dir in RECORDING_DIR.iterdir():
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
                logger.info("🗑️  Purged old recording dir: %s", date_dir)

        return deleted


# ── Consent announcement text ─────────────────────────────────────────────────

CONSENT_ANNOUNCEMENT_MARATHI = (
    "हे संभाषण गुणवत्ता आणि प्रशिक्षणाच्या उद्देशाने रेकॉर्ड केले जाऊ शकते."
)

CONSENT_ANNOUNCEMENT_HINDI = (
    "यह कॉल गुणवत्ता और प्रशिक्षण के उद्देश्य के लिए रिकॉर्ड की जा सकती है।"
)
