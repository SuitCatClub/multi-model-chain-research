#!/usr/bin/env python3
"""
fetch_page.py — Web scraping utility for corporate proxy environments.
Usage: python fetch_page.py <url> [--output FILE] [--format markdown|html|text]
       [--timeout 30] [--delay 1] [--no-verify] [--ignore-robots]
"""

import argparse
import base64
import html as html_lib
import json
import os
import re
import sys
import threading
import time
import urllib.robotparser
from datetime import datetime, timezone
from urllib.parse import urlparse

import httpx


# ---------------------------------------------------------------------------
# Optional imports
# ---------------------------------------------------------------------------

try:
    import trafilatura
    HAS_TRAFILATURA = True
except ImportError:
    HAS_TRAFILATURA = False

try:
    from markdownify import markdownify as md
    HAS_MARKDOWNIFY = True
except ImportError:
    HAS_MARKDOWNIFY = False

try:
    from playwright.sync_api import sync_playwright
    HAS_PLAYWRIGHT = True
except ImportError:
    HAS_PLAYWRIGHT = False

USER_AGENT = "ResearchFetcher/1.1 (+corporate-cli; respectful scraping)"
ROBOTS_USER_AGENT = "ResearchFetcher"
_LAST_FETCH_BY_HOST: dict[str, float] = {}
_LAST_FETCH_LOCK = threading.Lock()


class FetchPageError(RuntimeError):
    """Raised when page fetching fails without terminating the caller."""

# ---------------------------------------------------------------------------
# SSL / cert helpers
# ---------------------------------------------------------------------------

def _build_client(verify, timeout):
    """Return an httpx.Client with appropriate SSL settings."""
    if not verify:
        ssl_arg = False
    else:
        ca_bundle = os.environ.get("REQUESTS_CA_BUNDLE") or os.environ.get("SSL_CERT_FILE")
        ssl_arg = ca_bundle if ca_bundle else True
    headers = {"User-Agent": USER_AGENT}
    return httpx.Client(verify=ssl_arg, timeout=timeout, headers=headers,
                        follow_redirects=True)


def _host_matches(netloc: str, domain: str) -> bool:
    host = netloc.split(":", 1)[0].lower()
    domain = domain.lower()
    return host == domain or host.endswith(f".{domain}")


def _format_json_body(raw: str, fmt: str) -> str:
    if fmt in ("text", "html"):
        return raw
    return f"```json\n{raw}\n```"


def _try_github_blob(owner: str, repo: str, parts: list[str],
                     client: httpx.Client, headers: dict[str, str]) -> str | None:
    blob_parts = parts[3:]
    if len(blob_parts) < 2:
        return None

    for split_idx in range(1, len(blob_parts)):
        ref = "/".join(blob_parts[:split_idx])
        file_path = "/".join(blob_parts[split_idx:])
        api = f"https://api.github.com/repos/{owner}/{repo}/contents/{file_path}?ref={ref}"
        try:
            resp = client.get(api, headers=headers)
            if resp.status_code == 404:
                continue
            resp.raise_for_status()
            payload = resp.json()
            if payload.get("type") != "file":
                return None
            content = base64.b64decode(payload["content"]).decode("utf-8", errors="replace")
            return f"# {file_path}\n\n```\n{content}\n```"
        except Exception:
            continue
    return None

# ---------------------------------------------------------------------------
# robots.txt
# ---------------------------------------------------------------------------

def _robots_policy(url: str, client: httpx.Client) -> tuple[bool, float | None]:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return True, None
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    rp = urllib.robotparser.RobotFileParser()
    rp.set_url(robots_url)
    try:
        resp = client.get(robots_url)
        if resp.status_code >= 400:
            return True, None
        rp.parse(resp.text.splitlines())
    except Exception:
        return True, None  # assume allowed if robots.txt unreachable
    crawl_delay = rp.crawl_delay(ROBOTS_USER_AGENT)
    if crawl_delay is None:
        crawl_delay = rp.crawl_delay("*")
    return rp.can_fetch(ROBOTS_USER_AGENT, url), float(crawl_delay) if crawl_delay else None


def _respect_crawl_delay(host: str, crawl_delay: float | None) -> None:
    if not crawl_delay or crawl_delay <= 0:
        return
    with _LAST_FETCH_LOCK:
        now = time.monotonic()
        last_fetch = _LAST_FETCH_BY_HOST.get(host)
        if last_fetch is None:
            remaining = crawl_delay
        else:
            remaining = crawl_delay - (now - last_fetch)
        # Record projected fetch time inside the lock so concurrent threads
        # queue behind us instead of computing the same sleep window.
        _LAST_FETCH_BY_HOST[host] = now + max(remaining, 0)
    if remaining > 0:
        print(f"[info] Respecting robots crawl-delay: sleeping {remaining:.1f}s", file=sys.stderr)
        time.sleep(remaining)

# ---------------------------------------------------------------------------
# API shortcuts
# ---------------------------------------------------------------------------

def _try_reddit(url: str, client: httpx.Client) -> str | None:
    """Fetch Reddit post/page via JSON API."""
    parsed = urlparse(url)
    if not _host_matches(parsed.netloc, "reddit.com"):
        return None
    # Strip query/fragment before appending .json to avoid malformed URLs
    clean_path = f"{parsed.scheme}://{parsed.netloc}{parsed.path}".rstrip("/")
    json_url = clean_path if clean_path.endswith(".json") else clean_path + ".json"
    try:
        resp = client.get(json_url, headers={"Accept": "application/json"})
        resp.raise_for_status()
        data = resp.json()
        lines = []
        post = data[0]["data"]["children"][0]["data"] if isinstance(data, list) else {}
        lines.append(f"# {post.get('title', 'Reddit Post')}\n")
        lines.append(f"**r/{post.get('subreddit', '')}** | by u/{post.get('author', '')}")
        lines.append(f"\n{post.get('selftext', '').strip()}\n")
        if isinstance(data, list) and len(data) > 1:
            for comment in data[1]["data"]["children"][:10]:
                c = comment.get("data", {})
                if c.get("body"):
                    lines.append(f"\n> **u/{c.get('author','')}**: {c['body']}")
        return "\n".join(lines)
    except Exception:
        return None


def _try_github(url: str, client: httpx.Client) -> str | None:
    """Convert GitHub URLs to API calls."""
    parsed = urlparse(url)
    if parsed.netloc not in ("github.com", "www.github.com"):
        return None
    parts = parsed.path.strip("/").split("/")
    if len(parts) < 2:
        return None
    owner, repo = parts[0], parts[1]
    token = os.environ.get("GITHUB_TOKEN")
    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    # File blob: github.com/owner/repo/blob/branch/path
    if len(parts) >= 5 and parts[2] == "blob":
        return _try_github_blob(owner, repo, parts, client, headers)
    # Repo root
    try:
        resp = client.get(f"https://api.github.com/repos/{owner}/{repo}", headers=headers)
        resp.raise_for_status()
        info = resp.json()
        return (f"# {info.get('full_name')}\n\n{info.get('description','')}\n\n"
                f"⭐ {info.get('stargazers_count',0)} | 🍴 {info.get('forks_count',0)} | "
                f"Language: {info.get('language','')}\n\nURL: {info.get('html_url')}")
    except Exception:
        return None


def _try_huggingface(url: str, client: httpx.Client) -> str | None:
    """Use HuggingFace API for model/dataset pages."""
    parsed = urlparse(url)
    if parsed.netloc not in ("huggingface.co", "www.huggingface.co"):
        return None
    parts = parsed.path.strip("/").split("/")
    try:
        if parts[0] == "datasets" and len(parts) >= 3:
            api_url = f"https://huggingface.co/api/datasets/{parts[1]}/{parts[2]}"
        elif len(parts) >= 2:
            api_url = f"https://huggingface.co/api/models/{parts[0]}/{parts[1]}"
        else:
            return None
        resp = client.get(api_url)
        resp.raise_for_status()
        data = resp.json()
        model_id = data.get("modelId") or data.get("id", "")
        tags = ", ".join(data.get("tags", [])[:10])
        downloads = data.get("downloads", data.get("downloadsAllTime", "n/a"))
        likes = data.get("likes", "n/a")
        return (f"# {model_id}\n\n"
                f"**Tags:** {tags}\n"
                f"**Downloads:** {downloads} | **Likes:** {likes}\n\n"
                f"URL: {url}")
    except Exception:
        return None


def _try_api_shortcuts(url: str, client: httpx.Client) -> str | None:
    for fn in (_try_reddit, _try_github, _try_huggingface):
        result = fn(url, client)
        if result:
            return result
    return None

# ---------------------------------------------------------------------------
# HTML → content extraction
# ---------------------------------------------------------------------------

def _extract_content(html: str, fmt: str, url: str) -> tuple[str, str]:
    """Return (title, content) from raw HTML."""
    title_match = re.search(r"<title[^>]*>(.*?)</title>", html, re.IGNORECASE | re.DOTALL)
    title = html_lib.unescape(title_match.group(1).strip()) if title_match else ""

    if fmt in ("markdown", "text") and HAS_TRAFILATURA:
        out_fmt = "markdown" if fmt == "markdown" else "text"
        extracted = trafilatura.extract(html, output_format=out_fmt, url=url,
                                        include_comments=False, include_tables=True,
                                        favor_recall=True)
        if extracted:
            return title, extracted

    if fmt == "html":
        return title, html

    # Fallback: markdownify or strip tags
    if fmt == "markdown" and HAS_MARKDOWNIFY:
        return title, md(html, heading_style="ATX", strip=["script", "style"])

    # Last resort: strip HTML tags
    clean = re.sub(r"(?is)<(script|style|noscript).*?>.*?</\1>", " ", html)
    clean = re.sub(r"(?i)<br\s*/?>", "\n", clean)
    clean = re.sub(r"(?i)</(p|div|section|article|li|tr|h[1-6])\s*>", "\n", clean)
    clean = re.sub(r"<[^>]+>", "", clean)
    clean = html_lib.unescape(clean)
    clean = re.sub(r"\n{3,}", "\n\n", clean).strip()
    return title, clean

# ---------------------------------------------------------------------------
# Tier 1: httpx fetch
# ---------------------------------------------------------------------------

def _fetch_httpx(url: str, client: httpx.Client) -> str:
    resp = client.get(url)
    resp.raise_for_status()
    ct = resp.headers.get("content-type", "")
    if "json" in ct:
        return json.dumps(resp.json(), indent=2)
    return resp.text

# ---------------------------------------------------------------------------
# Tier 2: Playwright fetch (JS-heavy SPAs)
# ---------------------------------------------------------------------------

def _fetch_playwright(url: str, timeout: int, verify: bool) -> str:
    with sync_playwright() as p:
        launch_args: dict = {"headless": True}
        proxy_url = os.environ.get("HTTPS_PROXY") or os.environ.get("HTTP_PROXY")
        if proxy_url:
            launch_args["proxy"] = {"server": proxy_url}
        browser = p.chromium.launch(**launch_args)
        try:
            ctx_args: dict = {"user_agent": USER_AGENT}
            if not verify:
                ctx_args["ignore_https_errors"] = True
            ctx = browser.new_context(**ctx_args)
            try:
                page = ctx.new_page()
                page.goto(url, timeout=timeout * 1000, wait_until="networkidle")
                return page.content()
            finally:
                ctx.close()
        finally:
            browser.close()

# ---------------------------------------------------------------------------
# Output formatting
# ---------------------------------------------------------------------------

def _format_output(url: str, title: str, content: str, fmt: str) -> str:
    if fmt == "html":
        return content
    ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
    title = title.replace("\r", " ").replace("\n", " ").strip()
    header = (
        "---\n"
        f"url: {json.dumps(url)}\n"
        f"fetched: {json.dumps(ts)}\n"
        f"title: {json.dumps(title)}\n"
        "---\n\n"
    )
    return header + content

# ---------------------------------------------------------------------------
# Main fetch orchestrator
# ---------------------------------------------------------------------------

def fetch(url: str, fmt: str, timeout: int, verify: bool,
          ignore_robots: bool, delay: float = 0.0) -> str:
    if not verify:
        print("[warning] SSL verification disabled (--no-verify)", file=sys.stderr)
    if delay > 0:
        time.sleep(delay)

    client = _build_client(verify, timeout)
    try:
        return _fetch_inner(url, fmt, timeout, verify, ignore_robots, client)
    finally:
        client.close()


def _fetch_inner(url: str, fmt: str, timeout: int, verify: bool,
                 ignore_robots: bool, client: httpx.Client) -> str:
    if not ignore_robots:
        allowed, crawl_delay = _robots_policy(url, client)
        if not allowed:
            raise FetchPageError(
                f"robots.txt disallows scraping {url}. Use --ignore-robots to override."
            )
        _respect_crawl_delay(urlparse(url).netloc, crawl_delay)

    # API shortcuts
    api_content = None if fmt == "html" else _try_api_shortcuts(url, client)
    if api_content:
        title = urlparse(url).netloc
        return _format_output(url, title, api_content, fmt)

    # Tier 1: httpx
    html = None
    # Tracks whether SSL was detected as broken so Playwright also skips verification.
    playwright_verify = verify
    try:
        raw = _fetch_httpx(url, client)
        stripped = raw.lstrip()
        if stripped.startswith("{") or stripped.startswith("["):
            json_content = _format_json_body(raw, fmt)
            return _format_output(url, url, json_content, fmt)
        html = raw
    except httpx.HTTPStatusError as e:
        status = e.response.status_code
        if status in (403, 429, 503) and HAS_PLAYWRIGHT:
            print(f"[warning] HTTP {status} -- falling back to Playwright", file=sys.stderr)
        else:
            raise FetchPageError(f"HTTP {status} from {url}") from e
    except httpx.RequestError as e:
        err_str = str(e)
        ssl_keywords = ("ssl", "certificate", "handshake", "tls", "wrong version", "cert")
        if verify and any(k in err_str.lower() for k in ssl_keywords):
            # Auto-retry without SSL verification (corporate proxy intercept)
            print("[warning] SSL verification failed -- retrying with verify=False", file=sys.stderr)
            playwright_verify = False  # SSL is broken; Playwright must also skip verification
            no_verify_client = _build_client(False, timeout)
            try:
                raw = _fetch_httpx(url, no_verify_client)
                stripped = raw.lstrip()
                if stripped.startswith("{") or stripped.startswith("["):
                    json_content = _format_json_body(raw, fmt)
                    return _format_output(url, url, json_content, fmt)
                html = raw
            except Exception as e2:
                print(f"[tier1 ssl-retry failed] {e2}", file=sys.stderr)
            finally:
                no_verify_client.close()
        if html is None:
            print(f"[tier1 failed] {type(e).__name__}: {e}", file=sys.stderr)
            if not HAS_PLAYWRIGHT:
                raise FetchPageError(
                    "No fallback available. Try --no-verify or install playwright."
                ) from e
            print("[info] Falling back to Playwright...", file=sys.stderr)

    # Tier 2: Playwright fallback
    if html is None and HAS_PLAYWRIGHT:
        try:
            html = _fetch_playwright(url, timeout, playwright_verify)
        except Exception as e:
            raise FetchPageError(f"Playwright fallback failed: {e}") from e

    if html is None:
        raise FetchPageError("All fetch strategies failed.")

    title, content = _extract_content(html, fmt, url)
    return _format_output(url, title, content, fmt)

# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    # Ensure stdout/stderr handle Unicode on Windows (cp1252 chokes on em-dashes, emoji, etc.)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description="Fetch web pages through corporate proxies.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("url", help="URL to fetch")
    parser.add_argument("--output", "-o", metavar="FILE", help="Write output to file")
    parser.add_argument("--format", "-f", choices=["markdown", "html", "text"],
                        default="markdown", dest="fmt")
    parser.add_argument("--timeout", type=int, default=30, metavar="SEC")
    parser.add_argument("--delay", type=float, default=1.0, metavar="SEC",
                        help="Delay before fetch (rate limiting)")
    parser.add_argument("--no-verify", action="store_true",
                        help="Disable SSL certificate verification (last resort)")
    parser.add_argument("--ignore-robots", action="store_true",
                        help="Ignore robots.txt restrictions")
    args = parser.parse_args()

    try:
        result = fetch(
            url=args.url,
            fmt=args.fmt,
            timeout=args.timeout,
            verify=not args.no_verify,
            ignore_robots=args.ignore_robots,
            delay=args.delay,
        )
    except FetchPageError as e:
        print(f"[error] {e}", file=sys.stderr)
        sys.exit(1)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(result)
        print(f"[saved] {args.output}", file=sys.stderr)
    else:
        print(result)


if __name__ == "__main__":
    main()
