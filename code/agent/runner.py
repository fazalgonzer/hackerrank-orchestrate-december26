"""Run one evidence-grounded ReAct plan through the local campaign MCP server."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from langchain.agents import create_agent
from langchain.agents.structured_output import ToolStrategy
from langchain.mcp import MCPAdapter

from models import CampaignPlan


HERE = Path(__file__).resolve().parent
PROMPT_PATH = HERE / "prompts" / "planner.md"
DEFAULT_MCP_URL = "http://host.docker.internal:8080/mcp"


def build_model():
    provider = os.environ.get("MODEL_PROVIDER", "google").strip().lower()
    if provider == "groq":
        from langchain_groq import ChatGroq

        model_name = os.environ.get("GROQ_MODEL")
        if not os.environ.get("GROQ_API_KEY") or not model_name:
            raise RuntimeError("Set GROQ_API_KEY and GROQ_MODEL to use the Groq provider.")
        return ChatGroq(model=model_name, temperature=0), provider, model_name
    if provider in {"google", "gemini", "google_genai"}:
        from langchain_google_genai import ChatGoogleGenerativeAI

        model_name = os.environ.get("GOOGLE_MODEL")
        if not os.environ.get("GOOGLE_API_KEY") or not model_name:
            raise RuntimeError("Set GOOGLE_API_KEY and GOOGLE_MODEL to use Google GenAI.")
        return ChatGoogleGenerativeAI(model=model_name, temperature=0), "google_genai", model_name
    raise RuntimeError("MODEL_PROVIDER must be 'groq' or 'google'.")


def _safe_content(content: Any) -> Any:
    """Keep tool evidence in the trace while excluding bulky inline image payloads."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        cleaned = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "image":
                cleaned.append({
                    "type": "image",
                    "mime_type": block.get("mime_type") or block.get("mimeType"),
                    "payload_omitted": True,
                })
            else:
                cleaned.append(block)
        return cleaned
    return str(content)


def _message_trace(message: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "message_type": getattr(message, "type", message.__class__.__name__),
        "content": _safe_content(getattr(message, "content", "")),
    }
    name = getattr(message, "name", None)
    if name:
        record["tool_name"] = name
    tool_call_id = getattr(message, "tool_call_id", None)
    if tool_call_id:
        record["tool_call_id"] = tool_call_id
    tool_calls = getattr(message, "tool_calls", None)
    if tool_calls:
        record["tool_calls"] = tool_calls
    usage = getattr(message, "usage_metadata", None)
    if usage:
        record["usage_metadata"] = usage
    return record


def _trace_usage(messages: list[Any]) -> dict[str, int]:
    usage = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
    for message in messages:
        metadata = getattr(message, "usage_metadata", None) or {}
        usage["input_tokens"] += int(metadata.get("input_tokens", 0))
        usage["output_tokens"] += int(metadata.get("output_tokens", 0))
        usage["total_tokens"] += int(metadata.get("total_tokens", 0))
    return usage


async def plan_case(case_id: str, trace_dir: Path) -> CampaignPlan:
    system_prompt = PROMPT_PATH.read_text(encoding="utf-8")
    model, provider, model_name = build_model()
    mcp_url = os.environ.get("MCP_URL", DEFAULT_MCP_URL)
    async with MCPAdapter(mcp_url) as adapter:
        tools = await adapter.list_tools()
        if not tools:
            raise RuntimeError(f"No MCP tools were discovered at {mcp_url}")

        agent = create_agent(
            model=model,
            tools=tools,
            system_prompt=system_prompt,
            response_format=ToolStrategy(CampaignPlan),
        )
        result = await agent.ainvoke({
            "messages": [{
                "role": "user",
                "content": f"Prepare a campaign plan for case_id={case_id}. Retrieve the case data from the connected MCP tools.",
            }]
        })
    plan_value = result.get("structured_response")
    if plan_value is None:
        raise RuntimeError("The agent completed without a structured CampaignPlan response.")
    plan = plan_value if isinstance(plan_value, CampaignPlan) else CampaignPlan.model_validate(plan_value)
    if plan.case_id != case_id:
        raise RuntimeError(f"Agent returned case_id={plan.case_id}; expected {case_id}.")

    messages = result.get("messages", [])
    trace = {
        "case_id": case_id,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "provider": provider,
        "model": model_name,
        "mcp_url": mcp_url,
        "system_prompt": system_prompt,
        "events": [_message_trace(message) for message in messages],
        "usage": _trace_usage(messages),
        "plan": plan.model_dump(mode="json"),
    }
    trace_dir.mkdir(parents=True, exist_ok=True)
    safe_case_id = re.sub(r"[^A-Za-z0-9_.-]", "_", case_id)
    with (trace_dir / f"{safe_case_id}.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(trace, ensure_ascii=False, separators=(",", ":")) + "\n")
    return plan


async def main() -> None:
    parser = argparse.ArgumentParser(description="Run one ReAct campaign planner case.")
    parser.add_argument("--case-id", required=True)
    parser.add_argument("--trace-dir", default=os.environ.get("AGENT_TRACE_DIR", "/app/traces"))
    args = parser.parse_args()
    plan = await plan_case(args.case_id, Path(args.trace_dir))
    print(json.dumps(plan.model_dump(mode="json"), ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    asyncio.run(main())
