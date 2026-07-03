# analytics.py - Core Analytics Engine
import json
import logging
import os
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Any

logger = logging.getLogger(__name__)

LOG_DIR = Path(os.getenv("LOG_DIR", "logs"))

def _load_log(path: Path) -> Optional[Dict]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        logger.warning("Could not read log %s: %s", path, e)
        return None

def _date_range(days: int) -> List[str]:
    today = datetime.now(timezone.utc).date()
    return [(today - timedelta(days=i)).isoformat() for i in range(days)]

def _load_logs_for_dates(dates: List[str]) -> List[Dict]:
    records: List[Dict] = []
    for date_str in dates:
        date_dir = LOG_DIR / date_str
        if not date_dir.exists():
            continue
        for log_file in sorted(date_dir.glob("*.json")):
            if log_file.name.endswith(".recording.json"):
                continue
            record = _load_log(log_file)
            if record:
                records.append(record)
    return records

def _safe_div(a: float, b: float) -> float:
    return round(a / b * 100, 1) if b > 0 else 0.0

def _compute_summary(records: List[Dict], label: str) -> Dict:
    if not records:
        return _empty_summary(label)

    total           = len(records)
    inbound         = sum(1 for r in records if r.get("direction") == "inbound")
    outbound        = sum(1 for r in records if r.get("direction") == "outbound")
    resolved        = sum(1 for r in records if r.get("outcome") == "resolved")
    escalated       = sum(1 for r in records if r.get("outcome") == "escalated")
    abandoned       = sum(1 for r in records if r.get("outcome") == "abandoned")
    with_errors     = sum(1 for r in records if r.get("errors"))

    durations = [r.get("duration_secs", 0) for r in records]
    avg_duration  = round(sum(durations) / total) if total else 0
    max_duration  = max(durations) if durations else 0
    min_duration  = min(durations) if durations else 0

    all_tool_calls: List[Dict] = []
    for r in records:
        all_tool_calls.extend(r.get("tool_calls", []))

    tool_total   = len(all_tool_calls)
    tool_success = sum(1 for t in all_tool_calls if t.get("success"))
    tool_latencies = [t.get("duration_ms", 0) for t in all_tool_calls]
    avg_tool_ms  = round(sum(tool_latencies) / tool_total) if tool_total else 0

    tool_counts: Dict[str, Dict] = defaultdict(lambda: {"calls": 0, "success": 0, "total_ms": 0})
    for t in all_tool_calls:
        name = t.get("name", "unknown")
        tool_counts[name]["calls"]    += 1
        tool_counts[name]["success"]  += int(t.get("success", False))
        tool_counts[name]["total_ms"] += t.get("duration_ms", 0)

    top_tools = sorted(
        [
            {
                "name":       name,
                "calls":      v["calls"],
                "success_rate": _safe_div(v["success"], v["calls"]),
                "avg_ms":     round(v["total_ms"] / v["calls"]) if v["calls"] else 0,
            }
            for name, v in tool_counts.items()
        ],
        key=lambda x: x["calls"],
        reverse=True,
    )

    all_kb: List[Dict] = []
    for r in records:
        all_kb.extend(r.get("kb_retrievals", []))

    kb_total      = len(all_kb)
    kb_with_ctx   = sum(1 for k in all_kb if k.get("char_count", 0) > 0)

    all_latencies: List[int] = []
    for r in records:
        all_latencies.extend(r.get("latencies", []))
    
    avg_latency = round(sum(all_latencies) / len(all_latencies)) if all_latencies else 0

    hourly: Dict[int, int] = defaultdict(int)
    for r in records:
        started = r.get("started_at", "")
        if started:
            try:
                hour = datetime.fromisoformat(started).hour
                hourly[hour] += 1
            except Exception:
                pass

    hourly_distribution = [{"hour": h, "calls": hourly.get(h, 0)} for h in range(24)]

    outcome_counts: Dict[str, int] = defaultdict(int)
    for r in records:
        outcome_counts[r.get("outcome", "unknown")] += 1

    outcome_distribution = [{"outcome": k, "count": v} for k, v in sorted(outcome_counts.items())]

    turn_counts = [len(r.get("transcript", [])) for r in records]
    avg_turns   = round(sum(turn_counts) / total) if total else 0

    return {
        "label":            label,
        "generated_at":     datetime.now(timezone.utc).isoformat(),
        "total_calls":      total,
        "inbound":          inbound,
        "outbound":         outbound,
        "resolved":         resolved,
        "escalated":        escalated,
        "abandoned":        abandoned,
        "resolution_rate":  _safe_div(resolved,  total),
        "escalation_rate":  _safe_div(escalated, total),
        "error_rate":       _safe_div(with_errors, total),
        "avg_duration_secs": avg_duration,
        "total_duration_secs": sum(durations),
        "max_duration_secs": max_duration,
        "min_duration_secs": min_duration,
        "avg_turns":         avg_turns,
        "avg_latency_ms":    avg_latency,
        "tool_calls_total":   tool_total,
        "tool_success_rate":  _safe_div(tool_success, tool_total),
        "avg_tool_ms":        avg_tool_ms,
        "top_tools":          top_tools,
        "kb_retrievals_total": kb_total,
        "kb_hit_rate":         _safe_div(kb_with_ctx, kb_total),
        "hourly_distribution":  hourly_distribution,
        "outcome_distribution": outcome_distribution,
    }

def _empty_summary(label: str) -> Dict:
    return {
        "label": label,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_calls": 0,
        "inbound": 0, "outbound": 0,
        "resolved": 0, "escalated": 0, "abandoned": 0,
        "resolution_rate": 0.0, "escalation_rate": 0.0, "error_rate": 0.0,
        "avg_duration_secs": 0, "total_duration_secs": 0, "max_duration_secs": 0, "min_duration_secs": 0,
        "avg_turns": 0, "avg_latency_ms": 0,
        "tool_calls_total": 0, "tool_success_rate": 0.0, "avg_tool_ms": 0,
        "top_tools": [],
        "kb_retrievals_total": 0, "kb_hit_rate": 0.0,
        "hourly_distribution": [{"hour": h, "calls": 0} for h in range(24)],
        "outcome_distribution": [],
    }

ALERT_THRESHOLDS = {
    "escalation_rate_pct":  float(os.getenv("ALERT_ESCALATION_PCT",   "30")),
    "error_rate_pct":       float(os.getenv("ALERT_ERROR_PCT",         "10")),
    "tool_success_rate_pct":float(os.getenv("ALERT_TOOL_SUCCESS_PCT",  "80")),
    "kb_hit_rate_pct":      float(os.getenv("ALERT_KB_HIT_PCT",        "50")),
    "avg_duration_secs":    float(os.getenv("ALERT_AVG_DURATION_SECS", "600")),
    "min_calls_for_alert":  int(os.getenv("ALERT_MIN_CALLS",           "5")),
}

def _compute_alerts(summary: Dict) -> List[Dict]:
    alerts: List[Dict] = []
    total = summary.get("total_calls", 0)
    if total < ALERT_THRESHOLDS["min_calls_for_alert"]:
        return alerts

    def _alert(level, metric, message, value, threshold):
        alerts.append({"level": level, "metric": metric, "message": message, "value": value, "threshold": threshold})

    esc = summary.get("escalation_rate", 0)
    if esc > ALERT_THRESHOLDS["escalation_rate_pct"]:
        level = "critical" if esc > ALERT_THRESHOLDS["escalation_rate_pct"] * 1.5 else "warning"
        _alert(level, "escalation_rate", f"Escalation rate {esc}% exceeds threshold {ALERT_THRESHOLDS['escalation_rate_pct']}%", esc, ALERT_THRESHOLDS["escalation_rate_pct"])

    err = summary.get("error_rate", 0)
    if err > ALERT_THRESHOLDS["error_rate_pct"]:
        _alert("critical", "error_rate", f"Error rate {err}% exceeds threshold {ALERT_THRESHOLDS['error_rate_pct']}%", err, ALERT_THRESHOLDS["error_rate_pct"])

    tool_rate = summary.get("tool_success_rate", 100)
    if summary.get("tool_calls_total", 0) > 0 and tool_rate < ALERT_THRESHOLDS["tool_success_rate_pct"]:
        _alert("warning", "tool_success_rate", f"Tool success rate {tool_rate}% below threshold {ALERT_THRESHOLDS['tool_success_rate_pct']}%", tool_rate, ALERT_THRESHOLDS["tool_success_rate_pct"])

    kb_rate = summary.get("kb_hit_rate", 100)
    if summary.get("kb_retrievals_total", 0) > 0 and kb_rate < ALERT_THRESHOLDS["kb_hit_rate_pct"]:
        _alert("warning", "kb_hit_rate", f"KB hit rate {kb_rate}% below threshold {ALERT_THRESHOLDS['kb_hit_rate_pct']}%", kb_rate, ALERT_THRESHOLDS["kb_hit_rate_pct"])

    avg_dur = summary.get("avg_duration_secs", 0)
    if avg_dur > ALERT_THRESHOLDS["avg_duration_secs"]:
        _alert("warning", "avg_duration", f"Average call duration {avg_dur}s exceeds threshold {int(ALERT_THRESHOLDS['avg_duration_secs'])}s", avg_dur, ALERT_THRESHOLDS["avg_duration_secs"])

    return alerts

class AnalyticsEngine:
    def get_summary(self, days: int = 7) -> Dict:
        dates   = _date_range(days)
        records = _load_logs_for_dates(dates)
        label   = f"Last {days} day{'s' if days != 1 else ''}"
        return _compute_summary(records, label)

    def get_daily_summaries(self, days: int = 30) -> List[Dict]:
        results = []
        for date_str in reversed(_date_range(days)):
            date_dir = LOG_DIR / date_str
            if not date_dir.exists():
                results.append({**_empty_summary(date_str), "date": date_str})
                continue
            records = []
            for log_file in date_dir.glob("*.json"):
                r = _load_log(log_file)
                if r: records.append(r)
            summary = _compute_summary(records, date_str)
            summary["date"] = date_str
            results.append(summary)
        return results

    def get_calls(self, date: str = "", direction: str = "", outcome: str = "", limit: int = 50, offset: int = 0) -> Dict:
        search_dates = [date] if date else _date_range(7)
        records = []
        for date_str in search_dates:
            date_dir = LOG_DIR / date_str
            if not date_dir.exists(): continue
            for log_file in sorted(date_dir.glob("*.json"), reverse=True):
                r = _load_log(log_file)
                if not r: continue
                if direction and r.get("direction") != direction: continue
                if outcome and r.get("outcome") != outcome: continue
                records.append(r)
        
        # Sort all records by started_at descending
        records.sort(key=lambda x: x.get("started_at", ""), reverse=True)
        
        total  = len(records)
        paged  = records[offset : offset + limit]
        calls = []
        for r in paged:
            lats = r.get("latencies", [])
            avg_l = round(sum(lats) / len(lats)) if lats else 0
            calls.append({
                "call_sid": r.get("call_sid"), 
                "direction": r.get("direction"), 
                "started_at": r.get("started_at"), 
                "duration_secs": r.get("duration_secs"), 
                "outcome": r.get("outcome"), 
                "stats": r.get("stats", {}), 
                "has_errors": bool(r.get("errors")),
                "recording": r.get("recording"),
                "caller_phone": r.get("caller_phone") or r.get("from"),
                "avg_latency": avg_l
            })
        return {"total": total, "calls": calls, "date": date or "Last 7 Days"}

    def get_call(self, call_sid: str, date: str = "") -> Optional[Dict]:
        search_dates = [date] if date else _date_range(7)
        for date_str in search_dates:
            log_path = LOG_DIR / date_str / f"{call_sid}.json"
            if log_path.exists(): return _load_log(log_path)
        return None

    def get_active_alerts(self, days: int = 1) -> List[Dict]:
        summary = self.get_summary(days=days)
        return _compute_alerts(summary)

    def search_transcripts(self, query: str, days: int = 7, limit: int = 20) -> List[Dict]:
        query_lower = query.lower()
        results: List[Dict] = []
        for date_str in _date_range(days):
            date_dir = LOG_DIR / date_str
            if not date_dir.exists(): continue
            for log_file in date_dir.glob("*.json"):
                r = _load_log(log_file)
                if not r: continue
                matched_turns = [t for t in r.get("transcript", []) if query_lower in t.get("text", "").lower()]
                if matched_turns:
                    results.append({"call_sid": r.get("call_sid"), "direction": r.get("direction"), "started_at": r.get("started_at"), "outcome": r.get("outcome"), "matched_turns": matched_turns})
                if len(results) >= limit: return results
        return results
