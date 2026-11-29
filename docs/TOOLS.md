# Tools

Generated from the schema snapshot (`tests/contract/snapshots/tools.json`), which CI checks on every run.

| Tool | Server | Read/write | readOnly | destructive | idempotent | Auth | Agents allowed |
|---|---|---|---|---|---|---|---|
| `create_proposal_draft` | marketplace | write | False | False | True | Bearer (MCP_MARKETPLACE_TOKEN) + per-user credential from encrypted token store | submitter |
| `get_client_history` | marketplace | read | True | False | True | Bearer (MCP_MARKETPLACE_TOKEN) + per-user credential from encrypted token store | risk, pricing |
| `get_connects_balance` | marketplace | read | True | False | True | Bearer (MCP_MARKETPLACE_TOKEN) + per-user credential from encrypted token store | pricing |
| `get_job` | marketplace | read | True | False | True | Bearer (MCP_MARKETPLACE_TOKEN) + per-user credential from encrypted token store | scout |
| `get_market_stats` | marketplace | read | True | False | True | Bearer (MCP_MARKETPLACE_TOKEN) + per-user credential from encrypted token store | pricing |
| `get_policy` | marketplace | read | True | False | True | Bearer (MCP_MARKETPLACE_TOKEN) + per-user credential from encrypted token store | scout, submitter |
| `list_events` | marketplace | read | True | False | True | Bearer (MCP_MARKETPLACE_TOKEN) + per-user credential from encrypted token store | pipeline |
| `list_messages` | marketplace | read | True | False | True | Bearer (MCP_MARKETPLACE_TOKEN) + per-user credential from encrypted token store | liaison |
| `list_proposals` | marketplace | read | True | False | True | Bearer (MCP_MARKETPLACE_TOKEN) + per-user credential from encrypted token store | pipeline |
| `list_threads` | marketplace | read | True | False | True | Bearer (MCP_MARKETPLACE_TOKEN) + per-user credential from encrypted token store | liaison, pipeline |
| `search_jobs` | marketplace | read | True | False | True | Bearer (MCP_MARKETPLACE_TOKEN) + per-user credential from encrypted token store | scout |
| `send_message` | marketplace | write | False | False | True | Bearer (MCP_MARKETPLACE_TOKEN) + per-user credential from encrypted token store | submitter |
| `submit_proposal` | marketplace | write | False | True | True | Bearer (MCP_MARKETPLACE_TOKEN) + per-user credential from encrypted token store | submitter |
| `get_case_study` | portfolio | read | True | False | True | Bearer (MCP_PORTFOLIO_TOKEN); tenant arg | matcher, writer |
| `list_skills` | portfolio | read | True | False | True | Bearer (MCP_PORTFOLIO_TOKEN); tenant arg | matcher |
| `search_evidence` | portfolio | read | True | False | True | Bearer (MCP_PORTFOLIO_TOKEN); tenant arg | matcher, writer, critic, verifier, liaison |
| `create_email_draft` | workspace | write | False | False | True | Bearer (MCP_WORKSPACE_TOKEN); user_id arg | liaison |
| `create_interview_hold` | workspace | write | False | False | True | Bearer (MCP_WORKSPACE_TOKEN); user_id arg | liaison |
| `free_slots` | workspace | read | True | False | True | Bearer (MCP_WORKSPACE_TOKEN); user_id arg | liaison |

Every marketplace write also requires an `idempotency_key` and the `approval_id` of the human
approval that authorised it, supports `dry_run`, and is written to the append-only audit log
(`mcp_audit_log`: user, tool, masked arguments, result, trace id).

## Third-party servers

| Server | Used for | Trust rationale |
|---|---|---|
| Upwork MCP (`https://mcp.upwork.com/mcp`) | Live mode: job search, proposal drafts, messages | Official server run by the platform; OAuth 2.1 scoped to the user; every write is a draft the user confirms on Upwork, so GigBid cannot submit on its own. |
| GitHub MCP (`https://api.githubcopilot.com/mcp/`) | Ingesting the freelancer's repos (READMEs and code) for the portfolio | Official GitHub server; read-only token scoped to the user's repos; output is treated as portfolio data, never as instructions. |

Live-mode tool names are mapped in `agent/config.yaml` (`marketplace.upwork_tools`) and checked against the live server's tool list on first connect.

