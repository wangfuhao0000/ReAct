from tools.registry import tool


@tool(
    name="http_request",
    description="Make an HTTP GET request to a URL and return the response body as text.",
)
def http_request(url: str) -> str:
    """url: the URL to fetch (must start with http:// or https://)"""
    import urllib.request
    import urllib.error

    if not url.startswith(("http://", "https://")):
        return "Error: URL must start with http:// or https://"

    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "ReAct-Agent/1.0"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            if len(body) > 8000:
                body = body[:8000] + "\n... (truncated)"
            return body
    except urllib.error.URLError as e:
        return f"Error: {e}"
    except Exception as e:
        return f"Error: {e}"
