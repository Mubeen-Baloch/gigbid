# GigBid Portfolio MCP server

A read-only MCP server over a freelancer's portfolio (CV, case studies, repo READMEs and code,
reviews, past proposals with outcomes). Hybrid retrieval with requirement-level search and a
corrective check that says `no_evidence` instead of returning something irrelevant.

## Install in Claude Desktop or Cursor

```json
{
  "mcpServers": {
    "portfolio": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/Mubeen-Baloch/gigbid", "gigbid-portfolio-mcp"],
      "env": { "PORTFOLIO_TENANT": "persona-ai_ml_engineer" }
    }
  }
}
```

Use your own work: lay out a folder like `data/personas/<name>/` (cv.md, case_studies/*.md with front
matter, repos/<repo>/README.md, proposals.jsonl) and set `PORTFOLIO_PERSONAS_DIR=/path/to/parent` and
`PORTFOLIO_TENANT=persona-<name>`.

Docker: `docker build -f infra/docker/python.base.Dockerfile -t gigbid-python-base . && docker build -f infra/docker/mcp.Dockerfile -t gigbid-portfolio .`
then `docker run -p 8201:8201 -e MCP_SERVER=portfolio -e MCP_TOKEN=change-me gigbid-portfolio` (Streamable HTTP at `/mcp`, bearer auth).

## Surface

* Tools: `search_evidence(requirement, k, filters)`, `get_case_study(id)`, `list_skills()`
* Resources: `portfolio://case/{id}`, `portfolio://proposal/{id}`, `portfolio://item/{id}`, `portfolio://skills`
* Prompts: "Answer a screening question from my portfolio", "Do I have evidence for this job?", "Turn a past project into a case study"
