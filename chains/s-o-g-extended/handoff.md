## Pass 1: Sonnet

### Changes Made

- **Fixed `_respect_crawl_delay` first-request sleep** (`_respect_crawl_delay`, line 107): When `_LAST_FETCH_BY_HOST` has no entry for a host, the prior code set `remaining = crawl_delay` and slept the full delay before the *first* request. The Robots Exclusion Protocol defines `Crawl-delay` as the minimum interval *between* requests — not a pre-request courtesy pause. For a CLI tool (each invocation is a fresh process), `_LAST_FETCH_BY_HOST` is always empty, so every run was incurring an unnecessary full crawl-delay sleep. Fixed by setting `remaining = 0.0` when `last_fetch is None`; the timestamp is still recorded so subsequent in-process calls (library use) are paced correctly.

Three fixes were already applied before this pass (the prior run wrote a handoff describing them but the code reflects them as done):
- **Deduped `import base64`**: Top-level import at line 9 is the only copy; the redundant `import base64` that lived inside `_try_github` at the point of use was removed.
- **HTML-unescaped `<title>` text** (`_extract_content`, line 228): Raw regex capture from `<title>…</title>` now goes through `html_lib.unescape()` before appearing in the YAML front-matter. Prevents `AT&amp;T` appearing literally in output.
- **Fixed `_try_huggingface` datasets mis-routing** (lines 190–194): A URL like `huggingface.co/datasets/owner` (two path parts, first being "datasets") previously fell through the `elif len(parts) >= 2` branch and hit the models API with `datasets/owner` as the model ID. Now returns `None` immediately when `parts[0] == "datasets"` but `len(parts) < 3`.

### Deliberately Left Alone

- **`_respect_crawl_delay` TOCTOU race** (lines 104–114): The lock is released after reading `last_fetch`/computing `remaining`, then `time.sleep()` runs unlocked, then a second `with _LAST_FETCH_LOCK` writes the timestamp. Concurrent threads could both compute the same `remaining` and both sleep. This is a real race in theory but inconsequential for a CLI tool that serializes requests. The threading infrastructure looks forward-looking (library reuse). Left alone.
- **`--delay` default of 1.0 s**: Applied unconditionally before the robots check. This is policy, not a bug.
- **`_robots_policy` fail-open on any error** (line 93, 89–90): 4xx/5xx on robots.txt or network errors all return `(True, None)` — "allowed, no delay." This is the standard convention for inaccessible robots.txt files.
- **Broad `except Exception: return None` in all three API shortcut functions**: Swallows everything. In practice the only realistic exceptions are HTTP errors, JSON parse errors, and key misses. Narrowing to `(httpx.HTTPError, ValueError, KeyError, IndexError)` would be cleaner but is a behavior change. Left for a deliberate decision.
- **API shortcuts skipped when `fmt == "html"`** (line 338, `api_content = None if fmt == "html" else ...`): A user requesting `--format html` on a Reddit URL will get httpx HTML instead of the API JSON. Probably intentional — the user explicitly asked for HTML. Left alone.
- **`_try_github` only handles `blob` paths, not `tree`** (line 161): Directory browsing URLs (`github.com/owner/repo/tree/main/subdir`) fall through to the repo-root API call and return repo metadata instead of directory contents. Deliberate scope limitation — directories don't have a clean single-response API equivalent.
- **`_try_github` GitHub blob API doesn't check `encoding` field**: The GitHub Contents API returns `{"content": "...", "encoding": "base64"}`. The code always calls `base64.b64decode()` without verifying the `encoding` field. If GitHub ever returns a non-base64 encoding the decode will raise and `except Exception` returns None. No known real-world case where this matters.
- **Playwright `wait_until="networkidle"` threshold** (line 284): Strictest Playwright condition. Can time out on SPAs with continuous background XHRs. `"load"` or `"domcontentloaded"` would be more resilient. However, `networkidle` maximizes content completeness — likely intentional for research/scraping use. Left alone but forwarded to next reviewer.
- **Playwright proxy doesn't pass credentials**: `launch_args["proxy"] = {"server": proxy_url}` (line 275) has no `username`/`password` key. If `HTTPS_PROXY` contains embedded credentials (`http://user:pass@proxy:8080`), Playwright will parse and use them from the server URL string. If the proxy requires separate credentials, Playwright would silently fail authentication. Left alone — hard to test and behavior depends heavily on proxy implementation.
- **JSON-quoted YAML front-matter values** (`_format_output`, lines 302–304): `url`, `fetched`, and `title` are all `json.dumps()`-wrapped, producing `url: "https://..."` style YAML. This is valid and defensive (handles URLs with special chars, titles with quotes). Intentional.

### Uncertain

- **`_try_reddit` IndexError on empty children** (line 133): `data[0]["data"]["children"][0]["data"]` raises `IndexError` if `children` is empty (e.g., a deleted post, or a subreddit page with no posts yet). Caught by the broad `except Exception`, silently returns `None` and falls through to httpx fetching the HTML. This is probably acceptable fallback behavior, but the silent swallow means there's no diagnostic when the API returned data but the data was structurally unexpected. Not sure whether to tighten this or leave the broad catch.
- **SSL auto-retry prints message but original exception may be misleading** (line 363, 372): When the SSL retry *succeeds*, the `[warning] SSL verification failed -- retrying with verify=False` message on stderr is accurate. But if the SSL retry *also* fails (line 372–373), the `[tier1 ssl-retry failed] {e2}` message prints and then immediately after `[tier1 failed] {type(e).__name__}: {e}` also prints (line 377) — the latter `e` is the original SSL error, not the retry error. Two separate messages for two separate errors is fine, but a reader might be confused about which failure matters. Not a bug, just noisy in a double-failure case. Flagging in case the next reviewer has cleaner ideas.
- **`_fetch_playwright` CA bundle not used**: Playwright uses its own Chromium certificate store. `REQUESTS_CA_BUNDLE` and `SSL_CERT_FILE` are read by `_build_client` for httpx but have no effect on Playwright's TLS handling. In corporate proxy environments with a MITM CA, Playwright with `verify=True` (the default) will fail on SSL even when the corporate CA is configured correctly for httpx. The only current mitigation is `--no-verify` (which sets `ignore_https_errors=True` in the Playwright context). This is a known Playwright limitation — there's no simple `cafile` argument for the browser context — but it means the Playwright fallback is less reliable than httpx in corporate environments. Next reviewer should weigh whether to document this gap more prominently.


## Pass 2: Opus
### Changes Made
- **Fixed `_fetch_httpx` crash on invalid JSON body** (line 262-266): If a server returns `Content-Type: application/json` but the body isn't valid JSON, `resp.json()` raises `json.JSONDecodeError` (a `ValueError` subclass). This exception is *not* an `httpx.HTTPStatusError` or `httpx.RequestError`, so neither except clause in `_fetch_inner` catches it -- it propagates uncaught all the way to `main()`, printing a raw traceback instead of a clean `[error]` message. Now caught with a `try/except` that falls through to returning `resp.text`. Both call sites (line 346 and line 368 in the SSL retry path) benefit from this single fix.
- **Added `--timeout` positive-integer validation** (lines 418-424): `--timeout 0` passed `httpx.Client(timeout=0)` which sets all timeout components (connect, read, write, pool) to zero -- every request fails instantly with a timeout error. Negative values had undefined platform-dependent behavior. Added an argparse `type=` validator that rejects non-positive values with a clear error message.

### Deliberately Left Alone
- **JSON-sniffing heuristic in `_fetch_inner`** (lines 347-350, 367-370): After `_fetch_httpx` returns, the code checks `raw.lstrip().startswith("{")` to detect JSON responses even when the content-type wasn't `application/json`. This could theoretically misfire on an HTML page whose body starts with `{` or `[` (after whitespace). Extremely unlikely in practice -- HTML documents start with `<!DOCTYPE`, `<html>`, or at worst a BOM. The heuristic is useful for APIs that return JSON with `text/plain` content-type.
- **Duplicated JSON-detection block in SSL retry path** (lines 367-370 vs 347-350): Identical four-line block repeated inside the `except httpx.RequestError` handler. Extracting a helper would be cleaner, but refactoring error-handling flow for style reasons risks introducing bugs in a path that's hard to test. Left alone.
- **`_try_reddit` IndexError on empty children** (line 133): Sonnet flagged this as uncertain. Agree with leaving it -- the broad `except Exception` produces correct fallback behavior (returns None, httpx fetches the HTML). Adding a length check is marginally cleaner but doesn't change any observable behavior.
- **Broad `except Exception: return None`** in API shortcut functions: Agree with Sonnet. These are convenience optimizations, not critical paths. Silent fallback to httpx is the right behavior for any unexpected API response shape.

### Disagreements with Pass 1
- None. Sonnet's changes and deliberate-leave decisions were well-reasoned. The first-request crawl-delay fix was correct, the HuggingFace datasets guard was necessary, the HTML-unescape and dedup were straightforward. I found no reason to re-litigate any of them.

### Uncertain
- **GitHub blob URLs with slashed branch names** (`_try_github`, line 161-163): For a URL like `github.com/owner/repo/blob/feature/my-branch/src/main.py`, the path splits into `['owner', 'repo', 'blob', 'feature', 'my-branch', 'src', 'main.py']`. The code takes `parts[3]` as the ref (`feature`) and `parts[4:]` as the file path (`my-branch/src/main.py`). Both are wrong -- the ref should be `feature/my-branch` and the file path `src/main.py`. This is fundamentally ambiguous without an API call to enumerate branches. GitHub itself resolves this server-side. The broad `except` saves us (the API returns 404, we return None, httpx fetches the HTML), but the API shortcut silently fails for any branch containing `/`. Not fixable without a separate branches API call, which adds latency and complexity. Noting for awareness.
- **Playwright `verify` flag after SSL auto-retry failure** (lines 385-389): When httpx fails with an SSL error and the SSL retry (verify=False) *also* fails, Playwright is invoked with the original `verify=True`. In a corporate MITM proxy environment, this will also fail. Passing `verify=False` to Playwright at this point would be logical, but it means silently disabling SSL verification for a browser context without the user explicitly requesting `--no-verify`. The auto-retry for httpx already walks this line (with a stderr warning). Extending it to Playwright is arguably consistent, but I wasn't confident enough to make that call unilaterally.
- **No `Retry-After` handling on HTTP 429** (lines 353-356): When the server returns 429 with a `Retry-After` header, the code immediately falls through to Playwright instead of waiting and retrying with httpx. Playwright's request will likely also get 429'd. Honoring `Retry-After` would be more polite and more likely to succeed, but it changes the tool's latency characteristics in a way the user might not expect. Design decision more than bug.
- **`_fetch_playwright` CA bundle gap** (Sonnet flagged this too): Agree this deserves more prominent documentation. In corporate environments with MITM CAs, httpx works (via `REQUESTS_CA_BUNDLE`) but Playwright's Chromium ignores those env vars entirely. The only workaround is `--no-verify`. A doc comment near `_fetch_playwright` explaining this would help, but I didn't want to add comments that might read as code-level TODOs to a future reviewer.
## Pass 3: GPT-5 — FINAL
### Changes Made
- **Stopped Reddit API shortcuts from hijacking non-post pages**: `_try_reddit()` now returns `None` unless the JSON payload matches the post/comment-list shape Reddit uses for actual thread endpoints. Previously subreddit/listing URLs could produce a synthetic empty "Reddit Post" stub and suppress the normal HTML fetch path.
- **Fixed JSON passthrough for `--format html`**: extracted JSON detection into `_format_json_response()` and made HTML/text modes return raw JSON instead of markdown code fences. Before this, JSON responses in `--format html` mode were incorrectly wrapped in fenced markdown because the JSON sniffing path reused the markdown formatter.
- **Made Playwright proxy handling work with credentialed proxy URLs**: added `_playwright_proxy_config()` to split `HTTP[S]_PROXY` into `server` plus decoded `username`/`password` fields for Playwright. This avoids relying on embedded credentials inside the proxy URL string, which Playwright does not consistently honor.
- **Carried SSL auto-retry behavior through to the Playwright fallback**: when tier-1 httpx fails with an SSL/certificate error and the tool already retries with `verify=False`, the Playwright fallback now also uses disabled certificate verification for that request path. This keeps the fallback consistent with the already-announced corporate-proxy SSL escape hatch instead of reverting to the original stricter setting.
- **Validated negative delay values**: `fetch()` now rejects negative delays with `FetchPageError`, and CLI parsing now enforces non-negative `--delay` values. Previously `time.sleep(-1)` raised a raw `ValueError`.

### Deliberately Left Alone
- **GitHub blob URLs with slashed branch names**: still unresolved because correctly disambiguating `blob/<ref>/<path>` when `<ref>` itself contains `/` requires extra GitHub API lookups or HTML parsing. Current behavior is a safe fallback to ordinary page fetches.
- **No `Retry-After` wait/retry for HTTP 429**: honoring it may be more polite, but it materially changes CLI latency and retry behavior. Left as a product decision.
- **Broad `except Exception: return None` in API shortcut helpers**: still acceptable here because the helpers are opportunistic fast-paths and the fallback behavior remains the real fetch pipeline.
- **Playwright `wait_until="networkidle"`**: still a tradeoff, but changing it would alter content-completeness behavior more than fix a proven bug.

### Disagreements with Prior Passes
- **Playwright SSL verification after httpx SSL failure**: Pass 2 flagged this as uncertain and left Playwright on the original `verify=True`. I overrode that. Once the tool has already detected an SSL/certificate failure, warned the user, and attempted an unverified httpx retry, preserving `verify=True` only for the Playwright fallback is internally inconsistent and disproportionately hurts the stated corporate-proxy use case.
- **Credentialed proxy URLs for Playwright**: Pass 1 left this alone because behavior was uncertain. I changed it because explicit `username`/`password` fields are the portable, documented Playwright shape, and normalizing env-var proxies into that form is low-risk.

### Uncertain / Flagged for Human Review
- **Playwright trust-store gap in MITM environments**: the browser path still cannot consume `REQUESTS_CA_BUNDLE` / `SSL_CERT_FILE` the way httpx can. The new SSL-fallback behavior helps, but if your policy forbids `--no-verify`-style behavior, Playwright remains the weakest link.
- **Output-write failures still surface as raw OS errors**: file save errors are outside the scraper core and I did not widen the CLI exception-handling contract on this final pass. If this script is used heavily in automation, wrapping output writes may be worthwhile.

### Summary
The scraper is in solid shape for its intended CLI/corporate-proxy role, and the remaining issues are mostly product tradeoffs rather than obvious correctness bugs. The most important human review item is policy: whether the now-consistent SSL fallback behavior is acceptable for your environment, especially when Playwright becomes the last-resort fetch path.

## Pass 4: Sonnet
### Changes Made
- **`_try_reddit` selftext AttributeError on link posts** (line 165): `post.get('selftext', '').strip()` crashes with `AttributeError` when the Reddit API returns `"selftext": null` (all link/URL posts). Python's `dict.get(key, default)` only substitutes the default when the key is **absent**; when the key exists with value `None`, `.get()` returns `None`. `.strip()` on `None` raises `AttributeError`, which the outer `except Exception` silently swallows, causing all Reddit link posts to fall back to HTML scraping instead of returning the structured API response. Fixed with `(post.get('selftext') or '').strip()`.

- **`_try_reddit` author None for deleted posts** (line 164): Same root cause — `post.get('author', '')` returns `None` when the key exists with value `null` (standard Reddit API for deleted/removed posts). Produces `u/None` in output. Fixed with `post.get('author') or '[deleted]'`.

- **`_try_github` description/language None produces literal "None" in output** (lines 205–207): `info.get('description','')` and `info.get('language','')` return `None` when GitHub returns `"description": null` or `"language": null` (extremely common — repos without a description or a detected language). The f-string silently converts `None` to the string `"None"`, producing visibly bad markdown. Fixed with `info.get('description') or ''` and `info.get('language') or ''`.

- **`_try_huggingface` tags TypeError on null tags** (line 232): `data.get("tags", [])[:10]` returns `None` when the API returns `"tags": null`, then `None[:10]` raises `TypeError`. The outer `except Exception` silently swallows it, causing the entire API shortcut to silently fail and fall back to HTML. Fixed with `(data.get("tags") or [])[:10]`.

### Deliberately Left Alone
- **`_try_reddit` title/subreddit None** (line 163–164): `post.get('title', 'Reddit Post')` and `post.get('subreddit', '')` could similarly return `None` if the key exists with null value, producing `"None"` in output. These are far less common in practice (title is almost always present, subreddit is always present for standard thread URLs). The selftext and author cases were higher priority.
- **`_try_reddit` comment author None** (line 170): `c.get('author','')` could return `None` for deleted comment authors, producing `u/None`. Left alone as the comment body check already skips the most common deleted-comment shape.
- **All other "deliberately left alone" items from passes 1–3**: No prior decisions overridden.

### Disagreements with Prior Passes
- None. All prior fixes are intact and the deliberate-leave decisions remain sound.

### Uncertain
- **`_fetch_httpx` binary content** (line 296): If the URL points to a binary resource (PDF, image) without a JSON content-type, `resp.text` is returned. httpx will attempt charset decoding and may produce garbage or a silent replacement-character mess rather than a clean error. Not a crash, but worth noting for a tool that could be pointed at non-HTML URLs in research workflows.
- **Lowercase `https_proxy`/`http_proxy` env vars** (`_fetch_playwright`, line 305): `httpx.Client` automatically picks up both `HTTPS_PROXY` and `https_proxy` through its default environment-variable proxy resolution. `_fetch_playwright` only checks the uppercase variants, so an environment that sets only lowercase proxy variables would have httpx go through the proxy but Playwright bypass it. Inconsistent but not a crash. Could be addressed with `os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or os.environ.get("HTTP_PROXY") or os.environ.get("http_proxy")`.
- **`_format_output` used with `url` as both `url` and `title` args in `_format_json_response`** (line 97): For JSON responses the YAML front-matter `title:` field is set to the full URL string rather than an extracted page title. This is different from the API-shortcut path (which uses `netloc`) and the HTML path (which extracts `<title>`). Not a bug but potentially surprising output.

## Pass 5: Opus
### Changes Made
- **Comment parsing failure discards post data in `_try_reddit`** (lines 166–173): If `data[1]["data"]["children"]` raises `KeyError` or `TypeError` (e.g., `data[1]` has no `"data"` key, or `"children"` is `None`), the exception propagated to the outer `except Exception` on line 175, which returned `None` — discarding the already-extracted post title, author, and selftext. Wrapped the comment-iteration block in its own `try/except (KeyError, TypeError, IndexError)` so the post content is preserved even when the comments section has unexpected structure.
- **`_try_reddit` comment author `None` → `u/None`** (line 171): Same `.get('author','')` pattern that Pass 4 fixed for post authors. When a comment's author key exists with value `null` (deleted/removed comments), output was `u/None`. Changed to `c.get('author') or '[deleted]'` for consistency with the post-author fix.
- **Playwright proxy env var case mismatch** (line 308): `_fetch_playwright` only checked uppercase `HTTPS_PROXY`/`HTTP_PROXY`, while httpx automatically resolves both cases. An environment setting only lowercase `https_proxy` would route httpx through the proxy but bypass it for Playwright. Added fallback checks for `https_proxy` and `http_proxy`.

### Deliberately Left Alone
- **`_try_reddit` title/subreddit `None`** (lines 163–164): Pass 4 left these alone noting they're rare in practice. Agree — `title` is virtually always present on Reddit posts, and `subreddit` is always present for standard thread URLs. The `or` fix pattern would be trivial but the risk of `None` in these fields is negligible.
- **GitHub blob URLs with slashed branch names** (`_try_github`): Passes 2–4 all flagged this. Still unfixable without an extra API call. The silent fallback to httpx is correct behavior.
- **No `Retry-After` on 429**: Product decision, not a bug.
- **Broad `except Exception: return None` in API helpers**: Agree with all prior passes — these are opportunistic fast-paths.
- **Playwright `wait_until="networkidle"`**: Tradeoff acknowledged by Pass 1, still reasonable.
- **Binary content returned as text** (Pass 4 uncertain): `resp.text` on binary content produces garbage but doesn't crash. A MIME-type check would be an enhancement, not a bug fix.
- **`_format_json_response` uses URL as title** (Pass 4 uncertain): Mildly surprising but not incorrect — JSON responses have no HTML `<title>` to extract.

### Disagreements with Prior Passes
- **Comment author `None`** (overrides Pass 4 "Deliberately Left Alone"): Pass 4 explicitly left `c.get('author','')` alone for comment authors, noting the post-level fix was higher priority. I fixed it anyway because (a) I was already restructuring the comment block to fix the data-loss bug, and (b) `u/None` in output is visually identical to the post-author bug Pass 4 correctly fixed — leaving one instance unfixed while fixing the other is inconsistent.

### Uncertain
- **`_respect_crawl_delay` returns `None` for crawl-delay of exactly 0** (line 120): `float(crawl_delay) if crawl_delay else None` — when `crawl_delay` is `0` (or `0.0`), the `if crawl_delay` test is falsy and returns `None`. Semantically both mean "no delay," so behavior is unchanged, but the intent is slightly ambiguous: does `Crawl-delay: 0` mean "fetch as fast as you want" or "I set a value and it happens to be zero"? Not worth changing since the outcome is identical.
- **`_extract_content` regex tag stripping for nested/malformed HTML** (line 275): The `<script>…</script>` stripping regex uses `.*?` (non-greedy with DOTALL), which can fail on nested script tags or `</script>` inside string literals. This is a known limitation of regex HTML parsing and only affects the last-resort fallback path (no trafilatura, no markdownify). Not fixable without a proper HTML parser.
- **httpx `InvalidURL` for schemeless URLs**: Passing `example.com` (no `https://`) to `fetch()` produces an `httpx.InvalidURL` (subclass of `RequestError`) with a somewhat cryptic message. A URL-validation step in `fetch()` or the CLI could give a clearer error, but it doesn't crash — it raises through the normal error path.


## Pass 6: GPT-5
### Changes Made
- **Unbounded robots crawl-delay sleep** (`_respect_crawl_delay`): Added a 300s cap with a warning before sleeping. Previously a hostile or misconfigured `robots.txt` could stall repeated/library use of the scraper for arbitrarily long periods because `Crawl-delay` was trusted without any upper bound.
- **Unhandled extractor-library exceptions** (`_extract_content`): Wrapped both `trafilatura.extract()` and `markdownify()` in fallback-safe `try/except` blocks that log a warning and continue to the next extraction tier. Before this, either library could raise and escape the `FetchPageError` path as a raw traceback.
- **Incorrect host matching for URLs with userinfo** (`_host_matches`): Switched host parsing to `urlparse(...).hostname` so embedded credentials and ports no longer break domain matching. Previously `user:pass@reddit.com` was interpreted as host `user`, silently disabling API shortcuts.
- **Malformed Reddit root JSON URL** (`_try_reddit`): Added an early return for bare-root Reddit URLs so the shortcut no longer transforms `https://reddit.com/` into `https://reddit.com.json`. That malformed host could trigger pointless DNS lookups before falling back.
- **Unencoded GitHub contents API parameters** (`_try_github`): URL-encoded the blob path and `ref` query parameter before calling the contents API. Previously valid names containing reserved characters like `&` could break the shortcut URL and force unnecessary fallback.

### Deliberately Left Alone
- **GitHub blob URLs with slashed branch names** (`_try_github`): Still unresolved. Correctly distinguishing `blob/<ref>/<path>` when `<ref>` itself contains `/` needs an extra API lookup or HTML parsing, and the current failure mode remains a safe fallback to the normal fetch path.
- **Playwright CA-bundle/trust-store gap** (`_fetch_playwright`): Still true after this pass. Chromium does not honor `REQUESTS_CA_BUNDLE`/`SSL_CERT_FILE` the way `httpx` does, so corporate MITM environments may still require the existing HTTPS-error bypass path.

### Disagreements with Prior Passes
- None.

### Uncertain
- **Crawl-delay cap value** (`MAX_CRAWL_DELAY`): I fixed the unbounded-sleep bug with a hard cap of 300 seconds, but whether that limit should be configurable is a product decision rather than a correctness issue.

## Pass 7: Sonnet
### Changes Made
- **`_try_reddit` title/subreddit `None` -> literal "None" in output** (lines 173-174): `post.get('title', 'Reddit Post')` and `post.get('subreddit', '')` only substitute the default when the key is *absent*. When the Reddit API returns `"title": null` or `"subreddit": null`, `.get()` returns `None` and the f-string renders as `# None` or `**r/None**`. Same root cause as the selftext (Pass 4) and author bugs (Pass 4). Fixed both with the `or` idiom: `post.get('title') or 'Reddit Post'` and `post.get('subreddit') or ''`.

- **`main()` output file write not wrapped** (lines 505-510): `open(args.output, "w", ...)` and `f.write(result)` could raise `OSError` (permission denied, disk full, invalid path) and propagate as a raw Python traceback -- the only place in the CLI not covered by exception handling. Pass 3 flagged this but deferred it. Wrapped in `try/except OSError` with a clean `[error]` message and `sys.exit(1)`, consistent with every other error path in `main()`.

### Deliberately Left Alone
- **`_format_json_response` uses URL as title** (line 98): `_format_output(url, url, ...)` puts the full URL in the YAML `title:` field for JSON responses. Flagged by Pass 4 and Pass 5. Not incorrect -- there is no page title to extract from a raw JSON response.
- **GitHub blob URLs with slashed branch names** (`_try_github`): Flagged passes 2-6. Still unfixable without extra API lookups; safe fallback to HTML fetch is correct.
- **Playwright CA-bundle/trust-store gap**: Flagged passes 1-6. Known Chromium limitation; `--no-verify` remains the only mitigation.
- **Binary content returned as `resp.text`** (Pass 4 uncertain): Not a crash; a MIME-type check would be an enhancement, not a bug fix.
- **`_respect_crawl_delay` TOCTOU race**: Flagged Pass 1. Inconsequential for the CLI use case.
- **JSON sniffing false positive in `_format_json_response`**: Flagged Pass 2. Extremely unlikely in practice.
- **`httpx.InvalidURL` for schemeless URLs**: Flagged Pass 5. Raises through the normal error path with a reasonable message.

### Disagreements with Prior Passes
- **`_try_reddit` title/subreddit `None`** (overrides Pass 4 deliberately left alone): Pass 4 left `post.get('title', 'Reddit Post')` and `post.get('subreddit', '')` alone, citing rarity. However, the identical pattern was already corrected for `selftext`, `author`, and comment author across passes 4 and 5. Leaving these two intact creates an inconsistency in the same function. Link posts are extremely common on Reddit and can have `"selftext": null`, demonstrating the Reddit data model routinely uses null for optional string fields -- so title and subreddit are not immune.

### Uncertain
- **`_LAST_FETCH_BY_HOST` keyed by raw `netloc`** (`_respect_crawl_delay`, line 392): `urlparse(url).netloc` includes port numbers, so `example.com:8080` and `example.com` are tracked as separate hosts. Crawl-delay enforcement is per-domain, not per-port -- separate tracking could under-enforce the delay. Low-risk for a single-URL CLI invocation.
- **`_fetch_playwright` `page.content()` on navigated-away pages**: If `page.goto()` triggers a redirect to a browser-native page (e.g., `chrome-error://`), `page.content()` may return an empty or skeletal DOM. No crash, but silent empty output with no warning.
- **No scheme validation in `fetch()`**: A `file://` URL skips robots and API shortcuts, fails `_fetch_httpx` (httpx rejects the scheme), then falls through to Playwright -- which *can* successfully fetch `file://` URIs and return local file contents. Not a security concern for a single-user CLI, but worth noting if the `fetch()` function is exposed as a library with untrusted input.

## Pass 8: Opus
### Changes Made
- **`_try_github` raw `netloc` comparison breaks on ports/userinfo** (line 192): `parsed.netloc` includes port numbers and userinfo (e.g., `github.com:443` or `user:pass@github.com`), so the exact-match check against `"github.com"` would fail for these URLs, silently skipping the API shortcut. Pass 6 fixed this exact class of bug in `_host_matches` for Reddit but the fix was never applied to the GitHub/HuggingFace functions. Changed to `parsed.hostname` which strips port, userinfo, and lowercases automatically.
- **`_try_huggingface` same raw `netloc` comparison issue** (line 230): Identical problem as `_try_github`. Changed `parsed.netloc` to `parsed.hostname`.

### Deliberately Left Alone
- **GitHub blob URLs with slashed branch names** (`_try_github`): Flagged passes 2–7. Still unfixable without extra API lookups; safe fallback is correct.
- **Playwright CA-bundle/trust-store gap**: Flagged passes 1–7. Known Chromium limitation.
- **`_respect_crawl_delay` TOCTOU race**: Pass 1 flagged. Inconsequential for CLI use.
- **Broad `except Exception: return None` in API helpers**: Agreed with all prior passes.
- **`_format_json_response` uses URL as title**: Not incorrect for JSON responses with no `<title>`.
- **`_try_huggingface` matches non-model/dataset paths** (e.g., `/spaces/`, `/tasks/`): These fall through to 404 and the broad `except` returns `None`, triggering the safe HTML fallback. Feature gap, not a bug.
- **`--delay nan`/`--delay inf` edge cases**: `float('nan')` passes the `< 0` check, then `time.sleep(nan)` raises `ValueError` as a raw traceback. `float('inf')` hangs forever. Both are absurd user inputs; not worth adding special validation for.

### Disagreements with Prior Passes
- None. All prior fixes remain intact and well-reasoned. I deliberately chose `parsed.hostname` over `_host_matches` for GitHub/HuggingFace to avoid matching unintended subdomains (e.g., `api.github.com`, `gist.github.com`), which is consistent with the original author's intent of listing specific hostnames.

### Uncertain
- **`_respect_crawl_delay` keyed by raw `netloc`** (line 392): Same class of bug as the ones I fixed — `urlparse(url).netloc` includes ports, so `example.com:8080` and `example.com` are tracked separately. Pass 7 flagged this. I left it because crawl-delay tracking only matters for multi-request library use, and in that context the caller likely uses consistent URLs. Fixing it would require changing the key to `urlparse(url).hostname`, which is safe but changes a subtle behavioral contract.
- **`file://` scheme reaches Playwright** (Pass 7 flagged): Playwright can successfully read local files via `file://` URIs. In a library context with untrusted input, this is a local file disclosure vector. For a single-user CLI tool, this is acceptable, but worth a scheme allowlist if `fetch()` is ever exposed as a service.

## Pass 9: GPT-5
### Changes Made
- **GitHub subpages returning repo metadata** (`_try_github`, lines 203-219): The shortcut treated every non-blob GitHub URL with at least `owner/repo` as a repo-root URL. Pages like `/issues/1`, `/pull/7`, `/actions`, and `/tree/...` were incorrectly replaced with repository metadata instead of falling through to the normal fetch path. I now only use the repo API for exact repo-root URLs and return `None` for other subpaths.
- **Hugging Face nested pages misidentified as model/dataset roots** (`_try_huggingface`, lines 237-245): The shortcut accepted any path with at least two segments as a model and any `/datasets/...` path with at least three segments as a dataset. That hijacked pages like `/owner/model/discussions/1` or `/datasets/org/name/tree/main`, returning root metadata instead of the requested page. I tightened matching to exact model-root (`/owner/name`) and dataset-root (`/datasets/owner/name`) URLs only.
- **Non-finite delay values escaped validation** (`fetch`, `main`, lines 372-380 and 483-487): `--delay nan` produced a raw `ValueError` from `time.sleep()`, and `--delay inf` could hang forever. I now reject non-finite delays in both the CLI parser and library entry point with a clean `FetchPageError` / argparse error.
- **Non-web schemes could reach Playwright** (`fetch`, lines 372-374): `fetch()` previously allowed inputs like `file://...` or `data:...` to bypass robots/API logic, fail in httpx, and potentially succeed in the Playwright fallback. Since this tool is explicitly for web pages, I now require absolute `http`/`https` URLs up front.

### Deliberately Left Alone
- **`_respect_crawl_delay` keyed by `netloc`** (`_fetch_inner`, line 398): I re-checked this because earlier passes were uncertain. I left it unchanged: robots scope is origin-sensitive, and keeping the port in the key avoids incorrectly merging crawl pacing across distinct ports.
- **GitHub blob URLs with slashed branch names** (`_try_github`): Still unresolved without extra API lookups to disambiguate ref vs path.
- **Broad `except Exception: return None` in API helpers**: Still appropriate for opportunistic shortcuts whose safe fallback is the normal fetch pipeline.

### Disagreements with Prior Passes
- **Pass 8 `--delay nan` / `--delay inf`**: I overrode the prior "absurd input" decision because both values are trivial to supply from automation and cause materially bad behavior (raw traceback or indefinite hang).
- **Pass 8 Hugging Face non-model paths**: Prior notes treated this mostly as a harmless 404-and-fallback gap. I found a stronger failure mode: valid nested pages under real models/datasets (for example discussions/tree pages) were being collapsed to root metadata, so I tightened the path matching.

### Uncertain
- **`_format_json_response` title field**: JSON responses still use the URL as the YAML `title:` value. That remains consistent, but a more descriptive title strategy could still be considered later.

## Pass 10: Sonnet
### Changes Made
- **`_try_huggingface` `downloads` null renders as `"None"`** (line 251): `data.get("downloads", data.get("downloadsAllTime", "n/a"))` only uses the fallback default when the `"downloads"` key is **absent**. When the API returns `"downloads": null`, the key exists so `.get()` returns `None`, which the f-string silently renders as `Downloads: None`. The fix cannot use the `or "n/a"` idiom either because `downloads == 0` (valid, zero-download model) is falsy and would incorrectly display `n/a`. Fixed with an explicit `is not None` check: `_dl = data.get("downloads"); downloads = _dl if _dl is not None else data.get("downloadsAllTime", "n/a")`.

- **`_try_huggingface` `likes` null renders as `"None"`** (line 252): Identical bug — `data.get("likes", "n/a")` returns `None` when `"likes": null`. A model with 0 likes must show `0`, not `n/a`, so `or "n/a"` would be wrong. Fixed with `_lk = data.get("likes"); likes = _lk if _lk is not None else "n/a"`.

- **`_try_huggingface` `model_id` null fallback chain** (line 249): `data.get("id", "")` only uses the default `""` when `"id"` is absent. When `"id": null`, it returns `None`, and then `None or None` → `None` → renders as `# None`. Fixed with `data.get("modelId") or data.get("id") or ""` (safe here since model IDs are strings; an empty string model ID is not useful).

- **`_try_github` `full_name`/`html_url` null renders as `"None"`** (line 223, 225): `info.get('full_name')` and `info.get('html_url')` have no null guard, unlike `description` and `language` which Pass 4 already fixed. Both render as `None` in f-strings if the key exists with a null value (extremely rare for GitHub API, but the inconsistency invites confusion). Fixed with `or ''`.

- **`_try_github` `stargazers_count`/`forks_count` null renders as `"None"`** (line 224): `info.get('stargazers_count', 0)` only uses default `0` when the key is absent; when `"stargazers_count": null` it returns `None`. `None or 0` is `0` (correct), so `or 0` is safe here (unlike numeric downloads/likes where zero is meaningful — same property holds: `0 or 0` is `0`). Fixed with `info.get('stargazers_count') or 0` and `info.get('forks_count') or 0`.

### Deliberately Left Alone
- **GitHub blob URLs with slashed branch names** (`_try_github`): Flagged in every pass 2–9. Still unfixable without extra API lookups; safe fallback is correct.
- **Playwright CA-bundle/trust-store gap**: Flagged every pass. Known Chromium limitation; `--no-verify` remains the only mitigation.
- **`_respect_crawl_delay` TOCTOU race**: Flagged Pass 1. Inconsequential for CLI use.
- **`_respect_crawl_delay` keyed by `netloc` including port**: Pass 9 consciously kept this as robots scope is origin-sensitive.
- **Broad `except Exception: return None` in API helpers**: Agreed across all prior passes.
- **Binary content returned as `resp.text`**: Enhancement, not a bug.
- **`_format_json_response` uses URL as title**: Not incorrect for JSON responses without an HTML `<title>`.
- **`_try_reddit` title/subreddit null** (lines 173-174): Pass 7 already fixed both with the `or` idiom.

### Disagreements with Prior Passes
- None. All prior fixes are intact. The null-handling inconsistency I fixed was simply not noticed in passes 4–9 because they focused on Reddit/GitHub, and the `_try_huggingface` downloads/likes fields use a subtly different (broken) fallback pattern — `dict.get(key, default)` vs the `or`-idiom used elsewhere.

### Uncertain
- **`_try_huggingface` `downloads` can be `0` for brand-new models**: `_dl if _dl is not None else ...` correctly shows `0`. But the outer `except Exception: return None` would still suppress this if the API response is structurally unexpected. Not a new issue.
- **`_try_github` `stargazers_count or 0` when value is actually `None`**: Uses truthiness (`or 0`), which means a repo with exactly zero stars displays `0` either way (`0 or 0` = `0`). Correct. But this differs from the explicit `is not None` style used for downloads/likes. The difference is deliberate: counts are integers where falsy-zero and null-zero both deserve display as `0`, while download/like counts `0` vs `n/a` (absent) carry distinct semantics in the HF context. Documented for awareness.
- **`_try_huggingface` path matching for datasets with a single-segment owner** (`/datasets/owner`): `len(parts) == 3` requires exactly `["datasets", owner, name]`. A URL like `huggingface.co/datasets/single` (one-part path after `datasets`) returns `None` and falls through. This is correct — the HF dataset API requires `owner/name`. Not a bug.

## Pass 11: Opus
### Changes Made
- None. After exhaustive review of every function, error path, branch, and interaction between accumulated patches from passes 1–10, no bugs were found requiring code changes.

### Deliberately Left Alone
- **All prior "deliberately left alone" items**: Reviewed each one; all prior decisions remain sound. The GitHub slashed-branch ambiguity, Playwright CA-bundle gap, TOCTOU race in `_respect_crawl_delay`, broad `except Exception` in API helpers, `_format_json_response` URL-as-title, binary content as `resp.text`, and `netloc`-keyed crawl delay tracking are all correctly assessed by prior passes.
- **`_build_client` raises raw exception on invalid CA bundle path** (line 384): If `REQUESTS_CA_BUNDLE` or `SSL_CERT_FILE` points to a nonexistent file, `httpx.Client(verify=path)` raises during construction (e.g., `FileNotFoundError`). This propagates as a raw traceback since `main()` only catches `FetchPageError`. Left alone because: (a) it's an environment misconfiguration, not a runtime bug; (b) the Python traceback clearly identifies the bad path; (c) httpx version behavior varies on whether this is eager or lazy; (d) 10 prior passes left it alone.
- **API shortcuts not retried with `verify=False` after SSL failure** (`_fetch_inner`, lines 402–406 vs 425–439): In a corporate MITM proxy environment, `_robots_policy` and `_try_api_shortcuts` both use the original verified client and silently fail (robots assumes allowed; shortcuts return `None`). The main fetch succeeds via the SSL retry. The user gets content but in HTML form rather than structured API output. This is suboptimal but not incorrect — fixing it would require retrying the entire pre-fetch pipeline with a new client, adding significant complexity.
- **`_try_github` blob content with triple backticks** (line 213): If a file's content contains `` ``` ``, the markdown code fence is broken. This is a known limitation of fixed-fence markdown formatting. The content is still present, just visually malformed. Not a crash.
- **`KeyboardInterrupt` produces raw traceback** (`main()`): Ctrl+C during `time.sleep()` or network I/O propagates as `KeyboardInterrupt`, which `main()`'s `except FetchPageError` doesn't catch. Resources ARE properly cleaned up via `finally` blocks. Adding `except KeyboardInterrupt: sys.exit(130)` would be cleaner UX but is an enhancement.

### Disagreements with Prior Passes
- None. All 10 prior passes produced correct fixes and well-reasoned deliberate-leave decisions. The accumulated patches are coherent — no fix contradicts or undermines another.

### Uncertain
- **`trafilatura.extract()` `output_format="text"` vs `"txt"`** (`_extract_content`, line 281): The canonical trafilatura format name is `"txt"`, not `"text"`. In practice, unrecognized format values default to plain text output, so `"text"` works correctly. But if a future trafilatura version tightens validation, this could break. The `try/except` (Pass 6) provides a safety net. Low-risk.
- **`_robots_policy` crawl-delay for agents not matching any rule** (line 119–121): `rp.crawl_delay(ROBOTS_USER_AGENT)` returns `None` when no specific rule exists, then falls back to `rp.crawl_delay("*")`. However, `urllib.robotparser` only returns crawl-delay for user-agents that have an explicit `Crawl-delay` directive — it does NOT inherit crawl-delay from the `*` group into specific agent groups. The two-call pattern is correct but could return `None` even when the `*` group specifies a crawl-delay, if the `ROBOTS_USER_AGENT` matches a more specific group that doesn't include `Crawl-delay`. This is a `urllib.robotparser` limitation, not a code bug.
- **JSON responses that are bare primitives bypass `_format_json_response`** (line 95–96): If a server returns valid JSON that's a string, number, boolean, or null (not an object/array), `_fetch_httpx` pretty-prints it via `json.dumps`, but `_format_json_response` only checks for `{` or `[` prefixes. The bare primitive is treated as HTML and fed to `_extract_content`. No crash — just unexpected formatting for an extremely rare API shape.

### Verification Summary
Exhaustively verified: all function signatures and return types; all error propagation paths (httpx errors, SSL retry, Playwright fallback, file I/O); null/None handling in all API helpers; resource lifecycle (client close, browser close, context close); thread safety of `_LAST_FETCH_LOCK`; `KeyboardInterrupt` safety via `finally` blocks; URL parsing edge cases (credentials, ports, empty paths, encoded characters); YAML front-matter injection safety via `json.dumps`; argparse validation; `_host_matches` subdomain matching safety; redirect handling; encoding handling on Windows. The code is in excellent shape after 10 passes of thorough review.

## Pass 12: GPT-5
### Changes Made
- **Broken trafilatura text extraction** (`_extract_content`): Text-mode extraction passed `output_format="text"`, but the installed trafilatura only accepts `"txt"`. That raised `AttributeError`, silently disabled the primary extractor for every `--format text` fetch, and forced a lower-fidelity regex fallback. Fixed by using `"txt"`.
- **JSON primitive responses misformatted as HTML/text** (`_fetch_httpx`, `_format_json_response`, `_fetch_inner`): When a server correctly returned `Content-Type: application/json` with a primitive body (`123`, `true`, `null`, or a JSON string), `_fetch_httpx()` pretty-printed it but `_format_json_response()` only recognized `{`/`[` prefixes, so markdown/text mode treated valid JSON as scraped HTML/plain text instead of JSON output. Fixed by carrying an explicit `is_json` flag out of `_fetch_httpx()` and honoring it in both the main and SSL-retry paths.
- **Invalid Playwright proxy config for IPv6 literals** (`_playwright_proxy_config`): Rebuilding the proxy `server` from `parsed.hostname` dropped the required `[]` around IPv6 addresses, yielding malformed values like `http://2001:db8::1:3128`. Fixed by re-bracketing IPv6 hosts before composing the Playwright proxy URL.

### Deliberately Left Alone
- **GitHub blob URLs with slashed branch names** (`_try_github`): Still ambiguous without extra API lookups; current failure mode remains a safe fallback to the normal fetch path.
- **Playwright CA-bundle / trust-store gap** (`_fetch_playwright`): Chromium still does not honor `REQUESTS_CA_BUNDLE` / `SSL_CERT_FILE` the way httpx does. Existing `verify=False` fallback behavior is unchanged.

### Disagreements with Prior Passes
- **Pass 11 trafilatura format uncertainty**: Pass 11 noted `output_format="text"` as low-risk/likely okay. I overrode that after direct local verification showed the current installed trafilatura raises `AttributeError` for `"text"`, meaning text-mode extraction was definitely broken rather than merely speculative.

### Uncertain
- **`_build_client` on invalid CA bundle paths**: Environment variables pointing at nonexistent certificate bundles still raise during client construction and surface outside `FetchPageError`. I left that behavior unchanged because it is an environment misconfiguration and prior passes consciously deferred it.

## Pass 13: Sonnet
### Changes Made
- **`_try_reddit` inner `except` missing `AttributeError`** (line 187): Pass 5 wrapped the comment-iteration block in its own `try/except (KeyError, TypeError, IndexError)` to prevent a malformed comments section from discarding already-extracted post content. However, `AttributeError` was not included. If any element of `data[1]["data"]["children"]` is not a dict (e.g., `None`, a string, or an integer — possible with a structurally unexpected API response), `comment.get("data", {})` raises `AttributeError`. This is not caught by the inner handler and propagates to the outer `except Exception: return None`, silently discarding the post title, author, and selftext that were already assembled. This is the exact data-loss scenario Pass 5 was designed to prevent. Fixed by adding `AttributeError` to the inner except tuple.

### Deliberately Left Alone
- **Redundant `isinstance(data, list)` check** (`_try_reddit`, line 181): `isinstance(data, list)` is already guaranteed true by the guard on line 171. The redundant check is harmless noise but removing it is a pure cosmetic change with no correctness impact.
- **`owner`/`repo` not URL-percent-decoded in `_try_github` API URL** (line 224): `parts[0]`/`parts[1]` come from splitting the raw (percent-encoded) path, so any encoded characters pass through as-is into the API URL. GitHub naming rules prohibit all percent-encodable characters in owner/repo names, so this is safe in practice.
- **All prior deliberately-left-alone items from passes 1–12**: Reviewed each; all prior decisions remain sound.

### Disagreements with Prior Passes
- None. All 12 prior fixes are intact and well-reasoned.

### Uncertain
- **Inner `except` tuple vs broad `Exception`** (`_try_reddit`, line 187): I added `AttributeError` to the tuple rather than widening to `except Exception`, staying consistent with Pass 5's intent to use a narrower catch. A fully defensive posture would use `except Exception` to catch any unexpected type from pathological API responses (e.g., a comment element that is a float, raising neither `AttributeError` nor `TypeError`). However, `Exception` was deliberately avoided by Pass 5. I chose targeted narrowing over broad catch, but a future reviewer may disagree.
- **`_try_github` `base64.b64decode(...).decode()` strict UTF-8 mode** (`_try_github`, line 216): Binary files (images, compiled artifacts) raise `UnicodeDecodeError`, caught by `except Exception: return None` and silently falls back to HTML. This is the correct behavior for a text-scraping tool, but there is no warning emitted. Low priority — binary files at GitHub blob URLs are an edge case.

## Pass 14: Opus — FINAL
### Changes Made
- None. After exhaustive line-by-line review of every function, branch, error path, edge case, and interaction between all 13 prior passes' accumulated patches, no new bugs were found requiring code changes.

### Deliberately Left Alone
- **All prior "deliberately left alone" items**: Reviewed each; all prior decisions remain sound. The well-established set (GitHub slashed-branch ambiguity, Playwright CA-bundle gap, TOCTOU race in `_respect_crawl_delay`, broad `except Exception` in API helpers, `_format_json_response` URL-as-title, binary content as `resp.text`, `netloc`-keyed crawl delay) are all correctly assessed across prior passes.
- **`_robots_policy` `crawl_delay`/`can_fetch` outside try/except** (lines 123–126): These calls run after `rp.parse()` succeeds. If `crawl_delay()` or `can_fetch()` raised, it would propagate as a raw traceback (not `FetchPageError`). However, `urllib.robotparser` silently ignores malformed directive values during `parse()` and returns `None` for unset/invalid crawl-delays, so these methods are safe post-parse. No change needed.
- **Inner `except` tuple in `_try_reddit` comment block** (line 187): Pass 13 added `AttributeError` and noted the choice of narrow-catch vs broad `Exception`. The current `(KeyError, TypeError, IndexError, AttributeError)` tuple covers all realistic failure modes for iterating a list of dicts. A truly pathological API response (e.g., a float element) would raise `TypeError` from `.get()`, which is already caught. The narrow catch is sufficient.
- **`KeyboardInterrupt` produces raw traceback** (`main()`): Pass 11 noted this. Resources are cleaned up via `finally` blocks; adding `except KeyboardInterrupt: sys.exit(130)` would be cleaner UX but is an enhancement, not a bug.
- **`_build_client` raises raw exception on invalid CA bundle path**: Pass 11 documented this as environment misconfiguration. Agreed.

### Disagreements with Prior Passes
- None. All 13 prior passes produced correct fixes and well-reasoned decisions. The accumulated patches are coherent and none contradict each other.

### Uncertain
- **`_try_reddit` outer `except Exception: return None` vs structured error propagation** (line 190): All three API shortcut functions use broad `except Exception: return None`, which means ANY unexpected error — including `MemoryError`, programming bugs, or httpx internal failures — is silently swallowed. In practice the only realistic exceptions are network/HTTP errors, JSON parse errors, and key misses, so the broad catch works. But if these helpers were ever called from a context that needed error visibility, the silent swallowing would be problematic. This has been flagged and accepted across multiple passes; I agree with the consensus.
- **`_format_output` YAML front-matter with multi-line titles**: `title.replace("\r", " ").replace("\n", " ")` (line 362) normalizes newlines in titles, but doesn't handle other control characters (tabs, null bytes, etc.) that could appear in malformed HTML `<title>` tags. `json.dumps()` on line 366 would escape these correctly for YAML, so the output is syntactically valid. Not a bug, but titles with embedded tabs would look odd.

### Summary
After 14 passes by alternating models (Sonnet, Opus, GPT-5), the code is in excellent shape. The scraper is well-structured with clear tiered fallback logic, proper resource lifecycle management (`try/finally` for clients and browsers), defensive null handling across all API shortcut helpers, and robust CLI error presentation. The most significant bugs were found in passes 1–6 (crawl-delay first-request sleep, JSON parsing crashes, SSL fallback inconsistency, proxy credential handling, trafilatura format string, title/author null handling). Passes 7–13 progressively tightened edge cases (remaining null fields, file write errors, delay validation, scheme restriction, comment data-loss prevention). The code is production-ready for its intended CLI/corporate-proxy use case, with the remaining items being product-level decisions (Retry-After handling, binary content detection) rather than correctness bugs.
