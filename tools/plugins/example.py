from tools.registry import tool


@tool(
    name="word_count",
    description="Count the number of characters, words, and lines in a given text.",
)
def word_count(text: str) -> str:
    """text: the text to analyze"""
    chars = len(text)
    words = len(text.split())
    lines = len(text.splitlines())
    return f"Characters: {chars}, Words: {words}, Lines: {lines}"


@tool(
    name="get_current_time",
    description="Get the current date and time.",
)
def get_current_time() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat()
