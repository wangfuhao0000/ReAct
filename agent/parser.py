import re

_ACTION_PATTERN = re.compile(r"Action:\s*(.+?)(?:\n|$)", re.IGNORECASE)
_ACTION_INPUT_PATTERN = re.compile(r"Action Input:\s*(.+?)(?:\n|$)", re.IGNORECASE)
_FINAL_ANSWER_PATTERN = re.compile(r"Final Answer:\s*(.+?)(?:\n|$)", re.IGNORECASE)
_THOUGHT_PATTERN = re.compile(r"Thought:\s*(.+?)(?:\n|$)", re.IGNORECASE)


def extract_thought(text: str) -> str:
    match = _THOUGHT_PATTERN.search(text)
    return match.group(1).strip() if match else ""


def extract_action(text: str) -> tuple[str, str] | None:
    action_match = _ACTION_PATTERN.search(text)
    input_match = _ACTION_INPUT_PATTERN.search(text)
    if action_match and input_match:
        return (action_match.group(1).strip(), input_match.group(1).strip())
    return None


def extract_final_answer(text: str) -> str | None:
    match = _FINAL_ANSWER_PATTERN.search(text)
    return match.group(1).strip() if match else None


def has_final_answer(text: str) -> bool:
    return bool(_FINAL_ANSWER_PATTERN.search(text))


def build_system_prompt(tools_prompt: str, tool_names: list[str]) -> str:
    return f"""You are a helpful assistant that can use tools to answer questions. You have access to the following tools:

{tools_prompt}

Use the following format to answer questions:

Question: the input question you must answer
Thought: you should always think about what to do
Action: the action to take, should be one of [{', '.join(tool_names)}]
Action Input: the input to the action
Observation: the result of the action
... (this Thought/Action/Action Input/Observation can repeat)
Thought: I now know the final answer
Final Answer: the final answer to the original input question

When you have the final answer, always start with "Thought: I now know the final answer" followed by "Final Answer: <your answer>".

Begin!"""
