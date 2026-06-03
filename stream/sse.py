import json


def format_sse(event: str, data) -> str:
    if isinstance(data, dict):
        data = json.dumps(data, ensure_ascii=False)
    elif not isinstance(data, str):
        data = str(data)
    return f"event: {event}\ndata: {data}\n\n"


def sse_error(message: str) -> str:
    return format_sse("error", {"message": message})


def sse_done() -> str:
    return format_sse("done", "[DONE]")
