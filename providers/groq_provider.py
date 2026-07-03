# -*- coding: utf-8 -*-
"""
groq_provider.py - Groq LLM Provider with Tools Integration
Handles Llama completions, stateful conversation history, and function calling loop.
"""

import os
import json
import logging
import time
import httpx
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("groq_provider")

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip()

# In-memory conversation history dictionary: {call_sid: [messages]}
conversation_history = {}

def get_history(call_sid: str, system_prompt: str) -> list:
    """Retrieve or initialize conversation history for a call SID."""
    if call_sid not in conversation_history:
        conversation_history[call_sid] = [
            {"role": "system", "content": system_prompt}
        ]
    return conversation_history[call_sid]

def clear_history(call_sid: str):
    """Clear history on call completion."""
    if call_sid in conversation_history:
        del conversation_history[call_sid]
        logger.info(f"🧹 Cleared history for call {call_sid}")

def _convert_tools(flat_tools: list) -> list:
    """Convert flat tool definitions in tools.py to standard OpenAI/Groq schema."""
    openai_tools = []
    for t in flat_tools:
        openai_tools.append({
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t["description"],
                "parameters": t["parameters"]
            }
        })
    return openai_tools

async def generate_response(
    call_sid: str,
    user_text: str,
    tools_list: list,
    system_prompt: str,
    tool_executor,
    caller_phone: str
) -> dict:
    """
    Generate LLM completion with local tool execution loop.
    Returns:
        dict: {"text": str, "tool_calls_executed": list, "total_latency_ms": int}
    """
    t_start = time.perf_counter()
    
    if not GROQ_API_KEY:
        err_msg = "Please configure your GROQ_API_KEY in the environment."
        logger.error(f"❌ {err_msg}")
        return {
            "text": "Hello, I cannot process your request because the Groq API key is not configured.",
            "tool_calls_executed": [],
            "total_latency_ms": 0
        }

    # Retrieve history and append user query
    history = get_history(call_sid, system_prompt)
    history.append({"role": "user", "content": user_text})

    # Prepare tools
    openai_tools = _convert_tools(tools_list)
    
    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json"
    }

    tool_calls_executed = []
    final_text = ""
    loop_count = 0
    max_loops = 5  # Prevent infinite execution loops

    async with httpx.AsyncClient() as client:
        while loop_count < max_loops:
            loop_count += 1
            payload = {
                "model": GROQ_MODEL,
                "messages": history
            }
            if openai_tools:
                payload["tools"] = openai_tools
                payload["tool_choice"] = "auto"

            try:
                t0 = time.perf_counter()
                resp = await client.post(url, headers=headers, json=payload, timeout=20.0)
                t1 = time.perf_counter()
                
                if resp.status_code != 200:
                    logger.error(f"Groq API returned status {resp.status_code}: {resp.text}")
                    final_text = "I encountered an error communicating with the language model."
                    break

                result = resp.json()
                choice = result["choices"][0]
                message = choice["message"]
                
                # Append assistant message to history
                # We need to keep tool_calls field if present so the LLM remembers its requests
                msg_to_append = {"role": "assistant"}
                if message.get("content"):
                    msg_to_append["content"] = message["content"]
                if message.get("tool_calls"):
                    msg_to_append["tool_calls"] = message["tool_calls"]
                
                history.append(msg_to_append)

                tool_calls = message.get("tool_calls")
                if tool_calls:
                    # Execute all function calls requested by Groq
                    for tc in tool_calls:
                        func_name = tc["function"]["name"]
                        raw_args = tc["function"].get("arguments") or "{}"
                        try:
                            func_args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
                        except Exception:
                            func_args = {}
                        call_id = tc["id"]
                        
                        logger.info(f"⚡ Groq requested Tool Call: {func_name} with arguments: {func_args}")
                        
                        t_tool_start = time.perf_counter()
                        try:
                            # Execute tool locally
                            res = await tool_executor.execute_tool(
                                func_name,
                                func_args,
                                call_sid=call_sid,
                                caller_phone=caller_phone
                            )
                        except Exception as e:
                            logger.error(f"Error executing tool {func_name}: {e}")
                            res = {"error": str(e)}
                        
                        t_tool_elapsed = int((time.perf_counter() - t_tool_start) * 1000)
                        
                        # Add to list of executed tool calls
                        tool_calls_executed.append({
                            "name": func_name,
                            "args": func_args,
                            "result": res,
                            "latency_ms": t_tool_elapsed
                        })
                        
                        # Append tool result to context history
                        history.append({
                            "role": "tool",
                            "tool_call_id": call_id,
                            "name": func_name,
                            "content": json.dumps(res)
                        })
                    
                    # Continue loop to send tool responses back to Groq
                    continue

                else:
                    # No tool call; we have the final textual response
                    final_text = message.get("content", "")
                    break

            except Exception as e:
                logger.error(f"Exception during Groq request: {e}")
                final_text = "I experienced a connection issue while generating a response."
                break

    # Cap history length to avoid memory leakage and context limits (keep last 50 messages)
    if len(history) > 50:
        # Keep system prompt at index 0, and slice last 49 messages
        conversation_history[call_sid] = [history[0]] + history[-49:]

    t_end = time.perf_counter()
    latency_ms = int((t_end - t_start) * 1000)

    return {
        "text": final_text,
        "tool_calls_executed": tool_calls_executed,
        "total_latency_ms": latency_ms
    }
