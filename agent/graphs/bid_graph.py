"""Bid graph (one thread per job), hand-written StateGraph (R3, C1).

intake -> [analyst | risk | matcher] (parallel, Send) -> decide
  skip/watch -> END
  bid -> pricing -> writer -> verifier -> critic -(revise, max 2)-> writer
                                           \\-> compliance -> preview -> approval (interrupt)
  approval: approve -> submit -> END | edit -> apply_edit -> preview -> approval | reject -> END
"""
from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from agent.context import Deps
from agent.nodes import analysis, approval, decide_price, drafting
from agent.state import TERMINAL, BidState


def _after(next_node: str):
    def route(state) -> str:
        return "end" if state.get("status") in TERMINAL else next_node
    return route


def after_decide(state) -> str:
    return "pricing" if state.get("status") == "pricing" else "end"


def build(checkpointer=None, store=None):
    g = StateGraph(BidState, context_schema=Deps)
    g.add_node("intake", analysis.intake)
    g.add_node("analyst", analysis.analyst)
    g.add_node("risk", analysis.risk)
    g.add_node("matcher", analysis.matcher)
    g.add_node("decide", decide_price.decide)
    g.add_node("pricing", decide_price.pricing)
    g.add_node("writer", drafting.writer)
    g.add_node("verifier", drafting.verifier)
    g.add_node("critic", drafting.critic)
    g.add_node("compliance", drafting.compliance)
    g.add_node("preview", approval.preview)
    g.add_node("approval", approval.approval)
    g.add_node("apply_edit", approval.apply_edit)
    g.add_node("submit", approval.submit)

    g.add_edge(START, "intake")
    g.add_conditional_edges("intake", analysis.fan_out,
                            {"analyst": "analyst", "risk": "risk", "matcher": "matcher", "end": END})
    for n in ("analyst", "risk", "matcher"):
        g.add_edge(n, "decide")
    g.add_conditional_edges("decide", after_decide, {"pricing": "pricing", "end": END})
    g.add_conditional_edges("pricing", _after("writer"), {"writer": "writer", "end": END})
    g.add_conditional_edges("writer", _after("verifier"), {"verifier": "verifier", "end": END})
    g.add_conditional_edges("verifier", _after("critic"), {"critic": "critic", "end": END})
    g.add_conditional_edges("critic", drafting.after_critic, {"writer": "writer", "compliance": "compliance", "end": END})
    g.add_conditional_edges("compliance", _after("preview"), {"preview": "preview", "end": END})
    g.add_conditional_edges("preview", _after("approval"), {"approval": "approval", "end": END})
    g.add_conditional_edges("approval", approval.after_approval,
                            {"submit": "submit", "apply_edit": "apply_edit", "approval": "approval", "end": END})
    g.add_conditional_edges("apply_edit", _after("preview"), {"preview": "preview", "end": END})
    g.add_edge("submit", END)
    return g.compile(checkpointer=checkpointer, store=store, name="bid_graph")
