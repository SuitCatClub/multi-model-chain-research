## Pass 1: Opus

### Changes Made
- **Fixed `_respect_crawl_delay` first-request sleep bug (line ~102-106)**: When a host had never been fetched before (`last_fetch is None`), the old code set `remaining = crawl_delay`, sleeping the full crawl delay even on the very first request. Crawl delay is meant to space *consecutive* requests — there's nothing to space from on the first one. Changed to only compute remaining time when `last_fetch is not None`; first request now proceeds immediately and records its timestamp for future spacing.

### Deliberately Left Alone
- **`_respect_crawl_delay` TOCTOU race between lock acquisitions**: The function reads under lock, releases, sleeps, then re-acquires to write. Two threads could both read stale state and both proceed. This is benign for a single-threaded CLI tool, and the lock is clearly forward-looking infrastructure. The race's worst case is two requests closer together than intended — not data corruption. Fixing it properly (holding the lock across the sleep, or using a per-host lock) adds complexity with no practical benefit today.
- **JSON detection heuristic in `_fetch_inner` (`stripped.startswith("{")`)**: This could theoretically misidentify non-JSON responses. In practice, HTML starts with `<!DOCTYPE` or `<`, and the heuristic only triggers after `_fetch_httpx` returns text that wasn't already caught by content-type sniffing. The risk is near-zero and the pattern is standard.
- **`_try_huggingface` misroutes single-segment dataset paths**: A URL like `huggingface.co/datasets/some-dataset` (no org prefix) falls through to the model API branch. The try/except catches the resulting 404 and returns None, so the tool still works — it just doesn't get the API shortcut. Not worth adding complexity for a rare edge case.
- **`base64` import inside `_try_github`**: Non-standard placement but acceptable since it's conditional code in an exception-guarded block. Moving it to the top would import it unconditionally for a rarely-used path.
- **Non-SSL `RequestError` suggests `--no-verify`**: When a non-SSL `RequestError` occurs and Playwright isn't available, the error message says "Try --no-verify or install playwright." The `--no-verify` suggestion is misleading for DNS/timeout errors, but the message is still actionable (install playwright). Not worth branching error messages for this.
- **Playwright fallback only on 403/429/503**: Other 5xx codes (500, 502) raise immediately. This seems intentional — those codes suggest server-side failures where JS rendering won't help, vs. 403/429/503 which often indicate bot detection or rate limiting.

### Uncertain
- **No explicit timeout on robots.txt fetch**: `_robots_policy` uses the same `client` (and thus the same timeout) as the main fetch. If robots.txt is slow, the user waits up to 2× their configured timeout (once for robots.txt, once for the page). This might surprise users but isn't clearly wrong — you could argue robots.txt *should* share the timeout budget, but that would require plumbing a separate timeout or subtracting elapsed time.
- **`_try_reddit` — bare `data[0]["data"]["children"][0]["data"]` access**: This chain of indexing is fragile if Reddit changes their JSON shape. It's guarded by `except Exception: return None` so it won't crash, but it fails silently. I didn't act because silent fallback to HTML scraping is actually the right behavior here — but it felt worth flagging in case a future reviewer wants to add structured logging for API shortcut failures.
- **httpx proxy auto-detection**: httpx reads `HTTP_PROXY`/`HTTPS_PROXY` from environment automatically, and Playwright gets explicit passthrough (line 270-272). I *think* this is complete for corporate proxy environments, but I haven't verified whether httpx also respects `NO_PROXY` correctly. Didn't act because it's outside the scope of a code review — it's an httpx behavior question.

## Pass 2: GPT-5
### Changes Made
- Fixed `trafilatura.extract(..., output_format=...)` for `--format text` by using `txt` instead of the invalid `text` value, which was raising `AttributeError` and breaking plain-text fetches whenever Trafilatura was installed.
- Stopped JSON responses requested with `--format html` from being wrapped in Markdown fences; HTML mode now returns the raw JSON payload instead of Markdown syntax.
- Applied the user timeout as an overall fetch budget across `robots.txt`, tier-1 `httpx`, SSL retry, and Playwright fallback by threading a deadline through per-request timeouts.
- Made crawl-delay scheduling atomic by reserving the next allowed fetch slot under the lock, eliminating the race where two concurrent requests to a new host could both skip the initial delay window.

### Deliberately Left Alone
- **GitHub blob URLs with branch names containing slashes**: the current `blob/<ref>/<path>` parsing is ambiguous without probing candidate refs against the API. It is real, but fixing it cleanly would add a noticeably larger branch/path resolution routine than this pass warranted.
- **Reddit shortcut's brittle JSON indexing**: it still fails closed to `None` and falls back to normal scraping, which is the safest outcome for upstream schema drift.

### Disagreements with Pass 1
- **`_respect_crawl_delay` race**: I changed this. The file is importable as a library (`fetch()` is not CLI-only), so concurrent callers are plausible. The previous two-lock flow could let two first-time requests to the same host both bypass the delay window entirely.
- **robots.txt timeout behavior**: I changed this. Sharing the full timeout independently across `robots.txt` and the page fetch meant `--timeout 5` could effectively take ~10s before fallback logic, which is a real contract mismatch for callers.

### Uncertain
- **robots timeout failure policy**: `_robots_policy` still treats timeout/unreachable robots.txt as allowed. That is consistent with the existing fail-open posture, but some environments may prefer fail-closed compliance.
- **Playwright `wait_until="networkidle"`**: this is still potentially fragile on pages with long-lived connections. I left it alone because changing readiness semantics would need broader behavioral testing.


## Pass 3: Sonnet -- FINAL

### Changes Made
- **`html_lib.unescape` missing on `<title>` content (line 222)**: The title regex match was used verbatim in the YAML front-matter without HTML-unescaping. Pages with titles like `Tom &amp; Jerry` or `O&#39;Reilly` write raw entities into the `title:` field. Added `html_lib.unescape()` around the stripped match -- `html_lib` was already imported and used in the tag-stripping fallback path, so this is zero-cost.
- **`_fetch_playwright` crashes with `TypeError` when `timeout` is `None` (line 280/294)**: The annotation said `float` but the function is called at line 399 with `_remaining_timeout(deadline)`, which returns `None` when `deadline=None`. `_fetch_inner` has `deadline: float | None = None` as its default, making it a valid library-callable path. `int(None * 1000)` raises `TypeError` instead of a clean `FetchPageError`. Fixed: updated annotation to `float | None` and guarded with `pw_timeout_ms = max(1, int(timeout * 1000)) if timeout is not None else 30_000`. The 30 s fallback matches the CLI default.

### Deliberately Left Alone
- **`_try_api_shortcuts` bypasses per-request deadline tracking**: The three shortcut helpers each make HTTP calls using the client baseline timeout (full original `timeout` int), not remaining deadline. In practice each shortcut makes 1-2 fast API calls. Fixing it properly requires plumbing `request_timeout` through all three helper signatures -- a refactor larger than this pass warrants. Flagged below.
- **`_respect_crawl_delay` does not cap sleep to remaining budget**: If a site declares `Crawl-delay: 60` and the user sets `--timeout 10`, the function sleeps 60 s then `_remaining_timeout` raises `FetchPageError("Timed out")`. Technically correct but the error message is misleading; the reservation slot is also written before the timeout fires (see Uncertain). Correcting it needs `deadline` threaded into `_respect_crawl_delay`. Left alone; flagged.
- **API shortcuts return markdown regardless of `--format text`**: `_try_reddit`, `_try_github`, `_try_huggingface` all assemble markdown-formatted strings. When `fmt == "text"` the caller still gets headings, bold, and blockquotes. Needs a broader redesign; left alone.
- **`--delay` counts against the timeout budget**: `deadline` is set before `time.sleep(delay)` in `fetch()`, so `--delay 5 --timeout 10` leaves only 5 s for network I/O. Appears intentional.
- **GitHub blob URLs with slash-containing branch names**: acknowledged and left alone by GPT-5. Agreed.
- **Playwright `wait_until="networkidle"`**: acknowledged by GPT-5. Agreed.

### Disagreements with Prior Passes
- No substantive disagreements. Both prior passes made correct calls.

### Uncertain / Flagged for Human Review
- **`_respect_crawl_delay` poisons the next request slot on timeout**: The function atomically writes `next_allowed = max(now, next_allowed) + crawl_delay` before sleeping. If a subsequent `_remaining_timeout` call raises because we slept past the deadline, the next caller to this host inherits an inflated `next_allowed` and waits unnecessarily. Low impact for a CLI tool; meaningful for library callers doing retry loops.
- **`_try_api_shortcuts` HTTP calls are not deadline-bounded**: Each helper can consume up to the full `timeout` per request. In the worst case all three helpers fire before falling through -- you could block up to 3x `timeout` before the deadline mechanism in `_fetch_httpx`/`_fetch_playwright` can fire. A human should decide whether to plumb `request_timeout` into the shortcuts.
- **`fmt == "text"` with API shortcuts produces markdown, not plain text**: Worth a product decision -- is it acceptable that `--format text` outputs markdown syntax when a shortcut fires? If not, the helpers need a `fmt` parameter.
- **`_robots_policy` fail-open swallows `httpx.TimeoutException`**: `httpx.TimeoutException` is a subclass of `Exception` and is caught, returning `(True, None)` -- assume allowed, no crawl delay. A timeout fetching robots.txt silently grants access AND consumes budget. Consistent with existing fail-open posture; a human should confirm this is intentional in combination with GPT-5's deadline budget work.

### Summary
The code is in good shape after three passes -- the serious logic bugs (first-request crawl delay, trafilatura format string, robots timeout budget, crawl delay race) are all fixed. The two changes in this pass address a silent data quality issue (HTML entities written literally into YAML front-matter titles) and a `TypeError` crash path reachable by library callers bypassing the CLI entry point. **The most important thing for a human to review is the deadline budget gap in `_try_api_shortcuts`: those HTTP calls are unbounded by the deadline, and in a library context with slow API upstreams this is a silent contract violation -- the effective wall-clock block can reach 3x the configured timeout before the deadline mechanism fires.**
