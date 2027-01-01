# Glama-only build spec. Pin the published image, not the repository checkout.
FROM ghcr.io/enuno/unifi-mcp-server:0.17.0

ENV MCP_SERVER_TRANSPORT=stdio \
    UNIFI_API_TYPE=cloud-ea \
    UNIFI_PROFILE=minimal \
    UNIFI_TOOL_MODE=direct \
    UNIFI_READ_ONLY=true \
    UNIFI_STDIO_ROLE=viewer \
    UNIFI_LOCAL_VERIFY_SSL=true \
    UNIFI_LOCAL_PORT=443 \
    UNIFI_DEFAULT_SITE=default

CMD ["python", "-m", "src.main"]
