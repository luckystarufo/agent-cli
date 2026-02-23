"""web_fetch tool - fetch URL content and convert to markdown, with caching."""

import time
from agentcli.tools.base import ToolResult

TOOL_DEF = {
    "name": "web_fetch",
    "description": (
        "Fetch a URL and return its content as markdown. "
        "HTTP URLs are upgraded to HTTPS automatically. "
        "WILL FAIL for authenticated/private URLs (Google Docs, Jira, Confluence). "
        "Includes a 15-minute cache for repeated access. "
        "Content truncated at 20000 characters."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "url": {
                "type": "string",
                "description": "The URL to fetch (must be fully-formed).",
            },
            "prompt": {
                "type": "string",
                "description": "What information to extract from the page.",
            },
        },
        "required": ["url"],
    },
}

# Simple URL cache: {url: (timestamp, content)}
_cache: dict[str, tuple[float, str]] = {}
CACHE_TTL = 15 * 60  # 15 minutes


def handle(url: str, prompt: str = "", **kwargs) -> ToolResult:
    try:
        import httpx
        from bs4 import BeautifulSoup
        from markdownify import markdownify as md
    except ImportError as e:
        return ToolResult(
            f"Missing dependency for web_fetch: {e}. "
            "Install with: pip install httpx beautifulsoup4 markdownify",
            is_error=True,
        )

    # Upgrade http to https
    if url.startswith("http://"):
        url = "https://" + url[7:]

    # Check cache
    now = time.time()
    if url in _cache:
        cached_time, cached_content = _cache[url]
        if now - cached_time < CACHE_TTL:
            content = cached_content
            if prompt:
                content = f"Prompt: {prompt}\n\nContent:\n{content}"
            return ToolResult(content)

    try:
        response = httpx.get(
            url,
            follow_redirects=True,
            timeout=30,
            headers={
                "User-Agent": "Mozilla/5.0 (compatible; AgentCLI/0.1)",
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            },
        )

        # Check for redirect to different host
        if response.url and str(response.url) != url:
            final_url = str(response.url)
            if _get_host(final_url) != _get_host(url):
                return ToolResult(
                    f"URL redirected to a different host: {final_url}\n"
                    "Make a new web_fetch request with the redirect URL."
                )

        response.raise_for_status()

        content_type = response.headers.get("content-type", "")
        if "text/html" in content_type:
            soup = BeautifulSoup(response.text, "html.parser")
            # Remove non-content elements
            for tag in soup(["script", "style", "nav", "footer", "header",
                           "aside", "noscript", "iframe"]):
                tag.decompose()

            # Try to find main content
            main = soup.find("main") or soup.find("article") or soup.find(role="main")
            target = main if main else soup

            markdown = md(str(target), heading_style="ATX", strip=["img"])

            # Clean up excessive whitespace
            lines = markdown.split("\n")
            cleaned = []
            blank_count = 0
            for line in lines:
                if not line.strip():
                    blank_count += 1
                    if blank_count <= 2:
                        cleaned.append("")
                else:
                    blank_count = 0
                    cleaned.append(line)
            markdown = "\n".join(cleaned)

        elif "application/json" in content_type:
            markdown = f"```json\n{response.text[:15000]}\n```"
        elif "text/plain" in content_type:
            markdown = response.text[:20000]
        else:
            markdown = response.text[:20000]

        # Truncate
        if len(markdown) > 20000:
            markdown = markdown[:20000] + "\n\n... (content truncated)"

        # Cache it
        _cache[url] = (now, markdown)

        # Clean old cache entries
        expired = [k for k, (t, _) in _cache.items() if now - t >= CACHE_TTL]
        for k in expired:
            del _cache[k]

        if prompt:
            markdown = f"Prompt: {prompt}\n\nContent:\n{markdown}"

        return ToolResult(markdown)

    except httpx.HTTPStatusError as e:
        return ToolResult(f"HTTP error {e.response.status_code}: {url}", is_error=True)
    except httpx.ConnectError:
        return ToolResult(f"Connection error: could not connect to {url}", is_error=True)
    except httpx.TimeoutException:
        return ToolResult(f"Timeout: request to {url} timed out after 30s", is_error=True)
    except Exception as e:
        return ToolResult(f"Error fetching URL: {e}", is_error=True)


def _get_host(url: str) -> str:
    """Extract host from URL."""
    try:
        from urllib.parse import urlparse
        return urlparse(url).netloc
    except Exception:
        return url
