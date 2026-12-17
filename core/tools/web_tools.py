import re
import urllib.parse
import urllib.request
import webbrowser

from core.tools._guard import is_tools_cancelled


def _cancelled_result() -> dict:
    return {"status": "cancelled", "message": "Operation cancelled due to application shutdown."}


def open_url(url: str) -> dict:
    """Opens a specific website URL in the default browser."""
    if is_tools_cancelled():
        return _cancelled_result()
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    if is_tools_cancelled():
        return _cancelled_result()
    webbrowser.open(url)
    return {"status": "opened", "url": url}


def search_google(query: str) -> dict:
    """Searches Google in the default browser."""
    if is_tools_cancelled():
        return _cancelled_result()
    url = f"https://www.google.com/search?q={urllib.parse.quote_plus(query)}"
    if is_tools_cancelled():
        return _cancelled_result()
    webbrowser.open(url)
    return {"status": "opened", "url": url}


def open_youtube(query: str, content_type: str = "video") -> dict:
    """Opens a YouTube channel or video search in the default browser.
    content_type: 'channel' to open a specific creator's channel, or 'video' to search videos.
    """
    if is_tools_cancelled():
        return _cancelled_result()
    encoded = urllib.parse.quote_plus(query)
    if content_type.lower() == "channel":
        # EgIQAg== filters YouTube search results to channels only
        search_url = f"https://www.youtube.com/results?search_query={encoded}&sp=EgIQAg%3D%3D"
        target_url = _resolve_first_youtube_url(
            search_url,
            pattern=r'"canonicalBaseUrl":"(/(?:@[^"]+|channel/[^"]+))"',
        )
    else:
        search_url = f"https://www.youtube.com/results?search_query={encoded}"
        target_url = search_url

    if is_tools_cancelled():
        return _cancelled_result()
    webbrowser.open(target_url)
    return {"status": "opened", "url": target_url}


def _resolve_first_youtube_url(search_url: str, pattern: str) -> str:
    """Fetches the YouTube search page and extracts the first matching channel path."""
    if is_tools_cancelled():
        return search_url
    try:
        req = urllib.request.Request(
            search_url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
        )
        with urllib.request.urlopen(req, timeout=4) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
        match = re.search(pattern, html)
        if match:
            return f"https://www.youtube.com{match.group(1)}"
    except Exception:
        pass
    return search_url
