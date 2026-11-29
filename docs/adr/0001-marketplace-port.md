# 1. One marketplace port, adapters inside the MCP server
Status: accepted

The graph calls `MarketplacePort`, which calls the Marketplace MCP server. The server chooses a
backend (`GigSimBackend` or `UpworkLiveBackend`) from config. Alternative considered: two MCP
servers and switching connections in the client. Rejected because idempotency, dry_run, rate
limiting and the audit log would then be implemented twice, and live Upwork's write semantics
(drafts only) would leak into the graph. Consequence: switching to live mode is one config value.
