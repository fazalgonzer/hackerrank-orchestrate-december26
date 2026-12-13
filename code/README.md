# Campaign solution code

The read-only FastMCP evidence server is in [`mcp/`](mcp/README.md). The Phase 2 ReAct planner is in [`agent/`](agent/README.md). Build both images from the repository root:

```bash
docker build -f code/mcp/Dockerfile -t marketing-evidence-mcp .
docker build -f code/agent/Dockerfile -t marketing-campaign-agent .
```

Start the MCP server with `docker run --rm -p 8080:8080 marketing-evidence-mcp`. The agent connects to `http://host.docker.internal:8080/mcp`. The MCP image includes the dataset at `/app/dataset`; keep the original dataset at the repository root because submission packaging excludes it from `code.zip`.
