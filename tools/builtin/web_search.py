from tools.registry import tool


@tool(
    name="web_search",
    description="Search the web using DuckDuckGo and return top results with titles, URLs, and snippets.",
)
def web_search(query: str, max_results: int = 5) -> str:
    """
    query: search keywords
    max_results: maximum number of results to return (default 5, max 10)
    """
    import urllib.request
    import urllib.parse
    import json

    max_results = min(max(1, max_results), 10)

    try:
        encoded = urllib.parse.quote(query)
        url = f"https://api.duckduckgo.com/?q={encoded}&format=json&no_html=1&skip_disambig=1"
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "ReAct-Agent/1.0"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        results = []

        if data.get("AbstractText"):
            results.append(
                f"[Abstract] {data['AbstractText']}\n  Source: {data.get('AbstractURL', '')}"
            )

        related = data.get("RelatedTopics", [])
        for item in related[:max_results]:
            if isinstance(item, dict):
                text = item.get("Text", "")
                url_item = item.get("FirstURL", "")
                results.append(f"{text}\n  URL: {url_item}")

        if not results:
            return f"No results found for '{query}'."

        return "\n\n".join(results)

    except Exception as e:
        return f"Error: {e}"
