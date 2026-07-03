import asyncio
import json
import base64
import audioop
from contextlib import asynccontextmanager
import httpx
import logging
import time
import os
from fastapi import FastAPI, WebSocket, Request, Query
from fastapi.responses import Response, JSONResponse, HTMLResponse
from starlette.websockets import WebSocketDisconnect
from google import genai
from google.genai import types
from dotenv import load_dotenv

# Production Components
from health import build_shallow_health, build_deep_health
from recording import RecordingManager, RecordingSession, RECORDING_ANNOUNCE

# Core Components
from tools import ToolExecutor, SYSTEM_MESSAGE, SYSTEM_MESSAGE_OUTBOUND
from knowledge_base import KnowledgeBaseManager
from call_logger import CallLogger
from analytics import AnalyticsEngine
from dashboard import DASHBOARD_HTML
from middleware import RateLimiter, CircuitBreaker, CircuitOpenError, RequestLoggerMiddleware, retry_async

# Campaign Engine Components
from campaign import campaign_store, fire_result_webhook, fire_start_webhook, classify_outcome, http_client
from outbound_routes import router as outbound_router, init_router

load_dotenv()

import database
from providers import groq_provider

VOICE_PROVIDER = os.getenv("VOICE_PROVIDER", "gemini").lower()
DEMO_MODE = os.getenv("DEMO_MODE", "false").lower() == "true"

# =============================================================================
# CONFIGURATION
# =============================================================================

GOOGLE_API_KEY          = os.getenv("GOOGLE_API_KEY")
GOOGLE_API_KEY_OUTBOUND = os.getenv("GOOGLE_API_KEY_OUTBOUND") or GOOGLE_API_KEY
MODEL                   = "gemini-3.1-flash-live-preview"
PORT                    = int(os.getenv("PORT", 5050))
PUBLIC_URL              = os.getenv("PUBLIC_URL", "").strip()

SMARTFLO_API_KEY   = os.getenv("SMARTFLO_API_KEY", "").strip()
SMARTFLO_FROM_NUMBER = os.getenv("SMARTFLO_FROM_NUMBER", "").strip()
ALERT_WEBHOOK_URL  = os.getenv("ALERT_WEBHOOK_URL", "").strip()
ADMIN_TOKEN        = os.getenv("ADMIN_TOKEN", "your_secret_admin_token_here").strip()
PINECONE_API_KEY   = os.getenv("PINECONE_API_KEY", "").strip()
PINECONE_HOST      = os.getenv("PINECONE_HOST", "").strip()
LOG_RETAIN_DAYS    = int(os.getenv("LOG_RETAIN_DAYS", "90"))

# RMS threshold for mobile-compatible speech detection.
# Mobile PSTN audio arrives at RMS 20-80 (3 codec stages compress amplitude).
# Threshold of 30 catches mobile speech peaks while blocking true digital silence.
# We use this with a 1.2s hangover window so natural pauses don't cut off speech.
SPEECH_RMS_THRESHOLD = 30

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s.%(msecs)03d - %(levelname)s - %(message)s',
    datefmt='%H:%M:%S'
)
logger = logging.getLogger("bridge")

SYSTEM_PROMPT = SYSTEM_MESSAGE

from tools import TOOLS as TOOLS_LIST

def uppercase_schema_types(schema: dict) -> dict:
    if not isinstance(schema, dict):
        return schema
    new_schema = {}
    for k, v in schema.items():
        if k == "type" and isinstance(v, str):
            new_schema[k] = v.upper()
        elif k in {"minLength", "maxLength", "minItems", "maxItems", "minProperties", "maxProperties",
                   "min_length", "max_length", "min_items", "max_items", "min_properties", "max_properties"}:
            new_schema[k] = str(v)
        elif isinstance(v, dict):
            new_schema[k] = uppercase_schema_types(v)
        elif isinstance(v, list):
            new_schema[k] = [uppercase_schema_types(item) if isinstance(item, dict) else item for item in v]
        else:
            new_schema[k] = v
    return new_schema

GEMINI_TOOLS_INBOUND = [
    types.Tool(
        function_declarations=[
            types.FunctionDeclaration(
                name=t["name"],
                description=t["description"],
                parameters=types.Schema(**uppercase_schema_types(t["parameters"]))
            ) for t in TOOLS_LIST
        ]
    )
]

# Outbound calls should only have access to end_call
GEMINI_TOOLS_OUTBOUND = [
    types.Tool(
        function_declarations=[
            types.FunctionDeclaration(
                name=t["name"],
                description=t["description"],
                parameters=types.Schema(**uppercase_schema_types(t["parameters"]))
            ) for t in TOOLS_LIST if t["name"] == "end_call"
        ]
    )
]

# ── Production Protection ───────────────────
limiter   = RateLimiter()
cb_gemini = CircuitBreaker("gemini", failure_threshold=5, recovery_timeout=60)
cb_tools  = CircuitBreaker("tools",  failure_threshold=3, recovery_timeout=30)

# Global concurrency control
MAX_CONCURRENT_CALLS     = int(os.getenv("MAX_CONCURRENT_CALLS", "10"))
active_websocket_connections = 0

genai_client          = genai.Client(api_key=GOOGLE_API_KEY,          http_options={'api_version': 'v1alpha'})
genai_client_outbound = genai.Client(api_key=GOOGLE_API_KEY_OUTBOUND, http_options={'api_version': 'v1alpha'})
kb_manager            = KnowledgeBaseManager()
tool_executor         = ToolExecutor(kb=kb_manager)
analytics             = AnalyticsEngine()
recording_manager     = RecordingManager()

@asynccontextmanager
async def lifespan(app: FastAPI):
    await kb_manager.start()
    asyncio.create_task(_alert_checker_loop())
    asyncio.create_task(_daily_maintenance_loop())

    init_router(
        smartflo_api_key     = SMARTFLO_API_KEY,
        from_number          = SMARTFLO_FROM_NUMBER,
        public_url           = PUBLIC_URL,
        rate_limiter         = limiter,
        admin_token          = ADMIN_TOKEN,
        max_concurrent_calls = MAX_CONCURRENT_CALLS,
    )
    logger.info("✅ Core systems initialized with RateLimiter, CircuitBreakers, and Maintenance")
    yield
    # Clean up persistent HTTP client on shutdown
    await http_client.aclose()
    logger.info("🛑 Shared HTTP client connection pool closed")

app    = FastAPI(title="Gemini Live (Production Hardened)", lifespan=lifespan)

# Add middleware
app.add_middleware(RequestLoggerMiddleware)

# Include Campaign Outbound Router
app.include_router(outbound_router)

# ── Alert Dispatcher ──────────────────────────────────────────────────────────
async def _dispatch_alerts(alerts: list) -> None:
    if not alerts or not ALERT_WEBHOOK_URL:
        return
    payload = {
        "source": "ai-call-agent",
        "fired_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "alerts": alerts,
        "summary": {
            "total": len(alerts),
            "critical": sum(1 for a in alerts if a["level"] == "critical"),
            "warning": sum(1 for a in alerts if a["level"] == "warning"),
        },
    }
    try:
        resp = await http_client.post(ALERT_WEBHOOK_URL, json=payload, timeout=10.0)
        logger.info("🔔 Alert webhook fired → %s (status=%d)", ALERT_WEBHOOK_URL, resp.status_code)
    except Exception as e:
        logger.error("Alert webhook failed: %s", e)

_last_alert_hash: str = ""
async def _alert_checker_loop():
    global _last_alert_hash
    while True:
        try:
            await asyncio.sleep(300) # 5 minutes
            alerts = analytics.get_active_alerts(days=1)
            if alerts:
                import hashlib
                h = hashlib.md5(json.dumps(alerts, sort_keys=True).encode()).hexdigest()
                if h != _last_alert_hash:
                    _last_alert_hash = h
                    asyncio.create_task(_dispatch_alerts(alerts))
        except Exception as e:
            logger.error("Alert checker error: %s", e)

async def _daily_maintenance_loop():
    """Purge old logs and recordings once a day."""
    while True:
        try:
            logger.info("🔧 Daily maintenance starting...")
            logs_deleted = CallLogger.purge_old_logs(LOG_RETAIN_DAYS)
            recs_deleted = recording_manager.purge_old_recordings()
            logger.info(f"🔧 Daily maintenance done: logs_purged={logs_deleted} recs_purged={recs_deleted}")
            
            # Wait 24 hours
            await asyncio.sleep(86400)
        except Exception as e:
            logger.error(f"Maintenance loop error: {e}")
            await asyncio.sleep(3600) # retry in an hour



# ── Health Checks ─────────────────────────────────────────────────────────────
@app.get("/health")
async def health_shallow():
    """Shallow health check for load balancers."""
    return build_shallow_health(
        circuit_breakers={
            "gemini": cb_gemini.stats(),
            "tools":  cb_tools.stats()
        },
        rate_limiter_stats=limiter.stats(),
        active_alerts=len(analytics.get_active_alerts(days=1))
    )

@app.get("/health/deep")
async def health_deep(request: Request):
    """Deep health check — probes all dependencies (Admin Only)."""
    # Simple Auth
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer ") or auth_header.split(" ")[1] != ADMIN_TOKEN:
        return JSONResponse({"error": "Unauthorized"}, status_code=401)

    return await build_deep_health(
        gemini_api_key    = GOOGLE_API_KEY,
        smartflo_api_key  = SMARTFLO_API_KEY,
        pinecone_host     = PINECONE_HOST,
        pinecone_api_key  = PINECONE_API_KEY,
        circuit_breakers  = {
            "gemini": cb_gemini.stats(),
            "tools":  cb_tools.stats()
        },
        rate_limiter_stats = limiter.stats(),
        active_alerts      = len(analytics.get_active_alerts(days=1)),
        log_dir            = "logs"
    )

# ── Recording Proxy ───────────────────────────────────────────────────────────
@app.get("/api/recordings/{call_sid}.mp3")
async def get_recording_audio(call_sid: str):
    """Serve the MP3 recording file for a given call."""
    from pathlib import Path
    rec_dir = Path("recordings")
    if not rec_dir.exists():
        return Response(status_code=404)
    for p in rec_dir.rglob(f"{call_sid}.mp3"):
        return Response(content=p.read_bytes(), media_type="audio/mpeg")
    return Response(content="Recording not found", status_code=404)

# ── Analytics API ─────────────────────────────────────────────────────────────
@app.get("/api/metrics/summary")
async def metrics_summary(days: int = Query(7, ge=1, le=90)):
    summary = analytics.get_summary(days=days)
    from analytics import _compute_alerts
    return JSONResponse({"summary": summary, "alerts": _compute_alerts(summary)})

@app.get("/api/metrics/daily")
async def metrics_daily(days: int = Query(30, ge=1, le=90)):
    return JSONResponse({"daily": analytics.get_daily_summaries(days=days)})

@app.get("/api/calls")
async def list_calls(date: str = "", direction: str = "", outcome: str = "", limit: int = 50, offset: int = 0):
    return JSONResponse(analytics.get_calls(date=date, direction=direction, outcome=outcome, limit=limit, offset=offset))

@app.get("/api/calls/{call_sid}")
async def get_call(call_sid: str, date: str = ""):
    record = analytics.get_call(call_sid, date=date)
    if not record: return JSONResponse({"error": "Call not found"}, status_code=404)
    return JSONResponse(record)

@app.get("/api/alerts")
async def get_alerts(days: int = Query(1, ge=1, le=7)):
    alerts = analytics.get_active_alerts(days=days)
    return JSONResponse({"alerts": alerts, "count": len(alerts)})

@app.get("/api/search")
async def search_transcripts(q: str = Query(..., min_length=2), days: int = 7, limit: int = 20):
    results = analytics.search_transcripts(q, days=days, limit=limit)
    return JSONResponse({"query": q, "results": results, "count": len(results)})

@app.get("/api/metrics/transfers")
async def get_transfers(limit: int = 20):
    try:
        api_base = os.getenv("API_BASE_URL", "http://localhost:5121")
        api_key  = os.getenv("INTERNAL_API_KEY", "")
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(
                f"{api_base}/api/call-transfer/recent?limit={limit}",
                headers={"x-internal-api-key": api_key}
            )
            if resp.status_code == 200:
                data = resp.json()
                return JSONResponse(data.get("data", []))
            return JSONResponse([], status_code=resp.status_code)
    except Exception as e:
        logger.error(f"Error proxying transfers: {e}")
        return JSONResponse([])

# ── Update Request Admin API ──────────────────────────────────────────────────
@app.get("/api/updates/pending")
async def get_pending_updates():
    """Proxy to fetch pending update requests from .NET backend."""
    try:
        logger.info("🔍 Dashboard requesting pending updates...")
        data = await tool_executor.get_pending_update_requests()
        logger.info(f"✅ Received {len(data.get('data', [])) if isinstance(data, dict) else 0} updates from backend.")
        return data
    except Exception as e:
        logger.error(f"❌ Error fetching pending updates: {e}")
        return JSONResponse({"success": False, "message": str(e)}, status_code=500)

@app.post("/api/updates/approve")
async def approve_update(request: Request):
    """Proxy to approve an update request via .NET backend."""
    try:
        data = await request.json()
        return await tool_executor.approve_update_request(
            request_id=data.get("requestId"),
            reviewed_by=data.get("reviewedBy", "Officer")
        )
    except Exception as e:
        logger.error(f"Error approving update: {e}")
        return JSONResponse({"success": False, "message": str(e)}, status_code=500)

@app.post("/api/updates/reject")
async def reject_update(request: Request):
    """Proxy to reject an update request via .NET backend."""
    try:
        data = await request.json()
        return await tool_executor.reject_update_request(
            request_id=data.get("requestId"),
            reviewed_by=data.get("reviewedBy", "Officer"),
            rejection_reason=data.get("rejectionReason", "No reason provided")
        )
    except Exception as e:
        logger.error(f"Error rejecting update: {e}")
        return JSONResponse({"success": False, "message": str(e)}, status_code=500)

@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard():
    from dashboard import DASHBOARD_HTML
    return HTMLResponse(content=DASHBOARD_HTML)

@app.get("/demo", response_class=HTMLResponse)
async def demo():
    from demo_page import DEMO_HTML
    return HTMLResponse(content=DEMO_HTML)

@app.post("/call-status")
async def call_status(request: Request):
    """
    Call status webhook from Smartflo.
    Called when a call transitions to a final state (completed, busy,
    no-answer, failed). Captures outcomes for campaign reporting.
    """
    try:
        # Smartflo sends JSON (unlike Twilio's form-encoded body)
        try:
            payload = await request.json()
        except Exception:
            # Fallback: form-encoded payload
            from urllib.parse import parse_qs
            body = await request.body()
            parsed = {k: v[0] for k, v in parse_qs(body.decode("utf-8")).items()}
            payload = parsed

        call_id     = payload.get("call_id") or payload.get("callId") or payload.get("CallSid", "")
        call_status = (
            payload.get("status") or payload.get("call_status") or payload.get("CallStatus", "")
        ).lower()

        logger.info("📞 Smartflo Status Webhook | call_id: %s | status: %s", call_id, call_status)

        if not call_id:
            return Response(status_code=400)

        ctx = campaign_store.get(call_id)
        if ctx and call_status in ("busy", "no-answer", "no_answer", "failed", "canceled", "unanswered"):
            campaign_store.complete(call_id)
            outcome  = "no_answer" if "answer" in call_status else call_status
            summary  = f"Call did not connect. Smartflo final status: {call_status}."
            asyncio.create_task(
                fire_result_webhook(ctx, outcome, 0, summary, "")
            )
            logger.info("🔔 Webhook fired for unanswered campaign call %s (status=%s)", call_id, call_status)

        return Response(status_code=204)
    except Exception as e:
        logger.error("Error in call_status webhook: %s", e, exc_info=True)
        return Response(status_code=500)

# =============================================================================
# REALTIME BRIDGE
# =============================================================================

@app.websocket("/media-stream")
async def media_stream(websocket: WebSocket):
    global active_websocket_connections
    call_start_time = time.time()
    
    # ── Authenticate WebSocket Handshake ──
    token = (
        websocket.query_params.get("token")
        or websocket.headers.get("x-api-key")
        or websocket.headers.get("X-API-Key")
    )
    if not token and "authorization" in websocket.headers:
        auth_header = websocket.headers["authorization"]
        if auth_header.startswith("Bearer "):
            token = auth_header[7:]

    if not DEMO_MODE and ADMIN_TOKEN and token != ADMIN_TOKEN:
        logger.warning("❌ Rejected WebSocket connection: Unauthorized or missing authentication header")
        await websocket.close(code=4003)
        return

    await websocket.accept()
    active_websocket_connections += 1
    logger.info("✓ WebSocket connected | active_connections: %d", active_websocket_connections)

    call_log: CallLogger | None = None
    stream_sid   = None
    call_sid     = None
    caller_phone = None
    recording_session = None
    call_context = None
    
    # Reset per-call tool state (isolated to WebSocket session)
    last_property_no = None
    last_owner_name  = None
    last_intent      = "inquiry"
    
    # ── 1. Capture Twilio Start Event First ──────────────────────────────
    try:
        # Loop until we get the 'start' event (Twilio may send 'connected' first)
        while True:
            msg = await websocket.receive_text()
            packet = json.loads(msg)
            event_type = packet.get("event")
            
            if event_type == "connected":
                logger.info("✓ Twilio Stream Connected")
                continue
                
            if event_type == "start":
                stream_sid = packet["start"]["streamSid"]
                call_sid   = packet["start"].get("callSid") or f"GS-{int(time.time())}"
                
                # Support both Smartflo standard ('from') and Twilio/custom ('From') formats
                caller_phone = (
                    packet["start"].get("from")
                    or packet["start"].get("customParameters", {}).get("From")
                    or packet["start"].get("caller_phone")
                    or "unknown"
                )
                
                # Directly lookup campaign context by call_sid
                call_context = campaign_store.get(call_sid) if call_sid else None
                
                # Fallback: if not found, look up by dialed number (outbound campaign routing)
                if not call_context and call_sid and caller_phone != "unknown":
                    # Check both 'from' and 'to' fields
                    dialed_number = packet["start"].get("to") or caller_phone
                    call_context = campaign_store.get_by_number(dialed_number)
                    if call_context:
                        # Remap the context from the temporary SF-xxxx key to the real call_sid
                        campaign_store.remap(call_context.call_sid, call_sid)
                        # Notify n8n immediately about the mapping update (SF-xxxx -> real callSid)
                        asyncio.create_task(fire_start_webhook(call_context))
                
                direction = "outbound" if call_context else "inbound"
                logger.info(f"✓ Stream started: {stream_sid} | Call: {call_sid} | Direction: {direction}")
                
                call_log = CallLogger(call_sid, stream_sid, direction)
                is_demo_client = stream_sid.startswith("web") if stream_sid else False
                # Log call start to Supabase
                asyncio.create_task(database.db_create_call(call_sid, direction, caller_phone))
                try:
                    recording_session = recording_manager.start_recording(call_sid)
                except Exception as e:
                    logger.error(f"Recording init failed: {e}")
                break # Success
            
            logger.warning(f"Unexpected event while waiting for start: {event_type}")
    except WebSocketDisconnect as wsd:
        logger.info(f"WebSocket disconnected before call initialization completed: {wsd}")
        active_websocket_connections = max(0, active_websocket_connections - 1)
        return
    except Exception as e:
        logger.error(f"Failed to initialize call: {e}")
        active_websocket_connections = max(0, active_websocket_connections - 1)
        try:
            await websocket.close()
        except Exception:
            pass
        return

    # Send setup packet to client
    await websocket.send_text(json.dumps({
        "event": "setup",
        "provider": VOICE_PROVIDER
    }))

    # ── 2. Voice Provider Branching ──────────────────────────────────────
    if VOICE_PROVIDER == "groq":
        try:
            # Determine prompt based on call direction
            if call_context:
                base_prompt = SYSTEM_MESSAGE_OUTBOUND + "\n\n" + call_context.to_prompt_context()
            else:
                base_prompt = SYSTEM_MESSAGE
            
            # Send initial greeting to the user
            greeting = "Hello! I am your municipal assistant. How can I help you today?"
            asyncio.create_task(database.db_save_message(call_sid, "agent", greeting, latency_ms=0))
            
            # If the client is our Web Simulator, send greeting transcripts
            if is_demo_client:
                await websocket.send_text(json.dumps({
                    "event": "transcript",
                    "role": "agent",
                    "text": greeting
                }))
            # Send the text to speak to client
            await websocket.send_text(json.dumps({
                "event": "text",
                "text": greeting
            }))
            
            # Main message loop
            while True:
                data = await websocket.receive_text()
                packet = json.loads(data)
                event = packet.get("event")
                
                if event == "text":
                    user_text = packet.get("text", "").strip()
                    if not user_text:
                        continue
                    
                    logger.info(f"👤 User: {user_text}")
                    asyncio.create_task(database.db_save_message(call_sid, "user", user_text))
                    if call_log:
                        call_log.add_transcript("user", user_text)
                    
                    # Echo transcript back to the visualizer
                    if is_demo_client:
                        await websocket.send_text(json.dumps({
                            "event": "transcript",
                            "role": "user",
                            "text": user_text
                        }))
                        # Send typing indicator
                        await websocket.send_text(json.dumps({
                            "event": "typing"
                        }))
                    
                    # Generate completion response from Groq
                    resp = await groq_provider.generate_response(
                        call_sid=call_sid,
                        user_text=user_text,
                        tools_list=TOOLS_LIST,
                        system_prompt=base_prompt,
                        tool_executor=tool_executor,
                        caller_phone=caller_phone
                    )
                    
                    agent_text = resp["text"]
                    latency_ms = resp["total_latency_ms"]
                    logger.info(f"🤖 Agent: {agent_text} (latency: {latency_ms}ms)")
                    
                    # Save assistant response to DB
                    asyncio.create_task(database.db_save_message(call_sid, "agent", agent_text, latency_ms=latency_ms))
                    
                    # Update logger
                    if call_log:
                        call_log.add_transcript("agent", agent_text)
                        call_log.add_latency(latency_ms)
                        for tc in resp["tool_calls_executed"]:
                            call_log.add_tool_call(tc["name"], tc["args"], tc["result"], tc["latency_ms"])
                    
                    # Send response back to browser client
                    if is_demo_client:
                        # Clear typing state and show text speaking
                        await websocket.send_text(json.dumps({
                            "event": "speaking"
                        }))
                        await websocket.send_text(json.dumps({
                            "event": "transcript",
                            "role": "agent",
                            "text": agent_text
                        }))
                    await websocket.send_text(json.dumps({
                        "event": "text",
                        "text": agent_text
                    }))
                    
                elif event == "stop":
                    logger.info(f"🛑 Received stop event for {call_sid}")
                    raise WebSocketDisconnect(code=1000)
                    
            if call_log:
                call_log.set_outcome("resolved")
            raise WebSocketDisconnect(code=1000)
                
        except WebSocketDisconnect:
            logger.info(f"WebSocket disconnected in Groq loop: {call_sid}")
            raise
        except Exception as e:
            logger.error(f"Error in Groq voice pipeline loop: {e}", exc_info=True)
            raise WebSocketDisconnect(code=1000)
        finally:
            groq_provider.clear_history(call_sid)

    # ── 2. Gemini Connection with Retries ────────────────────────────────
    try:
        if cb_gemini.is_open():
            raise CircuitOpenError("gemini")
        max_retries = 3
        for attempt in range(max_retries):
            try:
                logger.info(f"Connecting to Gemini (Attempt {attempt+1}/{max_retries})...")
                
                # Determine prompt, tools, and API client based on inbound vs outbound campaign
                if call_context:
                    base_prompt = SYSTEM_MESSAGE_OUTBOUND + "\n\n" + call_context.to_prompt_context()
                    permitted_tools = GEMINI_TOOLS_OUTBOUND
                    active_client = genai_client_outbound
                    aad_disabled = False  # Outbound campaign is conversational/interruptible
                else:
                    base_prompt = SYSTEM_MESSAGE
                    permitted_tools = GEMINI_TOOLS_INBOUND
                    active_client = genai_client
                    aad_disabled = False  # Inbound call is interruptible

                async with active_client.aio.live.connect(
                    model=MODEL,
                    config=types.LiveConnectConfig(
                        system_instruction=types.Content(parts=[types.Part(text=base_prompt)]),
                        response_modalities=["AUDIO"],
                        speech_config=types.SpeechConfig(
                            voice_config=types.VoiceConfig(
                                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name="Aoede")
                            )
                        ),
                        generation_config=types.GenerateContentConfig(
                            temperature=0.7,
                        ),
                        tools=permitted_tools,
                    )
                ) as session:
                    logger.info("✓ Gemini session active")
                    await cb_gemini.record_success()

                    latency_tracker = {"user_stopped_timestamp": None, "latency_measured": False, "last_agent_audio_time": 0, "last_user_speech_time": 0}
                    outbound_buffer = bytearray()
                    
                    async def receive_from_gemini():
                        nonlocal call_log, stream_sid, call_sid, recording_session, latency_tracker, outbound_buffer, last_property_no, last_owner_name, last_intent
                        state_g2t = None
                        transfer_pending = None
                        try:
                            while True:
                                async for response in session.receive():
                                    if response.tool_call:
                                        for fn in response.tool_call.function_calls:
                                            # Execute tool calling in a background task so we don't block model audio streaming
                                            async def _run_tool_in_background(fn_call):
                                                nonlocal transfer_pending, last_property_no, last_owner_name, last_intent
                                                t0 = time.time()
                                                try:
                                                    res = await cb_tools.call(
                                                        retry_async,
                                                        tool_executor.execute_tool,
                                                        fn_call.name, 
                                                        dict(fn_call.args), 
                                                        call_sid=call_sid, 
                                                        caller_phone=caller_phone,
                                                        max_attempts=1,
                                                        base_delay=0.1,
                                                        label=fn_call.name
                                                    )
                                                except Exception as e:
                                                    logger.error(f"❌ Tool failed: {e}")
                                                    res = {"error": str(e)}

                                                if fn_call.name == "search_property" and isinstance(res, (dict, list)):
                                                    if isinstance(res, list) and len(res) == 1:
                                                        last_property_no = res[0].get("propertyNo")
                                                        last_owner_name = res[0].get("ownerName")
                                                    elif isinstance(res, dict) and res.get("propertyNo"):
                                                        last_property_no = res.get("propertyNo")
                                                        last_owner_name = res.get("ownerName")

                                                elapsed = int((time.time() - t0) * 1000)
                                                if call_log: call_log.add_tool_call(fn_call.name, fn_call.args, res, elapsed)
                                                await session.send_tool_response(function_responses=[types.FunctionResponse(name=fn_call.name, response=res, id=fn_call.id)])

                                                if fn_call.name == "end_call":
                                                    logger.info(f"🔚 Agent ending call: {call_sid}")
                                                    # Allow time for final audio to drain before closing
                                                    await asyncio.sleep(2.0)
                                                    # Close the WebSocket; Smartflo will terminate the call
                                                    await websocket.close()
                                                    if call_log: call_log.set_outcome("resolved")
                                                    return

                                                if isinstance(res, dict) and res.get("action") == "escalate":
                                                    target = res.get("target")
                                                    reason = res.get("reason", "No reason provided")
                                                    logger.info(f"⚡ Transfer requested for call {call_sid} to {target}. Reason: {reason}")
                                                    
                                                    # Log 'initiated' state to .NET API
                                                    try:
                                                        await tool_executor.log_call_transfer(
                                                            call_sid=call_sid,
                                                            caller_phone=caller_phone or "Unknown",
                                                            reason=reason,
                                                            status="initiated"
                                                        )
                                                    except Exception as err:
                                                        logger.error(f"Failed to log initiated transfer to .NET: {err}")
                                                    
                                                    # Set pending transfer context so we trigger it on turn complete
                                                    transfer_pending = {
                                                        "target": target,
                                                        "reason": reason
                                                    }

                                            asyncio.create_task(_run_tool_in_background(fn))

                                    sc = response.server_content
                                    if sc:
                                        if sc.interrupted and stream_sid and not aad_disabled:
                                            outbound_buffer.clear()
                                            await websocket.send_text(json.dumps({"event": "clear", "streamSid": stream_sid}))

                                        if sc.input_transcription:
                                            transcript = sc.input_transcription.text
                                            # User is active, reset latency measurement for the next response
                                            latency_tracker["latency_measured"] = False 
                                            if transcript and sc.input_transcription.finished:
                                                logger.info(f"👤 User: {transcript}")
                                                if call_log: call_log.add_transcript("user", transcript)
                                                asyncio.create_task(database.db_save_message(call_sid, "user", transcript))
                                                if is_demo_client:
                                                    await websocket.send_text(json.dumps({
                                                        "event": "transcript",
                                                        "role": "user",
                                                        "text": transcript
                                                    }))

                                        if sc.model_turn:
                                            for part in sc.model_turn.parts:
                                                if part.text:
                                                    logger.info(f"🤖 Agent: {part.text}")
                                                    if call_log: call_log.add_transcript("agent", part.text)
                                                    asyncio.create_task(database.db_save_message(call_sid, "agent", part.text))
                                                    if is_demo_client:
                                                        await websocket.send_text(json.dumps({
                                                            "event": "transcript",
                                                            "role": "agent",
                                                            "text": part.text
                                                        }))
                                                if part.inline_data:
                                                    # ── LATENCY CALC ──
                                                    # Only report once per agent turn
                                                    if not latency_tracker.get("latency_measured") and latency_tracker["last_user_speech_time"]:
                                                        lat = int((time.perf_counter() - latency_tracker["last_user_speech_time"]) * 1000)
                                                        if lat > 0:
                                                            logger.info(f"⏱ Turn Latency: {lat}ms")
                                                            if call_log: call_log.add_latency(lat)
                                                        latency_tracker["latency_measured"] = True
                                                    
                                                    pcm_8k, state_g2t = audioop.ratecv(part.inline_data.data, 2, 1, 24000, 8000, state_g2t)
                                                    mulaw = audioop.lin2ulaw(pcm_8k, 2)
                                                    outbound_buffer.extend(mulaw)
                                                    
                                                    # Send in chunks of 320 bytes (40ms) to ensure perfect 160-byte alignment and lower network overhead
                                                    while len(outbound_buffer) >= 320:
                                                        chunk_to_send = outbound_buffer[:320]
                                                        del outbound_buffer[:320]
                                                        payload = base64.b64encode(chunk_to_send).decode("utf-8")
                                                        if stream_sid:
                                                            await websocket.send_text(json.dumps({
                                                                "event": "media",
                                                                "streamSid": stream_sid,
                                                                "media": {"payload": payload}
                                                            }))
                                                    latency_tracker["last_agent_audio_time"] = time.perf_counter()

                                        # Handle turn complete: flush outbound buffer and trigger any transfers
                                        if sc.turn_complete:
                                            if outbound_buffer:
                                                remainder = len(outbound_buffer) % 160
                                                if remainder > 0:
                                                    padding_needed = 160 - remainder
                                                    outbound_buffer.extend(b"\xff" * padding_needed)
                                                
                                                payload = base64.b64encode(outbound_buffer).decode("utf-8")
                                                if stream_sid:
                                                    await websocket.send_text(json.dumps({
                                                        "event": "media",
                                                        "streamSid": stream_sid,
                                                        "media": {"payload": payload}
                                                    }))
                                                outbound_buffer.clear()

                                            if transfer_pending:
                                                target = transfer_pending["target"]
                                                reason = transfer_pending["reason"]
                                                logger.info(f"🔄 Model turn complete. Executing transfer for call {call_sid} to {target}...")

                                                # Wait for audio to drain
                                                await asyncio.sleep(2.5)

                                                # Log success to .NET database
                                                try:
                                                    await tool_executor.log_call_transfer(
                                                        call_sid=call_sid,
                                                        caller_phone=caller_phone or "Unknown",
                                                        reason=reason,
                                                        status="completed"
                                                    )
                                                except Exception as err:
                                                    logger.error(f"Failed to log transfer: {err}")

                                                if call_log:
                                                    call_log.set_outcome("escalated")

                                                # Smartflo: close WS to signal call end
                                                # The actual SIP transfer must be handled via
                                                # Smartflo's Transfer API or IVR dialplan.
                                                logger.info(f"✅ Escalation logged for call {call_sid} to {target}")
                                                await websocket.close()
                                                return
                        except asyncio.CancelledError: pass
                        except Exception as e: logger.error(f"✗ Receiver Task Error: {e}")

                    receiver_task = asyncio.create_task(receive_from_gemini())
                    state_t2g = None
                    audio_buffer = bytearray()
                    BUFFER_SIZE = 320
                    
                    # Trigger initial greeting based on call direction and system prompt rules
                    trigger_text = (
                        "[System: Citizen has connected. Start Phase 1 immediately by verifying their identity.]"
                        if call_context else
                        "[System: Citizen has connected. Greet them and ask how you can help.]"
                    )

                    await session.send_client_content(
                        turns=types.Content(
                            role="user",
                            parts=[types.Part(text=trigger_text)]
                        ),
                        turn_complete=True
                    )

                    try:
                        while True:
                            data = await websocket.receive_text()
                            packet = json.loads(data)
                            event = packet.get("event")

                            if event == "media":
                                payload_bytes = base64.b64decode(packet["media"]["payload"])
                                pcm_8k = audioop.ulaw2lin(payload_bytes, 2)

                                # Feed raw µ-law bytes to the local recorder
                                recording_manager.write_chunk(recording_session, payload_bytes)

                                rms = audioop.rms(pcm_8k, 2)
                                now = time.perf_counter()

                                if rms > SPEECH_RMS_THRESHOLD:
                                    latency_tracker["last_user_speech_time"] = now
                                    latency_tracker["latency_measured"] = False

                                # Buffer incoming audio always
                                audio_buffer.extend(pcm_8k)
                                if len(audio_buffer) >= BUFFER_SIZE:
                                    chunk = bytes(audio_buffer)
                                    audio_buffer.clear()

                                    # Echo suppression: Only filter by volume threshold when agent is actively speaking
                                    agent_speaking = (now - latency_tracker.get("last_agent_audio_time", 0)) < 0.25
                                    if not agent_speaking or rms > SPEECH_RMS_THRESHOLD:
                                        pcm_16k, state_t2g = audioop.ratecv(chunk, 2, 1, 8000, 16000, state_t2g)
                                        await session.send_realtime_input(
                                            audio=types.Blob(mime_type="audio/pcm;rate=16000", data=pcm_16k)
                                        )

                            elif event == "stop": break
                    finally:
                        receiver_task.cancel()
                    return # Finished successfully

            except Exception as e:
                logger.error(f"✗ Gemini Connection Attempt {attempt+1} failed: {e}")
                await cb_gemini.record_failure(e)
                if attempt < max_retries - 1: await asyncio.sleep(1)
                else: raise e

    except WebSocketDisconnect:
        logger.info("⚠ Twilio disconnected")
    except CircuitOpenError:
        logger.warning("⚠ Gemini connection skipped because circuit is OPEN")
    except Exception as e:
        logger.error(f"✗ Global Error: {e}")
        await cb_gemini.record_failure(e)
    finally:
        # Final cleanup and save
        outcome = "unknown"
        duration_s = 0
        try:
            duration_s = int(time.time() - call_start_time)
        except Exception:
            pass
            
        if call_log:
            outcome = call_log.outcome or "unknown"
            
        asyncio.create_task(database.db_update_call_status(
            call_sid, 
            status="completed", 
            outcome=outcome, 
            duration_s=duration_s
        ))
        
        if call_log:
            # 1. System-level checkpoint (Auto-Upsert)
            if call_sid and (last_property_no or last_owner_name):
                try:
                    await tool_executor.upsert_conversation_context(
                        call_sid=call_sid,
                        property_no=last_property_no,
                        owner_name=last_owner_name,
                        caller_phone=caller_phone,
                        last_intent=last_intent
                    )
                    logger.info(f"💾 System Checkpoint saved for {call_sid}")
                except Exception as e:
                    logger.error(f"Checkpoint failed: {e}")

            # 2. Archiving and Logging
            rec_meta = None
            if recording_session:
                try:
                    rec_meta = recording_manager.stop_and_archive(
                        recording_session, log_dir=call_log.log_dir
                    )
                except Exception as e:
                    logger.error(f"Archive failed: {e}")
            await call_log.save(rec_meta=rec_meta)
            asyncio.create_task(_post_call_alert_check())

            # Fire result webhook back to n8n for campaign calls
            ctx = campaign_store.complete(call_sid) if call_sid else None
            if ctx:
                duration_s = int(time.time() - ctx.registered_at)
                outcome, summary, payment_date = classify_outcome(
                    transcript       = call_log.transcript if call_log else [],
                    tool_calls       = call_log.tool_calls  if call_log else [],
                    explicit_outcome = call_log.outcome   if call_log else "unknown",
                )
                asyncio.create_task(
                    fire_result_webhook(ctx, outcome, duration_s, summary, payment_date)
                )

        active_websocket_connections = max(0, active_websocket_connections - 1)
        logger.info("✓ Session cleaned up | active_connections: %d", active_websocket_connections)

async def _post_call_alert_check():
    try:
        await asyncio.sleep(2)
        alerts = analytics.get_active_alerts(days=1)
        if alerts:
            await _dispatch_alerts(alerts)
    except Exception as e:
        logger.error("Post-call alert check failed: %s", e)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="localhost", port=PORT)
