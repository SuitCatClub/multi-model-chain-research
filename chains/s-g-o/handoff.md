## Pass 1: Sonnet

### Changes Made

- **SSL auto-retry error message** (`_fetch_inner`, `except httpx.RequestError`): Added `ssl_retried` boolean flag. When the SSL auto-retry has already been attempted with `verify=False` and also failed, the "No fallback available" error no longer suggests `--no-verify` as a solution — that was already tried internally. The user would see that hint, try it, and get the same failure. Fix: `hint = "Install playwright as a fallback." if ssl_retried else "Try --no-verify or install playwright."`.

- **HTTP 403/429/503 without Playwright — terse error** (`_fetch_inner`, `except httpx.HTTPStatusError`): The original `else` branch emitted a bare `"HTTP {status} from {url}"` for *all* non-2xx statuses including 403/429/503 when Playwright wasn't installed. Those three codes are specifically anti-bot/rate-limit signals where Playwright would help. Split into `elif status in (403, 429, 503)` with a Playwright hint vs the generic catch-all, so users with those codes get actionable advice.

---

### Deliberately Left Alone

- **`_respect_crawl_delay` sleeps on first fetch**: When `last_fetch is None` (first visit to a host), `remaining = crawl_delay` and we sleep the full delay before even the first request. This is more conservative than the typical crawl-delay interpretation (which means *between* requests), but it's a deliberate policy choice for a tool emphasising respectful scraping. Not a bug.

- **`_respect_crawl_delay` timestamp recorded before the fetch, not after**: The lock update (`_LAST_FETCH_BY_HOST[host] = time.monotonic()`) happens after the sleep but before the actual HTTP call. This means subsequent delay calculations count time from the *start* of the previous fetch, not its end — making the effective gap shorter than `crawl_delay` when fetches are slow. Left alone: the robots.txt spec is ambiguous here, and changing it would make the tool stricter, which is a policy decision above this review's scope.

- **`_respect_crawl_delay` TOCTOU between read/sleep/write**: The delay is computed inside one lock acquisition, then `time.sleep()` runs outside the lock, then we acquire again to write. Two concurrent callers could both read the same `last_fetch` and both decide to sleep. Left alone: this is a CLI tool — concurrent callers are not the intended use case, and the worst case is redundant sleeping (still correct).

- **`_build_client` has no explicit proxy configuration**: httpx defaults `trust_env=True`, which causes it to honour `HTTP_PROXY`/`HTTPS_PROXY`/`NO_PROXY` environment variables automatically. No explicit `proxies=` argument is needed. This is correct behaviour for a corporate proxy tool.

- **`_try_github` netloc check uses tuple instead of `_host_matches`**: The `_host_matches` helper exists for subdomain-aware matching, but `_try_github` uses `parsed.netloc not in ("github.com", "www.github.com")`. Using `_host_matches` here would accidentally match `gist.github.com`, `api.github.com`, `raw.githubusercontent.com`, etc. — all of which have different API shapes. The tight tuple is intentional.

- **`raise FetchPageError("All fetch strategies failed.")` at the bottom of `_fetch_inner`**: This line is effectively unreachable given current logic. If Playwright is available when we reach it, Playwright either sets `html` or raises `FetchPageError` itself; if Playwright is not available we raise earlier. Left as defensive dead code — harmless, and it protects against future logic changes.

- **`rp.set_url(robots_url)` in `_robots_policy`**: `set_url()` is called but `rp.read()` is never used (we fetch manually with the httpx client and call `rp.parse()` directly). The `set_url` call is a no-op. Left alone as a style-only change; removing it risks confusing future readers who may not know Python's `RobotFileParser` well.

- **JSON response wrapped in markdown fences for `--format html`**: When the server returns JSON and `fmt == "html"`, the content becomes ` ```json\n...\n``` ` (a markdown code block). `_format_output` for HTML just returns `content` unchanged, so the user gets markdown in their "HTML" output. This is an inconsistency, but `--format html` + unexpected JSON endpoint is an extreme edge case; I didn't want to add special-casing for something this unlikely to matter.

---

### Uncertain

- **`_try_github` misses `raw.githubusercontent.com`**: Raw file URLs (`raw.githubusercontent.com/owner/repo/branch/path`) bypass `_try_github` entirely and go through httpx → `_extract_content` as HTML, which will produce garbage. Whether this is in scope for the tool's GitHub shortcut is unclear — it's a missing feature, not a break in existing paths.

- **`_try_huggingface` silent wrong-API call for `huggingface.co/datasets/owner`**: A URL with only an org path under `/datasets/` (no dataset name) falls through to `elif len(parts) >= 2` and calls `api/models/datasets/<owner>` — clearly wrong. It fails silently and falls back to the regular fetch, so the behaviour is correct in terms of outcome, but the wrong-API round-trip wastes a request. I didn't act because the call fails gracefully and I wasn't certain about the HuggingFace API contract for this case.

- **HTTP 401 and 407 not in the Playwright fallback set**: In a corporate proxy environment, 407 (Proxy Auth Required) is a plausible response. Playwright with a proxy configured might or might not bypass it (depends on whether credentials are embedded in the proxy URL). I'm unsure whether adding 407 to the fallback list would be correct or harmful, so I left it.

- **`_try_reddit` always sleeps crawl_delay before API calls**: `_respect_crawl_delay` is called before API shortcuts are attempted. For Reddit/GitHub/HuggingFace API calls, a crawl-delay from `robots.txt` that was meant for HTML page fetches is probably not intended to apply. This felt like a design question rather than a bug, so I left it.

## Pass 2: GPT-5
### Changes Made
- **Stopped wrapping JSON in markdown for `--format html`**: added `_render_json_content()` so JSON payloads stay raw for `html`/`text` output and are fenced only for markdown. This preserves the output contract for `--format html` instead of returning markdown disguised as HTML.
- **Made `httpx.RequestError` hints match the failure mode**: split SSL-looking request errors from generic network/proxy failures so the CLI no longer suggests `--no-verify` for non-SSL problems like DNS/connectivity issues.
- **Prevented incorrect Hugging Face dataset API probes**: normalized path parts and return early for incomplete `/datasets/<owner>` URLs, avoiding a bogus `api/models/datasets/<owner>` request before normal fallback handling.

### Deliberately Left Alone
- **`_respect_crawl_delay` sleeping before the first fetch**: I agree this is a policy choice toward conservative scraping, not a correctness bug.
- **`_respect_crawl_delay` timestamping before the request finishes**: still arguable policy/spec interpretation; changing it would intentionally tighten behavior.
- **Pre-fetch robots checks applying before API shortcuts**: slightly debatable for API-backed shortcuts, but it is internally consistent and not clearly wrong.
- **Playwright proxy wiring**: I did not change proxy parsing because the current environment assumption is `trust_env`/proxy URL driven and I did not have a concrete failing case to justify a deeper rewrite.

### Disagreements with Pass 1
- **JSON under `--format html`**: I changed this despite Pass 1 leaving it alone. Even if uncommon, returning markdown fences for `html` is a broken format contract that can confuse downstream tooling.
- **Hugging Face `/datasets/<owner>` handling**: Pass 1 marked this uncertain; I think the early return is low-risk and clearly better than making a known-wrong API call.

### Uncertain
- **`raw.githubusercontent.com` URLs**: still feels like a genuine gap in the GitHub shortcut story, but it is a feature addition rather than a focused bug fix.
- **Whether 401/407 should trigger Playwright fallback messaging**: plausible in proxy-heavy environments, but I was not confident the browser path is meaningfully better there.

## Pass 3: Opus — FINAL
### Changes Made
- **`_robots_policy` post-parse logic moved inside try/except**: Lines 94–97 (`rp.crawl_delay()`, `rp.can_fetch()`, `float(crawl_delay)`) were outside the try/except that only covered the HTTP fetch and `rp.parse()`. If a malformed robots.txt left the parser in a corrupt state, or a future Python version changed `crawl_delay()` return types, the resulting exception would propagate as a raw traceback — bypassing `FetchPageError` handling in `main()` and crashing the CLI. Moved them inside the existing try/except so any failure defaults to "allowed, no crawl-delay", consistent with the function's existing fail-open contract.
- **Added `noscript` to markdownify's strip list**: The regex fallback path (line 247) already strips `<noscript>` content, but the markdownify path only stripped `script` and `style`. Noscript blocks contain fallback content (e.g., "Enable JavaScript to view this page") that degrades output quality. Now both extraction paths are consistent.

### Deliberately Left Alone
- **`_respect_crawl_delay` sleeping on first fetch / timestamp-before-fetch / TOCTOU**: Agree with both prior passes. All three are defensible policy choices for a single-caller CLI tool with a conservative posture.
- **`--delay` defaulting to 1.0s, stacking with crawl-delay**: The user always waits `--delay + crawl_delay` seconds. This is intentional for a tool branded as "respectful scraping" — the two delays serve different purposes (user-side rate-limit vs. server-requested crawl-delay). Documenting this interaction would be nice but isn't a code fix.
- **JSON heuristic (`startswith("{")`) can false-positive on non-JSON text responses**: If a `text/plain` or `text/html` response body happens to start with `{` or `[`, it's treated as JSON. For `--format html`/`text`, `_render_json_content` returns the content unchanged (no harm). For `--format markdown`, it wraps in ` ```json ` fences (wrong but cosmetic). The alternative — parsing to validate — adds latency and complexity for an extremely unlikely edge case.
- **`_try_reddit` drops query parameters (e.g., `?sort=new`) when building `.json` URL**: The clean_path construction strips query/fragment intentionally to avoid malformed URLs. Reddit's JSON API may support some query params, but re-adding them risks breaking the URL structure. Feature gap, not a bug.
- **`except Exception` blanket catches in all API shortcuts**: Intentional — these are best-effort shortcuts where any failure should silently fall through to the normal fetch path. A GITHUB_TOKEN auth failure (401) silently falling back to HTML scraping could be surprising, but is strictly better than crashing.
- **Redundant `urlparse(url)` calls across `_robots_policy`, `_respect_crawl_delay`, and `_fetch_inner`**: Wasteful but harmless for a CLI making 1-3 HTTP calls. Extracting a shared `parsed` would add parameter threading for negligible gain.
- **`rp.set_url(robots_url)` no-op**: Agree with Sonnet — removing it is a style-only change that could confuse readers unfamiliar with `RobotFileParser`.

### Disagreements with Prior Passes
- **None.** Both prior passes made sound changes. GPT-5's override of Sonnet on the JSON/HTML format contract was the right call — a format flag should mean what it says. GPT-5's HuggingFace early-return was also clearly correct.

### Uncertain / Flagged for Human Review
- **`_try_github` file blob URLs break for branch names containing `/`**: URL `github.com/o/r/blob/feature/fix/file.py` splits into parts where `parts[3]` = `"feature"` and `file_path` = `"fix/file.py"` — the API call uses `ref=feature` which is wrong (the branch is `feature/fix`). This is a known-hard problem: you can't distinguish branch segments from file path segments without a GitHub API call to list refs. Both reviewers missed it. I didn't fix it because the only correct solution (probing the refs API) adds latency and complexity disproportionate to the use case. If this matters, the fix is: call `GET /repos/{owner}/{repo}/git/matching-refs/heads/` and find the longest prefix of `parts[3:]` that matches a ref.
- **HTTP 500/502/504 never trigger Playwright fallback**: Only 403/429/503 are in the fallback set. A 502 (Bad Gateway) or 504 (Gateway Timeout) from a corporate proxy is plausible and might be transient or proxy-specific — a direct browser connection could succeed. I didn't add them because the failure mode (clear error message) is acceptable, and broadening the set risks masking server errors with slow Playwright attempts.
- **`_respect_crawl_delay` records a timestamp even when the subsequent fetch fails**: If httpx fails and Playwright also fails, the host timestamp is still polluted. A retry of the same host in the same process (unusual for a CLI) would unnecessarily wait. Not worth fixing for the intended use case, but worth knowing.
- **`_format_output` YAML front matter could be broken by content containing `---` on its own line**: Downstream tools that parse YAML front matter (Jekyll, Hugo, Pandoc) would see a premature end-of-front-matter. No easy generic fix — would need to scan content and escape, or use a different delimiter.

### Summary
The code is in good shape after three passes. The two substantive fixes from this pass (robots.txt exception safety and noscript stripping consistency) are low-risk defensive improvements. The most important item for human review is the GitHub blob URL branch-name parsing — it's a real bug for `/`-containing branches, but the fix requires an architectural decision about whether to add an extra API call.
