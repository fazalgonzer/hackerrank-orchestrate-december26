"""Read-only FastMCP tools for the campaign evidence dataset.

Run from the repository root with: python3 code/mcp_server.py
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.utilities.types import Image

try:  # Supports both direct execution and package imports.
    from .data_layer import MarketingData
except ImportError:
    from data_layer import MarketingData


REPO_ROOT = Path(__file__).resolve().parents[2]
DATASET_DIR = Path(os.environ.get("MARKETING_DATASET_DIR", REPO_ROOT / "dataset")).resolve()
data = MarketingData(DATASET_DIR)
mcp = FastMCP("Marketing Campaign Evidence")


def _call(fn: Any, *args: Any, **kwargs: Any) -> Any:
    """Turn expected data lookup errors into safe, actionable MCP errors."""
    try:
        return fn(*args, **kwargs)
    except (KeyError, ValueError, FileNotFoundError) as exc:
        raise ToolError(str(exc)) from exc


@mcp.resource("marketing://agent-guide")
def agent_guide() -> str:
    """Stable instructions for using the campaign evidence tools."""
    return """Campaign evidence guide

Use the request's as_of date for historical evidence. Query case-scoped evidence before recommending spend.
Keep campaign and peer ads distinct. Use delivery_id to associate reports with the delivery that generated them.
Treat report rows as usable only when reported_on is on or before as_of. Each report includes its status and settlement date.
An eligible scope is necessary but not sufficient: also check scope and ad limits. Use the client's primary objective and secondary metric rule.
Use completed comparison designs when relevant. Creative observations come from the ad catalog and the local media tools.
All returned source_ids identify the records supporting the tool result. These tools retrieve evidence; they do not make budget decisions.
"""


@mcp.tool
def get_request(case_id: str) -> dict[str, Any]:
    """Return the complete scored request row for a case_id."""
    return _call(data.request, case_id)


@mcp.tool
def get_campaign_brief(campaign_id: str) -> dict[str, str]:
    """Return the campaign brief text matched by its embedded campaign ID."""
    return _call(data.campaign_brief, campaign_id)


@mcp.tool
def list_case_scopes(case_id: str) -> list[dict[str, Any]]:
    """List every scope for a case, including ineligible scopes and spend caps."""
    return _call(data.scopes, case_id)


@mcp.tool
def list_campaign_ads(campaign_id: str, include_peers: bool = False) -> list[dict[str, Any]]:
    """List campaign ads; include peer ads only when explicitly useful as benchmarks."""
    return _call(data.campaign_ads, campaign_id, include_peers)


@mcp.tool
def query_performance(
    case_id: str,
    as_of: str,
    scope_id: str | None = None,
    ad_id: str | None = None,
    outcome_event: str | None = None,
    secondary_metric: str | None = None,
) -> dict[str, Any]:
    """Return case deliveries joined to their ads, scopes, and reports published by as_of.

    Report snapshots are retained with their report dates and a confirmed, pending, or unavailable status.
    Optional filters narrow the result without changing the case boundary.
    """
    return _call(data.performance, case_id, as_of, scope_id, ad_id,
                 outcome_event, secondary_metric)


@mcp.tool
def get_ad_limits(
    case_id: str,
    as_of: str,
    scope_id: str | None = None,
    ad_id: str | None = None,
) -> dict[str, Any]:
    """Return ad-specific limits effective and published on or before as_of."""
    return _call(data.ad_limits, case_id, as_of, scope_id, ad_id)


@mcp.tool
def get_completed_comparisons(case_id: str, as_of: str) -> dict[str, Any]:
    """Return comparison designs available by as_of, including every arm and delivery."""
    return _call(data.comparisons, case_id, as_of)


@mcp.tool
def get_video_segments(delivery_id: str, as_of: str) -> dict[str, Any]:
    """Return timestamped video engagement metrics reported by as_of for a delivery."""
    return _call(data.video_segments, delivery_id, as_of)


@mcp.tool
def get_delivery_reference(delivery_id: str, as_of: str) -> dict[str, Any]:
    """Retrieve a specifically referenced delivery; it is marked reference_only, not eligible by default."""
    return _call(data.delivery_reference, delivery_id, as_of)


@mcp.tool
def inspect_creative(ad_id: str) -> dict[str, Any]:
    """Return an ad's copy, CTA, media path, file type, size, and fingerprint."""
    return _call(data.creative, ad_id)


@mcp.tool
def open_creative_image(ad_id: str) -> Image:
    """Read and return the actual local image creative as MCP image content."""
    path = _call(data.media_path, ad_id)
    if path.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"}:
        raise ToolError(f"{ad_id} is not an image; use inspect_video_frame for video creatives.")
    return Image(path=path)


@mcp.tool
def inspect_video_frame(ad_id: str, at_seconds: float) -> Image:
    """Extract and return a frame from a local video creative at the requested timestamp."""
    if at_seconds < 0:
        raise ToolError("at_seconds must be zero or greater")
    path = _call(data.media_path, ad_id)
    if path.suffix.lower() not in {".mp4", ".mov", ".m4v"}:
        raise ToolError(f"{ad_id} is not a supported video creative.")
    try:
        import imageio_ffmpeg
    except ImportError as exc:
        raise ToolError("Video frame extraction needs imageio-ffmpeg; install code/requirements.txt.") from exc
    command = [
        imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-ss", str(at_seconds),
        "-i", str(path), "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "pipe:1",
    ]
    try:
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=30, check=False)
    except subprocess.TimeoutExpired as exc:
        raise ToolError("Timed out extracting the requested video frame.") from exc
    if result.returncode != 0 or not result.stdout.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ToolError(f"Could not extract a frame at {at_seconds:g}s; check the timestamp and media file.")
    return Image(data=result.stdout, format="png")


if __name__ == "__main__":
    # Listen on all container interfaces so Docker's published port can reach it.
    host = os.environ.get("MCP_HOST", "0.0.0.0")
    port = int(os.environ.get("MCP_PORT", "8080"))
    mcp.run(transport="http", host=host, port=port)
