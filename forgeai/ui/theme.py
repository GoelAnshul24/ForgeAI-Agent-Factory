"""Small presentation layer for the ForgeAI UI: one stylesheet, page headers, status badges,
metric rows and the pipeline strip. Pages call these instead of repeating markup.

Kept deliberately small: native Streamlit components first, a few CSS rules for spacing and
typography, colours that work in both the light and the dark theme.
"""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any, Iterable

import streamlit as st

ASSETS = Path(__file__).parent / "assets"

# status word -> Streamlit badge colour
STATUS_COLORS = {
    "COMPLETED": "green", "ACCEPTED": "green", "PASS": "green", "DONE": "green",
    "READY": "green", "AVAILABLE": "green", "REACHABLE": "green",
    "REVERTED": "orange", "PARTIAL": "orange", "SKIPPED": "gray", "PENDING": "gray",
    "RUNNING": "blue", "IN PROGRESS": "blue", "BASELINE": "gray", "REFUSED": "orange",
    "FAILED": "red", "FAIL": "red", "NOT STARTED": "gray", "UNAVAILABLE": "red",
    "NOT REACHABLE": "red", "MISSING": "red",
    "DISABLED": "gray", "NOT REQUIRED": "gray", "LIVE CHAT DISABLED": "gray",
    "PUBLIC SHOWCASE": "violet",
}

_CSS = """
<style>
.block-container {max-width: 1240px; padding-top: 2.2rem; padding-bottom: 3rem;}
h1 {font-weight: 700; letter-spacing: -0.02em; margin-bottom: 0.1rem;}
h2, h3 {letter-spacing: -0.01em;}
[data-testid="stMetricLabel"] p {font-size: 0.82rem; font-weight: 600; opacity: 0.75;}
[data-testid="stMetricValue"] {font-size: 1.65rem;}
.fa-sub {font-size: 1.02rem; opacity: 0.78; margin: 0 0 1.1rem 0;}
.fa-eyebrow {font-size: 0.72rem; font-weight: 700; letter-spacing: 0.08em;
             text-transform: uppercase; opacity: 0.6; margin-bottom: 0.15rem;}
.fa-flow {display: flex; flex-wrap: wrap; align-items: stretch; gap: 0.3rem;
          margin: 0.4rem 0 0.2rem 0;}
.fa-step {border: 1px solid rgba(128,128,128,0.35); border-radius: 8px;
          padding: 0.45rem 0.5rem; font-size: 0.8rem; font-weight: 600; line-height: 1.2;
          display: flex; flex-direction: column; justify-content: center;
          flex: 1 1 0; min-width: min-content; overflow-wrap: normal;}
.fa-step small {font-weight: 500; opacity: 0.65; font-size: 0.72rem;}
.fa-step.p0 {border-left: 4px solid rgba(110,120,140,0.8);}
.fa-step.p1 {border-left: 4px solid #5b6bd8;}
.fa-step.p2 {border-left: 4px solid #2e9d78;}
.fa-step.p3 {border-left: 4px solid #d08a2c;}
.fa-step.p4 {border-left: 4px solid #2e9d78; background: rgba(46,157,120,0.08);}
.fa-arrow {align-self: center; opacity: 0.45; font-size: 0.85rem;}
.fa-legend {font-size: 0.8rem; opacity: 0.75; margin-top: 0.3rem;}
.fa-legend span {display: inline-block; width: 10px; height: 10px; border-radius: 2px;
                 margin: 0 0.3rem 0 0.9rem; vertical-align: -1px;}
</style>
"""


def apply() -> None:
    """Inject the stylesheet and the sidebar logo (call once per script run)."""
    st.html(_CSS)
    logo = ASSETS / "logo.svg"
    if logo.is_file():
        st.logo(str(logo), size="large")


def header(title: str, subtitle: str = "", eyebrow: str = "") -> None:
    """Page title with an optional eyebrow line and a muted one-sentence subtitle."""
    if eyebrow:
        st.markdown(f'<div class="fa-eyebrow">{html.escape(eyebrow)}</div>',
                    unsafe_allow_html=True)
    st.title(title)
    if subtitle:
        st.markdown(f'<p class="fa-sub">{html.escape(subtitle)}</p>', unsafe_allow_html=True)


def badge(status: str, help: str | None = None) -> None:
    """A compact status badge (COMPLETED, ACCEPTED, REVERTED, PARTIAL, ...)."""
    label = status.upper()
    st.badge(label, color=STATUS_COLORS.get(label, "gray"), help=help)


def badge_md(status: str) -> str:
    """The same badge as inline Markdown (for expander labels and text)."""
    label = status.upper()
    return f":{STATUS_COLORS.get(label, 'gray')}-badge[{label}]"


def metrics(items: Iterable[tuple[str, Any, str | None]], card_width: int = 128) -> None:
    """Bordered metric cards `(label, value, help)` in a wrapping row: each card keeps its
    width, so on a narrow screen cards move to the next line instead of clipping their text."""
    with st.container(horizontal=True, wrap=True, gap="small"):
        for label, value, hint in items:
            st.metric(label, value, help=hint, border=True, width=card_width)


def pipeline_strip() -> None:
    """The factory pipeline as one wrapped row of steps, coloured by phase."""
    steps = [("Brief + documents", "input", "p0"), ("Intake", "questions", "p1"),
             ("Groundability", "can docs support it?", "p1"),
             ("Agent generation", "declarative config", "p2"),
             ("Eval generation", "≥ 20 cases", "p2"), ("Judge", "per-case verdicts", "p2"),
             ("Optimizer", "max 3 iterations", "p3"), ("Final agent", "+ honest report", "p4")]
    parts = []
    for i, (name, sub, cls) in enumerate(steps):
        if i:
            parts.append('<div class="fa-arrow">→</div>')
        parts.append(f'<div class="fa-step {cls}">{html.escape(name)}'
                     f'<small>{html.escape(sub)}</small></div>')
    legend = ('<div class="fa-legend">Phases:<span style="background:#5b6bd8"></span>'
              'Understand the request<span style="background:#2e9d78"></span>Build and test'
              '<span style="background:#d08a2c"></span>Improve honestly</div>')
    st.markdown(f'<div class="fa-flow">{"".join(parts)}</div>{legend}',
                unsafe_allow_html=True)


def empty_state(title: str, body: str) -> None:
    """A bordered, friendly empty state."""
    with st.container(border=True):
        st.markdown(f"**{title}**")
        st.caption(body)
