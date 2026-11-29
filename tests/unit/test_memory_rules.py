from langgraph.store.memory import InMemoryStore

from agent.memory import promotion_rules as rules
from agent.memory import store as memory


def test_edit_patterns_detects_cut_first_sentence_and_banned_word():
    before = "I am passionate about AI. You need a RAG bot. I built one [E1]. Call?"
    after = "You need a RAG bot. I built one [E1]. Call?"
    ids = {p["id"] for p in rules.edit_patterns(before, after)}
    assert "cut_first_sentence" in ids and "avoid:passionate" in ids


def test_one_off_edit_is_not_promoted():
    assert rules.promote_style([{"patterns": [{"id": "shorter", "rule": "x"}]}]) == []


def test_pattern_promoted_after_min_support():
    edits = [{"patterns": [{"id": "avoid:passionate", "rule": "Never say passionate"}]}] * 3
    out = rules.promote_style(edits)
    assert out[0]["id"] == "avoid:passionate" and out[0]["promotion_rule"] == "style.support"


async def test_store_promotes_and_respects_deletion():
    st = InMemoryStore()
    before = "I am passionate about this. You need X. I built Y [E1]. Call?"
    after = "You need X. I built Y [E1]. Call?"
    for i in range(3):
        res = await memory.record_edit(st, "u", before, after, f"j{i}")
    assert {r["id"] for r in await memory.style_rules(st, "u")} >= {"avoid:passionate"}
    await memory.delete_style_rule(st, "u", "avoid:passionate")
    await memory.record_edit(st, "u", before, after, "j9")
    assert "avoid:passionate" not in {r["id"] for r in await memory.style_rules(st, "u")}
    assert res["patterns"]


def test_outcome_needs_min_samples():
    recs = [{"category": "llm_apps", "outcome": "replied", "words": 150, "cited": 2, "generic_opening": False}] * 4
    assert rules.promote_outcomes(recs) == {}
    out = rules.promote_outcomes(recs + [{"category": "llm_apps", "outcome": "lost", "words": 300}])
    assert out["llm_apps"]["n"] == 5 and out["llm_apps"]["reply_rate"] == 0.8
