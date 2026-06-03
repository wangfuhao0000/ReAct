import math

from tools.registry import tool


@tool(
    name="calculator",
    description="Evaluate a mathematical expression. Supports +, -, *, /, **, sqrt, sin, cos, tan, log, abs, pi, e.",
)
def calculator(expression: str) -> str:
    """expression: mathematical expression to evaluate, e.g. '2+3*4', 'sqrt(16)', 'sin(pi/2)'"""
    allowed_names = {
        "abs": abs,
        "round": round,
        "min": min,
        "max": max,
        "sqrt": math.sqrt,
        "sin": math.sin,
        "cos": math.cos,
        "tan": math.tan,
        "asin": math.asin,
        "acos": math.acos,
        "atan": math.atan,
        "log": math.log,
        "log10": math.log10,
        "exp": math.exp,
        "pow": math.pow,
        "pi": math.pi,
        "e": math.e,
        "ceil": math.ceil,
        "floor": math.floor,
        "int": int,
        "float": float,
    }
    try:
        result = eval(expression, {"__builtins__": {}}, allowed_names)
        if isinstance(result, float):
            result = round(result, 10)
        return str(result)
    except Exception as e:
        return f"Error: {e}"
