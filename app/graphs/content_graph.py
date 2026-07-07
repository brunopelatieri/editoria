"""Grafo LangGraph do fluxo de conteúdo (blog + social + imagem).

Fluxo com aprovação humana entre fases (estado persistido em Redis; cada fase
é disparada por um endpoint REST):

  draft/revise: START → [describe_image] → blog_agent | social_agent → END
  image:        START → build_image_prompt → generate_image → END
  finalize:     START → finalize → END
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from app.nodes import content_nodes as cn
from app.state.content_state import ContentState


def build_content_graph():
    g = StateGraph(ContentState)

    g.add_node("describe_image", cn.describe_image)
    g.add_node("blog_agent", cn.blog_agent)
    g.add_node("social_agent", cn.social_agent)
    g.add_node("build_image_prompt", cn.build_image_prompt)
    g.add_node("generate_image", cn.generate_image)
    g.add_node("finalize", cn.finalize)

    g.add_conditional_edges(
        START,
        cn.route_entry,
        {
            "describe": "describe_image",
            "blog": "blog_agent",
            "social": "social_agent",
            "image": "build_image_prompt",
            "finalize": "finalize",
        },
    )
    g.add_conditional_edges(
        "describe_image",
        cn.route_text_agent,
        {"blog": "blog_agent", "social": "social_agent"},
    )
    g.add_edge("blog_agent", END)
    g.add_edge("social_agent", END)
    g.add_edge("build_image_prompt", "generate_image")
    g.add_edge("generate_image", END)
    g.add_edge("finalize", END)

    return g.compile()
