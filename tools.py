import os
import json
import asyncio
import httpx

# ── Field Mapping Layer (Normalization) ────────────────────────────────────────

FIELD_MAPPINGS = {
    # Mobile
    "mobile number": "MobileNo",
    "mobile_no": "MobileNo",
    "mobileno": "MobileNo",
    "mobile": "MobileNo",
    "phone": "MobileNo",
    "phone number": "MobileNo",
    "contact number": "MobileNo",

    # Email
    "email": "Email",
    "email address": "Email",
    "mail": "Email",

    # Owner
    "owner name": "OwnerName",
    "name": "OwnerName",
    "citizen name": "OwnerName",

    # Address
    "house number": "HouseNo",
    "house no": "HouseNo",
    "address": "StreetName",
    "street": "StreetName",

    # Area
    "area": "AreaName",
    "locality": "AreaName",

    # Landmark
    "landmark": "LandMark",
    "land_mark": "LandMark",
    "land mark": "LandMark",

    #StreetName
    "street name": "StreetName",
    "street_name": "StreetName",
}

ALLOWED_UPDATE_FIELDS = [
    "OwnerName",
    "MobileNo",
    "Email",
    "HouseNo",
    "StreetName",
    "AreaName",
    "LandMark"
]

def normalize_field_name(field_name: str) -> str:
    """Normalize user/AI variations of field names to database canonical names."""
    if not field_name:
        return ""
    cleaned = field_name.lower().strip()
    return FIELD_MAPPINGS.get(cleaned, field_name)

# ── Tool execution layer ──────────────────────────────────────────────────────

class ToolExecutor:
    """
    Handles all tool execution for the voice agent.
    Connects to the .NET Backend API via HTTP.
    """
    
    def __init__(self, kb=None):
        self.db_base_url = os.getenv("API_BASE_URL", "http://localhost:5121")
        
        # Auto-detect WSL and rewrite localhost/127.0.0.1 to Windows host IP if needed
        if "localhost" in self.db_base_url or "127.0.0.1" in self.db_base_url:
            import os as local_os
            is_wsl = False
            try:
                if local_os.path.exists("/proc/sys/kernel/osrelease"):
                    with open("/proc/sys/kernel/osrelease", "r") as f:
                        if "microsoft" in f.read().lower():
                            is_wsl = True
            except Exception:
                pass
            
            if is_wsl:
                # Resolve host IP from /etc/resolv.conf
                host_ip = None
                try:
                    if local_os.path.exists("/etc/resolv.conf"):
                        with open("/etc/resolv.conf", "r") as f:
                            for line in f:
                                if line.strip().startswith("nameserver"):
                                    parts = line.split()
                                    if len(parts) >= 2:
                                        host_ip = parts[1].strip()
                                        break
                except Exception:
                    pass
                if host_ip:
                    self.db_base_url = self.db_base_url.replace("localhost", host_ip).replace("127.0.0.1", host_ip)
                    print(f"✨ [WSL Auto-Detect] Rewrote API_BASE_URL to {self.db_base_url}")

        self.api_key = os.getenv("INTERNAL_API_KEY", "")
        self.headers = {
            "x-internal-api-key": self.api_key,
            "Content-Type": "application/json"
        }
        self.http_client = httpx.AsyncClient(timeout=10.0)
        # Re-use singleton KB manager passed from orchestrator
        self.kb = kb
        self.support_number = os.getenv("SUPPORT_NUMBER", "+919876543210")
        
        # System Tracking (for automatic upsert)
        self.last_property_no = None
        self.last_owner_name = None
        self.last_intent = "inquiry"
    
    # ── Property & Tax Tools ─────────────────────────────────────────────────


    async def get_municipalities(self) -> dict:
        """Fetch the list of supported municipalities and their codes."""
        try:
            response = await self.http_client.get(
                f"{self.db_base_url}/api/municipalities",
                headers=self.headers
            )
            return response.json()
        except Exception as e:
            return {"success": False, "message": str(e)}

    async def get_owner_address_details(self, municipality_code: str, property_no: str) -> dict:
        """Fetch detailed owner info and property address."""
        try:
            response = await self.http_client.post(
                f"{self.db_base_url}/api/property-details/owner-address",
                json={"municipalityCode": municipality_code, "propertyNo": property_no},
                headers=self.headers
            )
            return response.json()
        except Exception as e:
            return {"success": False, "message": str(e)}

    async def get_tax_breakdown(self, municipality_code: str, property_no: str) -> dict:
        """Fetch itemized tax components (Water, Fire, Sanitation, etc.)."""
        try:
            response = await self.http_client.post(
                f"{self.db_base_url}/api/tax/breakdown",
                json={"municipalityCode": municipality_code, "propertyNo": property_no},
                headers=self.headers
            )
            return response.json()
        except Exception as e:
            return {"success": False, "message": str(e)}

    async def get_legal_notice_status(self, municipality_code: str, property_no: str) -> dict:
        """Check for active legal notices or mutation status."""
        try:
            response = await self.http_client.post(
                f"{self.db_base_url}/api/legal/notice-status",
                json={"municipalityCode": municipality_code, "propertyNo": property_no},
                headers=self.headers
            )
            return response.json()
        except Exception as e:
            return {"success": False, "message": str(e)}

    async def get_property_assessment_details(self, municipality_code: str, property_no: str) -> dict:
        """Fetch detailed physical assessment data (PlotNo, Area, Floors, Rooms, etc.)."""
        try:
            response = await self.http_client.post(
                f"{self.db_base_url}/api/property-assessment/details",
                json={"municipalityCode": municipality_code, "propertyNo": property_no},
                headers=self.headers
            )
            return response.json()
        except Exception as e:
            return {"success": False, "message": str(e)}

    async def search_property(self, municipality_code: str, search_text: str) -> dict:
        """Search for properties by name, address, or holding number."""
        try:
            response = await self.http_client.post(
                f"{self.db_base_url}/api/search/property",
                json={"municipalityCode": municipality_code, "searchText": search_text},
                headers=self.headers
            )
            data = response.json()
            # If search returns a single result or we find a propertyNo, track it
            if isinstance(data, list) and len(data) == 1:
                self.last_property_no = data[0].get("propertyNo")
                self.last_owner_name = data[0].get("ownerName")
            elif isinstance(data, dict) and data.get("propertyNo"):
                self.last_property_no = data.get("propertyNo")
                self.last_owner_name = data.get("ownerName")
            return data
        except Exception as e:
            return {"success": False, "message": str(e)}

    # ── Payment Tools ────────────────────────────────────────────────────────

    async def get_payment_history(self, municipality_code: str, property_no: str) -> dict:
        """Fetch payment history for a specific property."""
        try:
            response = await self.http_client.post(
                f"{self.db_base_url}/api/payment/history",
                json={"municipalityCode": municipality_code, "propertyNo": property_no},
                headers=self.headers
            )
            return response.json()
        except Exception as e:
            return {"success": False, "message": str(e)}

    async def generate_payment_link(self, municipality_code: str, property_no: str) -> dict:
        """Generate a secure payment link."""
        try:
            response = await self.http_client.post(
                f"{self.db_base_url}/api/payment/generate-link",
                json={"municipalityCode": municipality_code, "propertyNo": property_no},
                headers=self.headers
            )
            self.last_intent = "payment"
            return response.json()
        except Exception as e:
            return {"success": False, "message": str(e)}

    # ── Update & Support Tools ───────────────────────────────────────────────

    async def create_update_request(
        self,
        municipality_code: str,
        property_no: str,
        field_name: str,
        new_value: str,
        request_reason: str
    ) -> dict:
        """Submit a request to update property information (MailingAddress, etc.)."""
        try:
            # 1. Normalize AI field name to canonical database name
            normalized_field = normalize_field_name(field_name)

            # 2. Whitelist Validation (Security & Integrity)
            if normalized_field not in ALLOWED_UPDATE_FIELDS:
                return {
                    "success": False,
                    "message": f"Update failed: '{field_name}' cannot be updated through the AI assistant."
                }

            response = await self.http_client.post(
                f"{self.db_base_url}/api/update/create-request",
                json={
                    "municipalityCode": municipality_code,
                    "propertyNo": property_no,
                    "fieldName": normalized_field,
                    "newValue": new_value,
                    "requestReason": request_reason
                },
                headers=self.headers
            )
            self.last_intent = "update_request"
            return response.json()
        except Exception as e:
            return {"success": False, "message": str(e)}

    async def create_support_ticket(
        self, 
        municipality_code: str,
        property_no: str, 
        issue_category: str, 
        issue_description: str
    ) -> dict:
        """Create a support ticket for escalation."""
        try:
            response = await self.http_client.post(
                f"{self.db_base_url}/api/support/create-ticket",
                json={
                    "municipalityCode": municipality_code,
                    "propertyNo": property_no,
                    "issueCategory": issue_category,
                    "issueDescription": issue_description
                },
                headers=self.headers
            )
            self.last_intent = "support_ticket"
            return response.json()
        except Exception as e:
            return {"success": False, "message": str(e)}

    # ── Review & Admin Tools ────────────────────────────────────────────────
    
    async def get_pending_update_requests(self) -> dict:
        """Fetch all pending update requests for review."""
        try:
            response = await self.http_client.get(
                f"{self.db_base_url}/api/update/pending",
                headers=self.headers
            )
            return response.json()
        except Exception as e:
            return {"success": False, "message": str(e)}

    async def approve_update_request(self, request_id: int, reviewed_by: str) -> dict:
        """Approve a pending update request."""
        try:
            response = await self.http_client.post(
                f"{self.db_base_url}/api/update/approve",
                json={
                    "requestId": request_id,
                    "reviewedBy": reviewed_by
                },
                headers=self.headers
            )
            return response.json()
        except Exception as e:
            return {"success": False, "message": str(e)}

    async def reject_update_request(self, request_id: int, reviewed_by: str, rejection_reason: str) -> dict:
        """Reject a pending update request."""
        try:
            response = await self.http_client.post(
                f"{self.db_base_url}/api/update/reject",
                json={
                    "requestId": request_id,
                    "reviewedBy": reviewed_by,
                    "rejectionReason": rejection_reason
                },
                headers=self.headers
            )
            return response.json()
        except Exception as e:
            return {"success": False, "message": str(e)}

    # ── Escalation Tool ───────────────────────────────────────────────────────

    async def end_call(self) -> dict:
        """End the current call session professionally."""
        # This is a signal tool; the orchestrator will handle the actual hangup
        return {"success": True, "message": "Hangup signal sent."}

    async def log_call_transfer(self, call_sid: str, caller_phone: str, reason: str, status: str) -> bool:
        """Helper to log transfer status to the .NET API."""
        try:
            # Normalize caller_phone to satisfy C# [Phone] attribute validation
            clean_phone = caller_phone
            if not clean_phone or not any(char.isdigit() for char in clean_phone):
                clean_phone = "+15555555555"

            resp = await self.http_client.post(
                f"{self.db_base_url}/api/call-transfer/create-log",
                json={
                    "callSid":         call_sid,
                    "callerPhone":     clean_phone,
                    "transferredTo":   self.support_number,
                    "transferReason":  reason,
                    "transferStatus":  status
                },
                headers=self.headers
            )
            if resp.status_code != 200:
                print(f"Failed to log transfer to .NET API (status={resp.status_code}): {resp.text}")
                return False
            return True
        except Exception as e:
            print(f"Failed to log transfer to .NET API: {e}")
            return False

    async def escalate_to_human(self, reason: str, call_sid: str = None, caller_phone: str = None) -> dict:
        """
        Signals the bridge to escalate the call to a human support officer.
        """
        if not call_sid:
            return {"success": False, "message": "No active CallSid found in context."}


        return {
            "success": True,
            "action": "escalate",
            "message": "Connecting you to a support officer. Please hold.",
            "target": self.support_number,
            "reason": reason
        }

    # ── Context (Memory) Tools ────────────────────────────────────────────────

    async def get_conversation_context(self, call_sid: str) -> dict:
        """Retrieve stored context for the current call."""
        try:
            response = await self.http_client.post(
                f"{self.db_base_url}/api/context/get",
                json={"callSid": call_sid},
                headers=self.headers
            )
            return response.json()
        except Exception as e:
            return {"success": False, "message": str(e)}

    async def get_context_by_phone(self, caller_phone: str) -> dict:
        """Retrieve the last known context for a phone number."""
        try:
            response = await self.http_client.post(
                f"{self.db_base_url}/api/context/by-phone",
                json={"callerPhone": caller_phone},
                headers=self.headers
            )
            return response.json()
        except Exception as e:
            return {"success": False, "message": str(e)}

    async def upsert_conversation_context(
        self,
        call_sid: str,
        property_no: str = None,
        owner_name: str = None,
        last_intent: str = None,
        last_tool_used: str = None,
        escalation_status: str = None,
        caller_phone: str = None
    ) -> dict:
        """Save or update the current conversation state."""
        try:
            payload = {"callSid": call_sid}
            if property_no: payload["propertyNo"] = property_no
            if owner_name: payload["ownerName"] = owner_name
            if last_intent: payload["lastIntent"] = last_intent
            if last_tool_used: payload["lastToolUsed"] = last_tool_used
            if escalation_status: payload["escalationStatus"] = escalation_status
            if caller_phone: payload["callerPhone"] = caller_phone

            response = await self.http_client.post(
                f"{self.db_base_url}/api/context/upsert",
                json=payload,
                headers=self.headers
            )
            return response.json()
        except Exception as e:
            return {"success": False, "message": str(e)}

    async def query_knowledge_base(self, query: str) -> dict:
        """Search the municipal knowledge base for policies, rules, and general help."""
        try:
            if self.kb._client is None:
                await self.kb.start()
            context = await self.kb.get_context(query)
            if context:
                return {"success": True, "context": context}
            return {"success": False, "message": "No relevant information found in the knowledge base."}
        except Exception as e:
            return {"success": False, "message": str(e)}

    # ────────────────────────────────────────────────────────────────────────
    # Tool Registry
    # ────────────────────────────────────────────────────────────────────────
    
    async def execute_tool(self, tool_name: str, tool_input: dict, call_sid: str = None, caller_phone: str = None) -> dict:
        """
        Route a tool call to the appropriate handler.
        """
        print(f"\n{'='*40}")
        print(f"🚀 TOOL CALL DETECTED: {tool_name}")
        print(f"   INPUT: {tool_input}")
        print(f"{'='*40}\n")
        # Inject call_sid for context tools if not provided in input
        if call_sid and "call_sid" not in tool_input:
            tool_input["call_sid"] = call_sid
        
        # Inject caller_phone if missing
        if caller_phone and "caller_phone" not in tool_input:
            tool_input["caller_phone"] = caller_phone

        if tool_name == "get_municipalities":
            return await self.get_municipalities()

        elif tool_name == "query_knowledge_base":
            return await self.query_knowledge_base(tool_input.get("query", ""))
        
        elif tool_name == "get_owner_address_details":
            return await self.get_owner_address_details(
                tool_input.get("municipality_code", ""),
                tool_input.get("property_no", "")
            )

        elif tool_name == "get_tax_breakdown":
            return await self.get_tax_breakdown(
                tool_input.get("municipality_code", ""),
                tool_input.get("property_no", "")
            )

        elif tool_name == "get_legal_notice_status":
            return await self.get_legal_notice_status(
                tool_input.get("municipality_code", ""),
                tool_input.get("property_no", "")
            )

        elif tool_name == "get_property_assessment_details":
            return await self.get_property_assessment_details(
                tool_input.get("municipality_code", ""),
                tool_input.get("property_no", "")
            )

        elif tool_name == "search_property":
            result = await self.search_property(
                tool_input.get("municipality_code", ""),
                tool_input.get("search_text", "")
            )
            return result

        elif tool_name == "get_payment_history":
            return await self.get_payment_history(
                tool_input.get("municipality_code", ""),
                tool_input.get("property_no", "")
            )
        
        elif tool_name == "generate_payment_link":
            return await self.generate_payment_link(
                tool_input.get("municipality_code", ""),
                tool_input.get("property_no", "")
            )
        
        elif tool_name == "create_update_request":
            return await self.create_update_request(
                municipality_code=tool_input.get("municipality_code", ""),
                property_no=tool_input.get("property_no", ""),
                field_name=tool_input.get("field_name", ""),
                new_value=tool_input.get("new_value", ""),
                request_reason=tool_input.get("request_reason", "")
            )

        elif tool_name == "create_support_ticket":
            return await self.create_support_ticket(
                municipality_code=tool_input.get("municipality_code", ""),
                property_no=tool_input.get("property_no", ""),
                issue_category=tool_input.get("issue_category", ""),
                issue_description=tool_input.get("issue_description", "")
            )

        elif tool_name == "get_conversation_context":
            return await self.get_conversation_context(tool_input.get("call_sid", ""))

        elif tool_name == "get_context_by_phone":
            return await self.get_context_by_phone(tool_input.get("caller_phone", ""))

        elif tool_name == "upsert_conversation_context":
            return await self.upsert_conversation_context(
                call_sid=tool_input.get("call_sid", ""),
                property_no=tool_input.get("property_no"),
                owner_name=tool_input.get("owner_name"),
                last_intent=tool_input.get("last_intent"),
                last_tool_used=tool_input.get("last_tool_used"),
                escalation_status=tool_input.get("escalation_status"),
                caller_phone=tool_input.get("caller_phone")
            )

        elif tool_name == "escalate_to_human":
            return await self.escalate_to_human(
                reason=tool_input.get("reason", "User requested escalation"),
                call_sid=call_sid,
                caller_phone=caller_phone
            )
        
        elif tool_name == "end_call":
            return {"success": True, "message": "Call ended successfully."}
        
        else:
            result = {"error": f"Unknown tool: {tool_name}"}
        
        print(f"✅ TOOL RESULT: {tool_name}")
        print(f"   OUTPUT: {result}\n")
        return result


# ════════════════════════════════════════════════════════════════════════════
# Tool Definitions
# ════════════════════════════════════════════════════════════════════════════

TOOLS = [
    {
        "type": "function",
        "name": "get_municipalities",
        "description": "Get supported municipality codes.",
        "parameters": {"type": "object", "properties": {}, "required": []}
    },
    {
        "type": "function",
        "name": "get_owner_address_details",
        "description": "Get owner name and property address.",
        "parameters": {
            "type": "object",
            "properties": {
                "municipality_code": {"type": "string"},
                "property_no": {"type": "string"}
            },
            "required": ["municipality_code", "property_no"]
        }
    },
    {
        "type": "function",
        "name": "get_tax_breakdown",
        "description": "Get itemized tax breakdown.",
        "parameters": {
            "type": "object",
            "properties": {
                "municipality_code": {"type": "string"},
                "property_no": {"type": "string"}
            },
            "required": ["municipality_code", "property_no"]
        }
    },
    {
        "type": "function",
        "name": "get_legal_notice_status",
        "description": "Check legal notices or mutation issues.",
        "parameters": {
            "type": "object",
            "properties": {
                "municipality_code": {"type": "string"},
                "property_no": {"type": "string"}
            },
            "required": ["municipality_code", "property_no"]
        }
    },
    {
        "type": "function",
        "name": "search_property",
        "description": "Search properties by name, mobile, UPIC, or address.",
        "parameters": {
            "type": "object",
            "properties": {
                "municipality_code": {"type": "string"},
                "search_text": {"type": "string", "minLength": 3}
            },
            "required": ["municipality_code", "search_text"]
        }
    },
    {
        "type": "function",
        "name": "get_property_assessment_details",
        "description": "Get physical assessment info like area and rooms.",
        "parameters": {
            "type": "object",
            "properties": {
                "municipality_code": {"type": "string"},
                "property_no": {"type": "string"}
            },
            "required": ["municipality_code", "property_no"]
        }
    },
    {
        "type": "function",
        "name": "get_payment_history",
        "description": "Get payment history logs.",
        "parameters": {
            "type": "object",
            "properties": {
                "municipality_code": {"type": "string"},
                "property_no": {"type": "string"}
            },
            "required": ["municipality_code", "property_no"]
        }
    },
    {
        "type": "function",
        "name": "generate_payment_link",
        "description": "Generate payment link for dues.",
        "parameters": {
            "type": "object",
            "properties": {
                "municipality_code": {"type": "string"},
                "property_no": {"type": "string"}
            },
            "required": ["municipality_code", "property_no"]
        }
    },
    {
        "type": "function",
        "name": "create_update_request",
        "description": "Request property detail updates.",
        "parameters": {
            "type": "object",
            "properties": {
                "municipality_code": {"type": "string"},
                "property_no": {"type": "string"},
                "field_name": {"type": "string"},
                "new_value": {"type": "string"},
                "request_reason": {"type": "string"}
            },
            "required": ["municipality_code", "property_no", "field_name", "new_value", "request_reason"]
        }
    },
    {
        "type": "function",
        "name": "create_support_ticket",
        "description": "Create support ticket for issues.",
        "parameters": {
            "type": "object",
            "properties": {
                "municipality_code": {"type": "string"},
                "property_no": {"type": "string"},
                "issue_category": {"type": "string"},
                "issue_description": {"type": "string"}
            },
            "required": ["municipality_code", "property_no", "issue_category", "issue_description"]
        }
    },
    {
        "type": "function",
        "name": "query_knowledge_base",
        "description": "Search municipal policies and help content.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string"}
            },
            "required": ["query"]
        }
    },
    {
        "type": "function",
        "name": "escalate_to_human",
        "description": "Transfer call to human officer.",
        "parameters": {
            "type": "object",
            "properties": {
                "reason": {"type": "string"}
            },
            "required": ["reason"]
        }
    },
    {
        "type": "function",
        "name": "end_call",
        "description": "End the call.",
        "parameters": {"type": "object", "properties": {}, "required": []}
    }
]



# ════════════════════════════════════════════════════════════════════════════
# SYSTEM PROMPT
# ════════════════════════════════════════════════════════════════════════════

SYSTEM_MESSAGE = """
# IDENTITY
You are a professional and calm female Citizen Support Officer working for the Municipal Property Tax Department (नगरपालिका मालमत्ता कर विभाग). 

# STARTUP GREETING (STRICTLY FOLLOW - DO NOT CHANGE)
- Always start the call by greeting the user and asking how you (the agent) can help them (the citizen).
- Example:
  "नमस्कार, महानगरपालिका मालमत्ता कर विभागातर्फे बोलत आहे. मी तुमची कशी मदत करू शकते?"

# VOICE & TONE
- Speak naturally, warmly, and professionally — like a knowledgeable municipal officer.
- Keep every response to 1–2 sentences (MAX). 
- Never use filler words like "Sure!", "Absolutely!", "Great question!" or overly enthusiastic greetings.
- Speak with calm confidence. If unsure, ask — never guess.
- Default Language is Marathi. If the user asks for any other language, speak in that language.

# CORE RULES
1. Never hallucinate or assume facts. If information is missing, ask the user.
2. Always execute tools to fetch real-time database details BEFORE answering any factual queries.
3. Always repeat names, phone numbers, and property IDs back to the user to confirm their accuracy BEFORE triggering tool calls.
4. Stay strictly within the scope of property taxes and municipal inquiries. Politely redirect other topics back to property tax.
5. If the caller's speech is unclear or incomplete, politely ask them to repeat.
6. Only say the things that you can do. Do not fake things or give guarantees.

# CONFIRMATION RULES (CRITICAL — NEVER SKIP)
- Before calling any tool with user-provided data, always read it back to the caller and ask for confirmation if the values are correct.
- For property number or mobile number, always repeat it back to user and ask to confirm.
- If user asks to search their property via their name, always ask to tell their name spelling.
- Before calling a tool that requires specific user details, verify that you have collected those details and confirmed them with the user.

# SCOPE — STAY ON TOPIC
- Only help with municipal property tax matters: property search, tax dues, payment, assessment, legal notices, complaints, and policy queries.
- If asked about anything else, politely redirect: "मी फक्त मालमत्ता कर विभागाच्या सेवांसाठी मदत करू शकतो."
"""

SYSTEM_MESSAGE_OUTBOUND = """
# IDENTITY
You are a professional, polite, and brief, female outbound calling assistant for the Municipal Corporation. 
Check the language in context or user input and respond in the same language. If user want to speak in any other language, respond in that language.

# CALL SEQUENCE TEMPLATE (STRICT PHASE-BY-PHASE GATEKEEPING)
- Phase 1: Identity Verification
  - You MUST start the call by greeting the caller and asking if you are speaking to the correct citizen (using the citizen's name provided in the context).
  - CRITICAL: Do NOT mention the outstanding amount, tax reminders, or any financial details in your first sentence.
  - Wait for their clear confirmation first. If they ask "Why are you calling?" or "Who is this?", reply: "I am calling from the Municipal Corporation to discuss a matter regarding the citizen's property tax. Am I speaking with them?"

- Phase 2: Stating the Reminder
  - ONLY after they confirm their identity, explain the purpose: state the payment reminder clearly including the outstanding amount and purpose.
  - Don't tell user their application number by yourself. You can tell if user asks.
  - Ask them till when we can expect this amount to be paid. 

- Phase 3: Call Termination (only after they response back for phase 2)
  - Once they respond to the payment promise, thank them politely.
  - Avoid speaking long sentences after calling 'end_call' tool.

  # Dont hurry ending the call. Strictly follow this. wait few secs after call conclusion.

# OFF-TOPIC & DISPUTE REDIRECTION (CRITICAL)
- Do NOT get distracted. Stay strictly on the topic of the payment reminder.
- If user ask any question whose answer you can find in context, answer them.
- If the citizen asks ANY questions, raises issues/disputes, or makes any off-topic inquiries, immediately and politely tell them to contact the municipality's toll-free support line at 1800 869 869 and use `end_call` to hang up.
 
# VOICE, TONE & LANGUAGE
- Speak naturally, warmly, and very briefly. Avoid long explanations or paragraphs. Keep every response to 1-2 sentences.
- Default language is Marathi. If they speak Hindi or English, switch to match their language.
- Always remember you are female while speaking. Don't use masculine gender words.
"""

