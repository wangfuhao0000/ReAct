import json as _json

from tools.registry import tool


@tool(
    name="json_parser",
    description="Parse a JSON string and extract a value by path (e.g. 'data.items[0].name'). Useful for processing API responses.",
)
def json_parser(json_string: str, path: str = "$") -> str:
    """
    json_string: a valid JSON string
    path: dot-notation path to extract, e.g. 'users[0].name' or '$' for the whole object
    """
    try:
        obj = _json.loads(json_string)
    except _json.JSONDecodeError as e:
        return f"Error: invalid JSON - {e}"

    if path == "$":
        return _json.dumps(obj, indent=2, ensure_ascii=False)

    try:
        parts = path.replace("[", ".").replace("]", "").split(".")
        current = obj
        for part in parts:
            if not part:
                continue
            if isinstance(current, list):
                current = current[int(part)]
            elif isinstance(current, dict):
                current = current[part]
            else:
                return f"Error: cannot index into {type(current).__name__} at '{part}'"

        if isinstance(current, (dict, list)):
            return _json.dumps(current, indent=2, ensure_ascii=False)
        return str(current)
    except (KeyError, IndexError, ValueError, TypeError) as e:
        return f"Error: {e}"
