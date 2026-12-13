# Marketing evidence MCP server

This is a local, read-only FastMCP server over the challenge inputs. It returns request-scoped evidence; it does not choose ads, allocate budget, or write `output.csv`.

## Docker

Build from the repository root. The image includes the challenge data under `/app/dataset`, including the CSV files, briefs, SQLite databases, and media.

```bash
docker build -f code/mcp/Dockerfile -t marketing-evidence-mcp .
docker run --rm -p 8080:8080 marketing-evidence-mcp
```

The server listens on `0.0.0.0:8080` inside the container and serves MCP at `http://localhost:8080/mcp` on the host. To inspect it with the MCP Inspector, run this in another terminal:

```bash
npx -y @modelcontextprotocol/inspector --transport http --server-url http://localhost:8080/mcp
```

For local Python execution instead of Docker, install `code/mcp/requirements.txt` and run `python3 code/mcp/mcp_server.py` from the repository root. It uses the same HTTP host and port defaults. Set `MCP_HOST`, `MCP_PORT`, or `MARKETING_DATASET_DIR` to override them.

## Tools

- `get_request`, `get_campaign_brief`
- `list_case_scopes`, `list_campaign_ads`
- `query_performance`, `get_ad_limits`
- `get_completed_comparisons`, `get_video_segments`
- `get_delivery_reference`
- `inspect_creative`, `open_creative_image`, `inspect_video_frame`

The `marketing://agent-guide` resource provides stable guidance. Query tools preserve report IDs and dates, enforce the supplied `as_of` cutoff, and distinguish campaign data from peer references. Image and video tools read the actual local creative files. Video frame extraction uses the bundled `imageio-ffmpeg` dependency.

## Data boundaries

SQLite connections are read-only and short-lived. SQL values are parameterized. Case-scoped tools cannot silently cross into another case's scopes. `get_delivery_reference` is the explicit path for a question that names a delivery; it marks that evidence `reference_only` and does not make it an eligible placement. Media paths are resolved beneath `dataset/media/` before opening.

The planner and independent validator belong in later phases. They should consume these tool results rather than duplicating file access or embedding case-specific answers. The Docker image is built from the supplied top-level `dataset/`; the repository dataset stays in place, and the `code.zip` submission can continue excluding it.
