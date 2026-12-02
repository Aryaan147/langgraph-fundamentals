
import streamlit as st
from backend import chatbot, get_chat_threads
from langchain_core.messages import HumanMessage, AIMessage
from langgraph.types import Command
import uuid


# ---------Utility Func----------

def generate_uuid():
    return str(uuid.uuid4())


def get_config(thread_id):
    return {"configurable": {"thread_id": thread_id}}


def add_thread():
    st.session_state["chat_threads"].insert(
        0, st.session_state["thread_id"]
    )


def reset_chat():
    current_thread = st.session_state["thread_id"]
    current_config = get_config(current_thread)

    # Check whether the current conversation has messages
    current_state = chatbot.get_state(config=current_config)

    if current_state.values and current_state.values.get("messages"):
        # Current conversation has messages: preserve it
        new_thread_id = generate_uuid()
        st.session_state["thread_id"] = new_thread_id
        add_thread()
    else:
        # Current conversation is empty: replace its ID
        new_thread_id = generate_uuid()
        st.session_state["thread_id"] = new_thread_id

        if current_thread in st.session_state["chat_threads"]:
            index = st.session_state["chat_threads"].index(current_thread)
            st.session_state["chat_threads"][index] = new_thread_id
        else:
            add_thread()

    st.session_state["message_history"] = []


def load_conversation(thread_id):
    st.session_state["thread_id"] = thread_id
    st.session_state["message_history"] = []

    config = get_config(thread_id)
    state = chatbot.get_state(config=config)

    if state.values and state.values.get("messages"):
        for msg in state.values["messages"]:

            if isinstance(msg, HumanMessage):
                st.session_state["message_history"].append({
                    "role": "user",
                    "content": msg.content
                })

            elif isinstance(msg, AIMessage) and not msg.tool_calls:
                if msg.content:
                    st.session_state["message_history"].append({
                        "role": "assistant",
                        "content": msg.content
                    })


def handle_result(result):
    # Check whether LangGraph paused for human approval
    if "__interrupt__" in result:
        interrupt_data = result["__interrupt__"][0].value
        st.session_state["pending_interrupts"][
            st.session_state["thread_id"]
        ] = interrupt_data
        return

    # Graph completed
    st.session_state["pending_interrupts"].pop(
        st.session_state["thread_id"], None
    )

    # Find the latest assistant response
    for message in reversed(result["messages"]):
        if isinstance(message, AIMessage) and not message.tool_calls:
            if message.content:
                st.session_state["message_history"].append({
                    "role": "assistant",
                    "content": message.content
                })
            break


# ----------Session setup----------

if "message_history" not in st.session_state:
    st.session_state["message_history"] = []

if "chat_threads" not in st.session_state:
    st.session_state["chat_threads"] = get_chat_threads()

if "thread_id" not in st.session_state:
    st.session_state["thread_id"] = generate_uuid()
    add_thread()

if "pending_interrupts" not in st.session_state:
    st.session_state["pending_interrupts"] = {}

CONFIG = get_config(st.session_state["thread_id"])


# ----------Sidebar----------

st.sidebar.title("LangGraph ChatBot")

if st.sidebar.button("New conversation"):
    reset_chat()
    st.rerun()

st.sidebar.header("Conversation History")

for i, thread in enumerate(st.session_state["chat_threads"]):
    if st.sidebar.button(thread, key=f"thread_{thread}"):
        load_conversation(thread)
        st.rerun()


# ----------Main UI----------

# Display conversation history
for message in st.session_state["message_history"]:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])


# ----------Human Approval UI----------

current_thread = st.session_state["thread_id"]
pending_interrupt = st.session_state["pending_interrupts"].get(current_thread)

if pending_interrupt:
    st.warning(pending_interrupt["question"])

    for tool_call in pending_interrupt["tool_calls"]:
        st.write(f"**Tool:** {tool_call['name']}")
        st.json(tool_call["args"])

    col1, col2 = st.columns(2)

    with col1:
        if st.button("Approve", key=f"approve_{current_thread}"):
            result = chatbot.invoke(
                Command(resume={"approved": True}),
                config=get_config(current_thread)
            )
            handle_result(result)
            st.rerun()

    with col2:
        if st.button("Reject", key=f"reject_{current_thread}"):
            result = chatbot.invoke(
                Command(resume={"approved": False}),
                config=get_config(current_thread)
            )
            handle_result(result)
            st.rerun()


# ----------User Input----------

user_input = st.chat_input(
    "Type here",
    disabled=pending_interrupt is not None
)

if user_input:
    st.session_state["message_history"].append({
        "role": "user",
        "content": user_input
    })

    with st.chat_message("user"):
        st.markdown(user_input)

    with st.chat_message("assistant"):
        result = chatbot.invoke(
            {"messages": [HumanMessage(content=user_input)]},
            config=CONFIG
        )

        handle_result(result)

    st.rerun()
