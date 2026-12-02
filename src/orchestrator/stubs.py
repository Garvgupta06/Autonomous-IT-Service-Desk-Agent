from src.state import AgentState


def clarify_node(state: AgentState) -> dict:
    return {"response": "Could you tell me a bit more? For example, what exactly "
                        "is happening, and what were you trying to do?"}
