# Phase 2: ReAct campaign planner

This image contains one LangChain ReAct planner and the Groq and Google GenAI integrations. The planner discovers tools from the FastMCP HTTP server; its investigation path can vary by case. The validator is a later phase and can be added to this same image.

## Build

From the repository root:

```bash
docker build -f code/agent/Dockerfile -t marketing-campaign-agent .
```

## Run one case

Copy the example environment file and fill in your provider key, model name, and MCP URL:

```bash
cp code/agent/.env.example code/agent/.env
```

Edit `code/agent/.env`. Gemini is the default: use `MODEL_PROVIDER=google` with `GOOGLE_API_KEY` and `GOOGLE_MODEL`. To use Groq instead, set `MODEL_PROVIDER=groq` with `GROQ_API_KEY` and `GROQ_MODEL`. The MCP URL must be reachable from inside the agent container. Start the MCP container separately on host port 8080. On Linux, add `--add-host` so `host.docker.internal` resolves to the Docker host.

Run the agent:

```bash
docker run --rm --env-file code/agent/.env \
  --add-host=host.docker.internal:host-gateway \
  -v "$PWD/code/agent/traces:/app/traces" \
  marketing-campaign-agent --case-id case_36
```

For Docker Desktop on Mac or Windows, remove `--add-host=host.docker.internal:host-gateway` if `host.docker.internal` already resolves.

Keep `.env` local; `.gitignore` excludes it. Do not add API keys to the Dockerfile, source files, or image.

The plan is printed as compact JSON. A JSONL trace containing the prompt, model/tool messages, usage metadata, and final plan is appended under `code/agent/traces/`. Image payloads are omitted from trace files; their MCP tool calls and media metadata remain recorded.

## Provider environment

The sample file is [`.env.example`](.env.example). The agent image contains both provider integrations.

## MCP connection

`MCP_URL` defaults to `http://host.docker.internal:8080/mcp`. Override it when the MCP server is reachable through a different Docker network address. The MCP server remains a separate read-only service.
