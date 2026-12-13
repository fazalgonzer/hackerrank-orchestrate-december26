FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    MARKETING_DATASET_DIR=/app/dataset \
    MCP_HOST=0.0.0.0 \
    MCP_PORT=8080

WORKDIR /app

COPY code/mcp/requirements.txt /app/requirements.txt
RUN python -m pip install --no-cache-dir -r /app/requirements.txt

COPY code/mcp/ /app/mcp/
COPY dataset/ /app/dataset/

EXPOSE 8080

CMD ["python", "/app/mcp/mcp_server.py"]
