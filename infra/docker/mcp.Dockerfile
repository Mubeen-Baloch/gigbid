# One image, three MCP services: set MCP_SERVER=portfolio|marketplace|workspace.
FROM gigbid-python-base AS mcp
ENV MCP_SERVER=portfolio
CMD ["sh", "-c", "python -m mcp_servers.${MCP_SERVER}.server http"]
