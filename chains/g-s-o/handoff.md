## Pass 1: GPT-5
### Changes Made
- Fixed robots crawl-delay handling so the first request to a host is not delayed before any fetch has happened.
- Fixed JSON response formatting so `--format html` returns raw JSON instead of markdown code fences.

### Deliberately Left Alone
- **robots.txt fail-open behavior**: If `robots.txt` cannot be fetched or parsed, the scraper proceeds. In corporate proxy environments this is plausibly intentional, and tightening it could create false negatives.
- **GitHub blob decoding assumes text**: The GitHub shortcut decodes file contents as text. I considered hardening it for binary blobs, but this utility appears aimed at readable page/content extraction and changing that contract felt too broad for this pass.

### Uncertain (flagged but not changed)
- **Playwright `wait_until="networkidle"`**: This can be brittle on pages with long-lived connections and may cause unnecessary fallback failures, but I did not have a reproducible case here.

## Pass 2: Sonnet
### Changes Made
- **HTML entity decoding in title** (`_extract_content`, line 223): Added `html_lib.unescape()` around the extracted `<title>` text. The module was already imported and applied to body text (line 245), but the title extraction missed it entirely. Pages with `&amp;`, `&#x2019;`, `&ndash;`, etc. in their `<title>` tags were emitting raw entities into the YAML front matter verbatim.
- **Moved `import base64` to top-level** (`_try_github`, line 164 → top of file): The import was buried inside the function body. It works due to Python's import cache but violates the convention that all stdlib imports belong at the top. Moved it to the alphabetically correct position alongside the other stdlib imports.

### Deliberately Left Alone
- **`wait_until="networkidle"` in Playwright** (GPT-5's uncertainty): Still flagged but unchanged. On some pages — particularly those using SSE or WebSockets — this waits unnecessarily long and can cause Playwright to report a timeout. `"domcontentloaded"` would be faster and often sufficient. But without a reproducible failure case, changing a fallback behavior feels risky. Left for a pass that can actually test it.
- **robots.txt fail-open** (GPT-5's deliberate decision): Agreed. In a corporate proxy environment, robots.txt is sometimes blocked at the proxy layer. Failing open is the pragmatic call here.
- **GitHub blob decoding assumes text** (GPT-5's deliberate decision): Agreed. The utility targets readable content; adding binary detection would change the return type contract.
- **Duplicate JSON detection logic** (lines 343–345 and 362–365): The same three-line "is this JSON? format and return" block appears in both the normal httpx path and the SSL-retry path. A helper would be cleaner, but the duplication is inert — both copies behave identically. Not worth the refactor risk in a review pass.
- **API shortcut title is the netloc** (line 335): When an API shortcut succeeds (Reddit, GitHub, HuggingFace), the YAML front-matter title is set to `urlparse(url).netloc` (e.g. `"reddit.com"`), even though the API content starts with a proper `# Title` heading. Cosmetically wrong, but the heading in the body is the authoritative title — the front-matter field is a fallback. Not a bug.
- **`_respect_crawl_delay` TOCTOU window**: The lock is released between reading `last_fetch` and writing the updated timestamp. In theory, two concurrent threads fetching the same host could both under-wait. In practice this is a single-threaded CLI — a non-issue.

### Disagreements with Pass 1
- None. GPT-5's two deliberate decisions both hold on re-examination.

### Uncertain
- **`base64.b64decode` with newlines in GitHub API response**: GitHub's API returns base64 content with embedded `\n` characters. Python's `b64decode` with `validate=False` (the default) silently discards non-base64 characters, so this works today. But the contract is subtle — if someone passes `validate=True` in future, it breaks. Left alone because the current behavior is correct and the fix would require an explicit `validate=False` annotation that might look like a workaround without a comment explaining why.
- **`_try_reddit` IndexError risk**: `data[0]["data"]["children"][0]["data"]` will raise `IndexError` if the children list is empty (e.g., a deleted post). The outer `except Exception: return None` catches it, so it silently falls through to the full HTML scrape path. That's probably the right behavior, but the silence is a small diagnostic hazard. Didn't change it — the catch-all is load-bearing across this entire function.

## Pass 3: Opus — FINAL
### Changes Made
- **URL scheme validation** (`_fetch_inner`, top of function): Added early rejection of non-`http`/`https` URLs. Without this, a `file://` or `javascript:` URL would fail at httpx, then the Playwright fallback could successfully open local files via `page.goto()`. Not exploitable when the user controls the URL, but dangerous if this function is ever called with redirect-derived or untrusted input. Defense in depth.
- **JSON body-sniffing hardened with `json.loads` validation** (both the normal httpx path and the SSL-retry path): The prior heuristic — `raw.lstrip().startswith("{") or startswith("[")` — treated anything starting with `{` or `[` as JSON. While unlikely, a malformed HTML response or non-JSON text starting with these characters would be misrouted: wrapped in code fences and emitted without content extraction. Now the start-character check is a fast pre-filter, followed by `json.loads()` confirmation. Cost is one parse attempt per response already identified by content-type OR starting character — negligible vs. network I/O.
- **HuggingFace datasets guard** (`_try_huggingface`, line 190): Added `parts[0] != "datasets"` to the `elif` branch. Previously, a URL like `huggingface.co/datasets/incomplete` (only 2 path segments) would fail the `len(parts) >= 3` datasets check, then fall through to the model API branch and make a spurious request to `https://huggingface.co/api/models/datasets/incomplete`. The catch-all masks the 404, but it's a wasted network round-trip and confuses debugging.

### Deliberately Left Alone
- **`wait_until="networkidle"` in Playwright**: GPT-5 flagged, Sonnet re-flagged. I agree it stays. Changing to `"domcontentloaded"` would speed up the fallback path but risks returning incomplete content for SPAs — the exact pages that need Playwright in the first place. Needs real-world testing, not review-time guessing.
- **robots.txt fail-open**: Both prior passes agreed. I concur — in a corporate proxy environment, blocking on unreachable robots.txt would make the tool unusable.
- **Duplicate JSON detection blocks** (normal path + SSL-retry path): Sonnet noted this and left it. I added `json.loads` validation to both copies identically. Extracting a helper would be the clean move, but it changes call semantics and error propagation in ways that need testing. The duplication is now 6 lines × 2 instead of 3 × 2 — still tolerable.
- **`_respect_crawl_delay` TOCTOU window**: Single-threaded CLI. The lock split is fine.
- **GitHub blob `base64.b64decode` with embedded newlines**: Sonnet's analysis is correct — Python's default `validate=False` silently skips `\n`. The behavior is correct; the fragility is hypothetical.
- **API shortcut title set to `netloc`**: Cosmetic. The body contains the real title as a heading.

### Disagreements with Prior Passes
- None. Both GPT-5's and Sonnet's changes were sound. Sonnet's `html_lib.unescape()` on title and `import base64` hoist were correct improvements. GPT-5's crawl-delay first-request fix and JSON format fix addressed real bugs. All deliberate-leave-alone decisions hold.

### Uncertain / Flagged for Human Review
- **API shortcuts return markdown even when `--format text`**: When a Reddit/GitHub/HuggingFace API shortcut succeeds, the content contains markdown formatting (`# heading`, `**bold**`, etc.) and is passed directly to `_format_output` — bypassing `_extract_content` entirely. For `--format markdown` this is correct. For `--format text` the user gets markdown syntax in "plain text" output. Fixing this requires stripping markdown formatting from API output, which is non-trivial and changes the output contract. Flagging rather than acting.
- **`follow_redirects=True` can cross host boundaries after robots check**: The robots.txt check validates the original URL's host. If the server redirects to a different domain, that domain's robots.txt is never consulted. This is a common limitation in scrapers but worth knowing.
- **`_fetch_httpx` returns decoded text, not bytes, to trafilatura**: Trafilatura can do its own encoding detection from raw bytes, but receives pre-decoded `resp.text`. For pages with incorrect charset headers, trafilatura loses the ability to correct the encoding. Fixing this would require threading bytes through the pipeline — too invasive for a review pass.

### Summary
The code is in good shape after three passes. The structural decisions (tiered fallback, fail-open robots, API shortcuts) are sound. My changes address a defense-in-depth gap (scheme validation), a correctness edge case (JSON sniffing false positives), and a wasted-request bug (HuggingFace path). The most important thing for a human to review is the `--format text` behavioral inconsistency with API shortcuts — it's a design question, not a bug, and needs a product decision on whether API shortcut output should be post-processed to strip markdown.
