"""web_search tool - search the web for current information."""

import os
from agentcli.tools.base import ToolResult

TOOL_DEF = {
    "name": "web_search",
    "description": (
        "Search the web for current information. Returns search results with titles, "
        "URLs, and snippets. Use for information beyond the knowledge cutoff. "
        "Always include source URLs when using search results in responses."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "The search query.",
            },
            "num_results": {
                "type": "integer",
                "description": "Number of results to return (default: 5, max: 10).",
                "default": 5,
            },
        },
        "required": ["query"],
    },
}


def _search_brave(query: str, num_results: int, api_key: str) -> str:
    """Search using Brave Search API."""
    import httpx

    response = httpx.get(
        "https://api.search.brave.com/res/v1/web/search",
        params={"q": query, "count": num_results},
        headers={
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
            "X-Subscription-Token": api_key,
        },
        timeout=15,
    )
    response.raise_for_status()
    data = response.json()

    results = []
    for item in data.get("web", {}).get("results", []):
        title = item.get("title", "")
        url = item.get("url", "")
        description = item.get("description", "")
        results.append(f"**{title}**\n{url}\n{description}\n")

    return "\n".join(results) if results else "No results found."


def _search_duckduckgo(query: str, num_results: int) -> str:
    """Fallback search using DuckDuckGo HTML (no API key needed)."""
    try:
        import httpx
        from bs4 import BeautifulSoup

        response = httpx.get(
            "https://html.duckduckgo.com/html/",
            params={"q": query},
            headers={"User-Agent": "AgentCLI/0.1"},
            timeout=15,
            follow_redirects=True,
        )
        response.raise_for_status()

        soup = BeautifulSoup(response.text, "html.parser")
        results = []

        for result_div in soup.select(".result")[:num_results]:
            title_tag = result_div.select_one(".result__a")
            snippet_tag = result_div.select_one(".result__snippet")
            if title_tag:
                title = title_tag.get_text(strip=True)
                url = title_tag.get("href", "")
                snippet = snippet_tag.get_text(strip=True) if snippet_tag else ""
                results.append(f"**{title}**\n{url}\n{snippet}\n")

        return "\n".join(results) if results else "No results found."
    except Exception as e:
        return f"Search failed: {e}"


def handle(query: str, num_results: int = 5, **kwargs) -> ToolResult:
    num_results = min(num_results, 10)

    try:
        import httpx
    except ImportError:
        return ToolResult(
            "Missing dependency: httpx. Install with: pip install httpx",
            is_error=True,
        )

    # Try Brave Search API first (if key is set)
    brave_key = os.environ.get("BRAVE_SEARCH_API_KEY", "")
    if brave_key:
        try:
            result = _search_brave(query, num_results, brave_key)
            return ToolResult(result)
        except Exception as e:
            # Fall through to DuckDuckGo
            pass

    # Fallback to DuckDuckGo
    try:
        result = _search_duckduckgo(query, num_results)
        return ToolResult(result)
    except Exception as e:
        return ToolResult(f"Search failed: {e}", is_error=True)
