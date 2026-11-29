# Signature extension: X2, proposal experiments

Two (or more) proposal strategies run as a **paired A/B test** in GigSim with a significance test
on reply rate.

* Strategies live in config (`writer.strategies` in `agent/config.yaml`): `evidence_first` (default),
  `short` (≤ 90 words: problem, best cited project, rate, call to action) and `plan_first`.
  The Writer prompt receives the strategy text, and the deterministic writer implements the same
  structures, so the experiment runs on every profile.
* Design: both strategies write a proposal for the **same fixed jobs** (first N gold-"bid" jobs per
  persona), so the comparison controls for job and client. Each proposal is submitted to GigSim (eval
  harness only; the product never auto-approves), the simulator clock is advanced 60 h, and replies,
  interviews and hires are read back.
* Test: exact McNemar on the discordant pairs (the correct test for paired binary outcomes), with a
  two-proportion z-test reported for reference.

Run: `python -m evals.runners.ab_test --a evidence_first --b short --per-persona 20`
→ `evals/results/ab_test.json`. The README shows the latest result. A non-significant
difference is reported as such; the shipped default does not change unless p < 0.05.

## What the experiment showed (and a lesson about the simulator)

The first paired run reported `evidence_first` 71.7% vs `short` 53.3% replies, McNemar p = 0.043:
"significant". That run had two flaws. Connects ran out for whichever strategy ran second, and
GigSim seeded each client's decision on the random proposal id, so the same text could get a
different outcome on every run. With both fixed (the eval account is topped up, and decisions are
seeded on job + exact text + price), two consecutive runs give identical reply rates, and the
difference shrinks to the one in the README table, which is not significant. The default stays
`evidence_first`. Before trusting a simulator A/B result, check that rerunning it reproduces the
same numbers.
