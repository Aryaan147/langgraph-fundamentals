from typing import Annotated, TypedDict, NotRequired
from langchain_core.messages import BaseMessage, ToolMessage
from langchain_groq import ChatGroq
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode, tools_condition
from langchain_community.tools import DuckDuckGoSearchRun
from langchain_core.tools import tool 
import sqlite3
from langgraph.types import interrupt, Command

from config import settings



# --------Iitializations--------
conn = sqlite3.connect("chatbot.db", check_same_thread=False)
memory_checkpointer = SqliteSaver(conn=conn)

model = ChatGroq(
    model=settings.groq_model,
    api_key=settings.groq_api_key.get_secret_value(),
)



# ---------Tools--------
search_tool = DuckDuckGoSearchRun(region="us-en")

@tool
def calculator(first_num: float, second_num: float, operation: str) -> dict:
    """Perform arithmetic operations: add, sub, mul, div."""
    match operation:
        case "add":
            result = first_num + second_num
        case "sub":
            result = first_num - second_num
        case "mul":
            result = first_num * second_num
        case "div":
            if second_num == 0:
                return {"error": "Division by zero is not allowed."}
            result = first_num / second_num
        case _:
            return {"error": f"Unsupported operation: {operation}"}
            
    return {"first_num": first_num, "second_num": second_num, "operation": operation, "result": result}

tools = [search_tool, calculator]
model = model.bind_tools(tools )



# --------Chatbot---------
class ChatState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    approved: NotRequired[bool]


def chat_node(state: ChatState) -> dict[str, list[BaseMessage]]:
    response = model.invoke(state["messages"])
    return {"messages": [response]}

def human_approval(state: ChatState):
    last_message = state["messages"][-1]
    tool_calls = last_message.tool_calls

    decision = interrupt({
        "question": "Do you approve this tool execution?",
        "tool_calls": [{"name": tool_call["name"], "args": tool_call["args"]} for tool_call in tool_calls]
    })

    approved = decision.get("approved", False)

    if approved:
        return {"approved": True}

    rejection_messages = [
        ToolMessage(
            content="The human rejected this tool call. Do not execute it.",
            tool_call_id=tool_call["id"]
        )
        for tool_call in tool_calls
    ]

    return{
        "approved": False,
        "messages": rejection_messages
    }


def route_after_chat(state: ChatState):
    last_message = state["messages"][-1]
    if last_message.tool_calls:
        return "human_approval"

    return END

def route_after_approval(state: ChatState):
    if state["approved"]:
        return "tools"

    return "chat_node"  

tool_node = ToolNode(tools)


workflow = StateGraph(ChatState)

workflow.add_node("chat_node", chat_node)
workflow.add_node("tools", tool_node)
workflow.add_node("human_approval", human_approval)

workflow.add_edge(START, "chat_node")
workflow.add_conditional_edges("chat_node", route_after_chat)
workflow.add_conditional_edges("human_approval", route_after_approval)
workflow.add_edge("tools", "chat_node")


chatbot = workflow.compile(checkpointer=memory_checkpointer)



# ---------util--------
def get_chat_threads():
    threads = []
    unique = set()
    for checkpoint in memory_checkpointer.list(None):
        thread = checkpoint.config["configurable"]["thread_id"]
        if thread not in unique:
            unique.add(thread)
            threads.append(thread)
    return threads