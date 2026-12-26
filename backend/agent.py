from google import genai
from google.genai import types
from google.genai.types import FunctionCallingConfigMode
from groq import Groq
from backend.config import GROQ_API_KEY, MODEL_NAME
from backend.session_store import get_history, add_message
from backend.tools import TOOL_DEFINITIONS, execute_tool
from logger import get_logger, log_tool_fired
import time
import json

logger = get_logger()
import pathlib

# Configure Gemini client
client = Groq(api_key=GROQ_API_KEY)

# Load system prompt from file
PROMPT_PATH = pathlib.Path(__file__).parent.parent / "prompts" / "1st_system_prompt.md"
SYSTEM_PROMPT = PROMPT_PATH.read_text(encoding="utf-8")

# Conversation end signals
END_PHRASES = [
    "have a good day", "goodbye", "take care", "thank you for your time",
    "we will not contact you", "you've been removed", "talk soon",
    "have a great day", "all the best"
]


def _conversation_ended(text: str) -> bool:
    """Check if agent response signals end of conversation."""
    text_lower = text.lower()
    return any(phrase in text_lower for phrase in END_PHRASES)


def _build_tools() -> list:
    """Convert our tool definitions to OpenAI/Groq tool format."""
    return [
        {
            "type": "function",
            "function": {
                "name": tool["name"],
                "description": tool["description"],
                "parameters": tool["parameters"]
            }
        }
        for tool in TOOL_DEFINITIONS
    ]


def _history_to_contents(history: list) -> list:
    """Convert session history to OpenAI-style messages format."""
    messages = []
    for msg in history:
        role = "assistant" if msg["role"] == "model" else "user"
        text = msg["parts"][0] if msg["parts"] else ""
        messages.append({"role": role, "content": text})
    return messages

def _call_llm_with_retry(client, model, messages, tools, retries=2, delay=1):
    for attempt in range(retries):
        try:
            return client.chat.completions.create(
                model=model,
                messages=messages,
                tools=tools,
                tool_choice="auto"
            )
        except Exception as e:
            print(f"[Agent] Groq call failed attempt {attempt + 1}: {e}")
            if attempt < retries - 1:
                time.sleep(delay)
            else:
                raise e


def run_agent(session_id: str, user_message: str) -> dict:
    # Step 1: Build conversation history (fetch BEFORE adding current message)
    history = get_history(session_id)
    messages = _history_to_contents(history)
    messages.insert(0, {"role": "system", "content": SYSTEM_PROMPT})
    messages.append({"role": "user", "content": user_message})

    # Step 2: Agentic loop
    max_iterations = 10
    iteration = 0
    response_text = ""
    tools_fired = []

    alltools = _build_tools()
    while iteration < max_iterations:
        iteration += 1

        response = _call_llm_with_retry(client, MODEL_NAME, messages, alltools)
        choice_message = response.choices[0].message
        tool_calls = choice_message.tool_calls

        if tool_calls:
            messages.append({
                "role": "assistant",
                "content": choice_message.content,
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {"name": tc.function.name, "arguments": tc.function.arguments}
                    }
                    for tc in tool_calls
                ]
            })

            for tc in tool_calls:
                tool_name = tc.function.name
                tool_args = json.loads(tc.function.arguments)

                print(f"[Agent] Tool call: {tool_name}({tool_args})")

                result = execute_tool(tool_name, tool_args)
                tools_fired.append(tool_name)
                log_tool_fired(logger, session_id, tool_name, result)

                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": json.dumps(result)
                })
            continue

        if choice_message.content:
            response_text = choice_message.content.strip()
            break

        response_text = "I'm sorry, I ran into an issue. Could you please repeat that?"
        break

    if not response_text:
        response_text = "I'm sorry, something went wrong. Please try again."

    # Step 3: Save to session history (once, here, after response is ready)
    try:
        add_message(session_id, "user", user_message)
        add_message(session_id, "model", response_text)
    except Exception as e:
        print(f"[DB ERROR] {e}")

    # Step 4: Return
    return {
        "response": response_text,
        "conversation_ended": _conversation_ended(response_text),
        "tools_fired": tools_fired
    }