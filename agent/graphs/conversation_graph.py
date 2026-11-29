"""Conversation graph (one thread per client conversation).

load_thread -> classify (question | negotiation | interview_request | scam_signal)
  -> draft_reply (+ free slots) -> reply_preview -> reply_approval (interrupt)
  approve -> send -> END | edit -> reply_preview -> reply_approval | reject -> END
"""
from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from agent.context import Deps
from agent.nodes import liaison
from agent.state import TERMINAL, ConversationState


def _after(nxt: str):
    return lambda s: "end" if s.get("status") in TERMINAL else nxt


def build(checkpointer=None, store=None):
    g = StateGraph(ConversationState, context_schema=Deps)
    g.add_node("load_thread", liaison.load_thread)
    g.add_node("classify", liaison.classify)
    g.add_node("draft_reply", liaison.draft_reply)
    g.add_node("reply_preview", liaison.reply_preview)
    g.add_node("reply_approval", liaison.reply_approval)
    g.add_node("send", liaison.send)
    g.add_edge(START, "load_thread")
    g.add_conditional_edges("load_thread", _after("classify"), {"classify": "classify", "end": END})
    g.add_conditional_edges("classify", _after("draft_reply"), {"draft_reply": "draft_reply", "end": END})
    g.add_conditional_edges("draft_reply", _after("reply_preview"), {"reply_preview": "reply_preview", "end": END})
    g.add_conditional_edges("reply_preview", _after("reply_approval"), {"reply_approval": "reply_approval", "end": END})
    g.add_conditional_edges("reply_approval", liaison.after_reply_approval,
                            {"send": "send", "reply_preview": "reply_preview", "end": END})
    g.add_edge("send", END)
    return g.compile(checkpointer=checkpointer, store=store, name="conversation_graph")
