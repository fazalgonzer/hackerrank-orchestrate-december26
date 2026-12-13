FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    MCP_URL=http://host.docker.internal:8080/mcp \
    AGENT_TRACE_DIR=/app/traces

WORKDIR /app

COPY code/agent/requirements.txt /app/requirements.txt
RUN python -m pip install --no-cache-dir -r /app/requirements.txt
RUN python -c "from langchain.mcp import MCPAdapter; from langchain_groq import ChatGroq; from langchain_google_genai import ChatGoogleGenerativeAI; print('Agent dependencies imported successfully')"

COPY code/agent/ /app/agent/
RUN mkdir -p /app/traces

ENTRYPOINT ["python", "/app/agent/runner.py"]
