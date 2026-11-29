# Change request: the 2 November platform policy update

**What changed (GigSim policy v2, `gigsim/policy_versions.yaml`):** jobs with 20+ proposals cost 50%
more Connects (rounded up), and cover letters over 2,500 characters are rejected.

**What I had to edit:** nothing in `agent/`. The graph reads the live policy at intake through the
Marketplace server's `get_policy` tool and stores it in state; the Writer caps length with
`policy.max_proposal_chars`, the Critic and Compliance Guard check the same value, and Connects cost
always comes from the marketplace's own `get_job` / dry-run preview, so the surcharge appears in the
price rationale and the approval screen automatically. Overrides, if a platform ever announced a rule
without exposing it through an API, go in `agent/config.yaml` → `policy.platform`.

**Diff to absorb it:** 0 lines of agent code; enabling it is one environment variable
(`GIGSIM_POLICY_VERSION=v2`). The test that proves it:
`tests/integration/test_change_request.py` (checks the 2,500-character limit and the 1.5× Connects).

**What that says about the design:** rules that a platform can change belong behind the marketplace
port and in configuration; prompts reference them as variables (`{{max_chars}}` in `writer.md`).
