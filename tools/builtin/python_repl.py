from tools.registry import tool


@tool(
    name="python_repl",
    description="Execute Python code and return the result. WARNING: this is a dangerous tool that can execute arbitrary code.",
    dangerous=True,
)
def python_repl(code: str) -> str:
    """code: Python code to execute. The last expression's value will be returned if it's not None."""
    import io
    import sys

    old_stdout = sys.stdout
    old_stderr = sys.stderr
    sys.stdout = io.StringIO()
    sys.stderr = io.StringIO()

    safe_builtins = {
        "abs": abs,
        "all": all,
        "any": any,
        "bin": bin,
        "bool": bool,
        "chr": chr,
        "dict": dict,
        "divmod": divmod,
        "enumerate": enumerate,
        "filter": filter,
        "float": float,
        "format": format,
        "frozenset": frozenset,
        "getattr": getattr,
        "hasattr": hasattr,
        "hash": hash,
        "hex": hex,
        "int": int,
        "isinstance": isinstance,
        "issubclass": issubclass,
        "iter": iter,
        "len": len,
        "list": list,
        "map": map,
        "max": max,
        "min": min,
        "next": next,
        "oct": oct,
        "ord": ord,
        "pow": pow,
        "print": print,
        "range": range,
        "repr": repr,
        "reversed": reversed,
        "round": round,
        "set": set,
        "slice": slice,
        "sorted": sorted,
        "str": str,
        "sum": sum,
        "tuple": tuple,
        "type": type,
        "zip": zip,
    }

    try:
        result = eval(code, {"__builtins__": safe_builtins}, {})
        output = sys.stdout.getvalue()
        errors = sys.stderr.getvalue()

        parts = []
        if output:
            parts.append(f"[stdout]\n{output.rstrip()}")
        if errors:
            parts.append(f"[stderr]\n{errors.rstrip()}")
        if result is not None:
            parts.append(f"[result]\n{result!r}")
        if not parts:
            parts.append("(executed successfully, no output)")
        return "\n\n".join(parts)
    except Exception as e:
        return f"Error: {type(e).__name__}: {e}"
    finally:
        sys.stdout = old_stdout
        sys.stderr = old_stderr
