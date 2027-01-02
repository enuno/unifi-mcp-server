# Multi-stage build for UniFi MCP Server
# Using Alpine Linux for minimal attack surface and reduced CVEs

# Images are pinned by digest; Dependabot opens the updates.
FROM ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f AS uv

FROM python:3.15-alpine@sha256:13776e2caf0d34b5e76aedb7cec8682d4912b694e2cfda15ec7391124c1d211b AS builder

# Set environment variables
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Install build dependencies (removed after build)
RUN apk add --no-cache --virtual .build-deps \
    gcc \
    musl-dev \
    libffi-dev \
    openssl-dev \
    cargo \
    rust

# Install uv for faster dependency management
COPY --from=uv /uv /usr/local/bin/uv

# Set working directory
WORKDIR /build

# Copy dependency files
COPY pyproject.toml README.md ./
COPY src ./src

# Install dependencies and build package. Optional extras, e.g.
# --build-arg EXTRAS=fleet for the Postgres controller registry.
ARG EXTRAS=""
RUN uv venv /opt/venv && \
    . /opt/venv/bin/activate && \
    uv pip install --no-cache ".${EXTRAS:+[$EXTRAS]}"

# Final stage - minimal runtime image
FROM python:3.15-alpine@sha256:13776e2caf0d34b5e76aedb7cec8682d4912b694e2cfda15ec7391124c1d211b

# Set environment variables
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/opt/venv/bin:$PATH"

# Target the BusyBox family and SQLite inherited from the Python image
# (CVE-2026-124747 and CVE-2026-119586). Leave unrelated packages unchanged.
# BuildKit includes ARG values in the next RUN cache key. Refresh security
# updates each CI attempt while sharing the layer between scan and push.
ARG RUNTIME_APK_REFRESH
RUN apk upgrade --no-cache busybox busybox-binsh ssl_client sqlite-libs && \
    apk add --no-cache \
    libffi \
    openssl \
    ca-certificates && \
    # Remove apk cache
    rm -rf /var/cache/apk/*

# The app runs from /opt/venv, so the base image's pip is never used at
# runtime; it also vendors old copies of urllib3, msgpack and setuptools'
# pkg_resources that image scanners flag (and the release workflow blocks
# on). Remove it, and the ensurepip wheel that bundles the same copies.
RUN python -m pip uninstall -y pip && \
    rm -rf /usr/local/lib/python3*/ensurepip

# Create non-root user
RUN addgroup -S mcp && \
    adduser -S -G mcp -u 1000 -s /sbin/nologin -D mcp

# Set working directory
WORKDIR /app

# Copy virtual environment from builder
COPY --from=builder /opt/venv /opt/venv

# Copy application code
COPY --chown=mcp:mcp src ./src
COPY --chown=mcp:mcp pyproject.toml README.md ./

# Create directories for logs and config
RUN mkdir -p /app/logs /app/config && \
    chown -R mcp:mcp /app

# Switch to non-root user
USER mcp

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD python -c "import sys; from src.config import Settings; Settings(); sys.exit(0)" || exit 1

# Expose MCP server port (default 3000, configurable via MCP_SERVER_PORT)
EXPOSE 3000

# Default command - run via FastMCP
CMD ["python", "-m", "src.main"]
