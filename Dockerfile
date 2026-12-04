# One image runs every part of the simulation: the web console, the service bus
# and each MCP server. The command picks the part (see docker-compose.yml).
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    AGRISIM_HOST=0.0.0.0 \
    AGRISIM_VAR_DIR=/data

WORKDIR /app

# Dependencies first, at pinned versions, so a code change does not reinstall them.
COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-deps .

# Run as an ordinary user. /data holds the PDF files and the bus-side log.
RUN useradd --create-home --uid 10001 agrisim \
    && mkdir -p /data \
    && chown agrisim:agrisim /data
USER agrisim

EXPOSE 8000
CMD ["agrisim", "web"]
