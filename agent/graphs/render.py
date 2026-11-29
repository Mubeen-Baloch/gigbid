"""Render both graphs from code: python -m agent.graphs.render -> docs/images/*.mmd"""
from pathlib import Path

from agent.graphs import bid_graph, conversation_graph

OUT = Path(__file__).resolve().parents[2] / "docs" / "images"

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name, g in (("bid_graph", bid_graph.build()), ("conversation_graph", conversation_graph.build())):
        (OUT / f"{name}.mmd").write_text(g.get_graph().draw_mermaid())
        print(f"wrote docs/images/{name}.mmd")
