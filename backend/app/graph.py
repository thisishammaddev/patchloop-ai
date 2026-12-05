from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from . import agents
from .config import MAX_FIX_ATTEMPTS
from .state import PatchLoopState


def after_tester(state) -> str:
    if state.get("test_passed"):
        return "reviewer"
    return "developer" if int(state.get("attempts", 0)) < MAX_FIX_ATTEMPTS else "human_review"


def after_reviewer(state) -> str:
    if state.get("review_passed"):
        return "human_review"
    return "developer" if int(state.get("attempts", 0)) < MAX_FIX_ATTEMPTS else "human_review"


def after_human(state) -> str:
    return "create_pr" if state.get("human_decision") == "approved" else "developer"


def build_graph():
    builder = StateGraph(PatchLoopState)
    builder.add_node("issue_analyst", agents.issue_analyst)
    builder.add_node("planner", agents.planner)
    builder.add_node("investigator", agents.investigator)
    builder.add_node("developer", agents.developer)
    builder.add_node("tester", agents.tester)
    builder.add_node("reviewer", agents.reviewer)
    builder.add_node("human_review", agents.human_review)
    builder.add_node("create_pr", agents.create_pr)

    builder.add_edge(START, "issue_analyst")
    builder.add_edge("issue_analyst", "planner")
    builder.add_edge("planner", "investigator")
    builder.add_edge("investigator", "developer")
    builder.add_edge("developer", "tester")
    builder.add_conditional_edges("tester", after_tester, {"reviewer": "reviewer", "developer": "developer", "human_review": "human_review"})
    builder.add_conditional_edges("reviewer", after_reviewer, {"human_review": "human_review", "developer": "developer"})
    builder.add_conditional_edges("human_review", after_human, {"create_pr": "create_pr", "developer": "developer"})
    builder.add_edge("create_pr", END)

    return builder.compile(checkpointer=MemorySaver(), interrupt_before=["human_review"])
