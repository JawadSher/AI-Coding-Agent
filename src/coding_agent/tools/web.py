"""Web research tool using Tavily search."""

from __future__ import annotations

from typing import Any

from tavily import TavilyClient

from ..config import TAVILY_API_KEY


def tavily_search(query: str, max_results: int = 5) -> dict[str, Any]:
    """Perform a focused web search using Tavily.

    Returns a dict with 'results' (list of {title, url, content}) and 'error'.
    """
    if not TAVILY_API_KEY:
        return {
            "error": (
                "TAVILY_API_KEY is not configured. Run 'hashcode setup' "
                "or set it in your .env file."
            ),
            "results": [],
        }

    try:
        client = TavilyClient(api_key=TAVILY_API_KEY)
        response = client.search(query=query, max_results=max_results)

        results: list[dict[str, Any]] = []
        for item in response.get("results", []):
            results.append(
                {
                    "title": item.get("title", ""),
                    "url": item.get("url", ""),
                    "content": item.get("content", ""),
                }
            )

        return {"results": results, "error": None}
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc), "results": []}
