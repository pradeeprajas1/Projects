"""Headline Court: where do the outlets contradict each other?

    streamlit run app.py

Reads case.json only: no network, no API key. Click a red diamond (or pick a
charge from the list) to cross-examine the witnesses.
"""

import html
import os
from pathlib import Path

import streamlit as st
from streamlit_agraph import Config, Edge, Node, agraph

from court import CASE_FILE, CaseError, build_graph, charges, layout, load_case, witnesses

RED, GREY, ENTITY = "#d62728", "#9e9e9e", "#8fb3d9"
NO_PICK = "— choose a charge —"

st.set_page_config(page_title="Headline Court", layout="wide")
st.markdown(
    """<style>
    .witness-quote {font-size: 1.05rem; line-height: 1.5; border-left: 4px solid #444;
                    padding: .2rem 0 .2rem .8rem; margin: .4rem 0;}
    .clerk {background: #f4f4f4; color: #555; font-style: italic; border-radius: 6px;
            padding: .6rem .8rem; margin-bottom: .8rem;}
    .clerk b {font-style: normal; color: #333;}
    .muted {color: #777; font-size: .85rem;}
    </style>""",
    unsafe_allow_html=True,
)

try:
    # HEADLINE_COURT_CASE lets you rehearse with another case file; the default is case.json.
    case = load_case(Path(os.environ.get("HEADLINE_COURT_CASE") or CASE_FILE))
except CaseError as exc:
    st.error(str(exc))
    st.stop()

facts = {f["id"]: f for f in case["facts"]}
charge_list = charges(case)
charge_label = dict(charge_list)

# ---------------------------------------------------------------- header
st.title("Headline Court")
st.subheader(case.get("story") or "One story, several outlets")
cols = st.columns([3, 1])
cols[0].markdown("**Witnesses:** " + ", ".join(o["name"] for o in case["outlets"]))
cols[1].metric("Contradictions", len(charge_list))

# ---------------------------------------------------------------- sidebar
with st.sidebar:
    st.header("Graph")
    show_agree = st.toggle("Also show agreements", value=False)
    show_unique = st.toggle("Also show single-outlet claims", value=False)
    st.caption("Red diamond = outlets contradict · grey = they agree · dashed = only one outlet reports it.")
show = ("contradict",) + (("agree",) if show_agree else ()) + (("unique",) if show_unique else ())

# ---------------------------------------------------------------- selection state (D11)
st.session_state.setdefault("selected", None)     # fact id shown in the right panel
st.session_state.setdefault("last_click", None)   # agraph keeps returning the last clicked node
if st.session_state["selected"] not in facts:
    st.session_state["selected"] = None


def on_pick():
    pick = st.session_state["charge_pick"]
    st.session_state["selected"] = next((fid for fid, label in charge_list if label == pick), None)


# ---------------------------------------------------------------- graph (left)
left, right = st.columns([3, 2], gap="large")
with left:
    graph = build_graph(case, show)
    if graph.number_of_nodes() == 0:
        st.info("No contradictions in case.json. Use the sidebar to show agreements and single-outlet claims.")
        clicked = None
    else:
        pos = layout(graph)
        selected = st.session_state["selected"]
        nodes = []
        for node_id, data in graph.nodes(data=True):
            x, y = pos[node_id]
            if data["kind"] == "entity":
                nodes.append(Node(id=node_id, label=data["label"], title=data["label"], shape="dot",
                                  size=16, color=ENTITY, x=x, y=y))
                continue
            status = data["status"]
            style = {
                "contradict": {"color": RED},
                "agree": {"color": GREY},
                "unique": {"color": {"background": "#ffffff", "border": GREY},
                           "shapeProperties": {"borderDashes": [4, 4]}, "borderWidth": 2},
            }[status]
            nodes.append(Node(id=node_id, label=data["label"], title=data["reason"], shape="diamond",
                              size=26 if node_id == selected else 16, x=x, y=y,
                              font={"color": RED if status == "contradict" else "#555"}, **style))
        edges = [Edge(source=s, target=t, color="#c8c8c8") for s, t in graph.edges()]
        config = Config(height=560, directed=True, physics=False, hierarchical=False)
        config.width = "100%"  # Config only takes pixels; fill the column instead of overflowing it
        clicked = agraph(nodes=nodes, edges=edges, config=config)

    # A new click on a fact node selects it; clicks on entity circles are ignored.
    if clicked != st.session_state["last_click"]:
        st.session_state["last_click"] = clicked
        if clicked in facts:
            st.session_state["selected"] = clicked

# Keep the fallback list in step with graph clicks (set before the widget is drawn).
st.session_state["charge_pick"] = charge_label.get(st.session_state["selected"], NO_PICK)

# ---------------------------------------------------------------- cross-examination (right)
with right:
    st.selectbox("Charges", [NO_PICK] + [label for _, label in charge_list], key="charge_pick", on_change=on_pick)
    fact = facts.get(st.session_state["selected"])
    if fact is None:
        st.markdown("#### Click a red diamond to cross-examine the witnesses.")
        st.caption("Every quote shown is the outlet's own sentence, copied from its article.")
    else:
        heading = charge_label.get(fact["id"]) or f"{fact['subject']} — {fact['label']}"
        verdict = {"contradict": "Outlets contradict each other", "agree": "Outlets agree",
                   "unique": "Only one outlet reports this"}[fact["status"]]
        st.markdown(f"#### {html.escape(heading)}")
        st.caption(verdict)
        st.markdown(
            f'<div class="clerk"><b>Clerk\'s note (AI summary):</b> {html.escape(fact["reason"])}</div>',
            unsafe_allow_html=True,
        )
        for witness in witnesses(case, fact):
            with st.container(border=True):
                st.markdown(f"**{html.escape(witness['outlet'])}**  "
                            f"<span class='muted'>· published {html.escape(witness['published'])}</span>",
                            unsafe_allow_html=True)
                for quote in witness["quotes"]:
                    st.markdown(f'<div class="witness-quote">“{html.escape(quote)}”</div>', unsafe_allow_html=True)
                if witness["url"]:
                    st.markdown(f"<span class='muted'><a href='{html.escape(witness['url'], quote=True)}' "
                                f"target='_blank'>Read the article</a></span>", unsafe_allow_html=True)
