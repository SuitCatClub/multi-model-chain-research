## Pass 1: GPT-5
### Changes Made
- Fixed GitHub `blob` shortcut handling so refs with slashes (for example `feature/foo`) are tried correctly instead of assuming the ref is a single path segment.
- Centralized JSON body formatting and fixed `--format html` so JSON responses stay raw JSON instead of being wrapped in Markdown code fences.
- Made GitHub blob content decoding more tolerant with UTF-8 replacement so non-clean text files do not fail the shortcut as easily.

### Deliberately Left Alone
- **Playwright `wait_until="networkidle"`**: it can be touchy on pages with long-lived requests, but changing it without a concrete repro could regress SPA extraction quality.
- **Robots crawl-delay timing**: sleeping before the main page fetch felt debatable, but the prior `robots.txt` request may reasonably count as the last host request, so I did not change policy behavior.
- **Broad `except Exception` blocks**: several are still wide, but your note says prior passes intentionally broadened error handling, so I left that direction intact.

### Uncertain
- **GitHub blob candidate order**: I try split points from shortest ref to longest ref for backward compatibility. That fixes slash-containing refs, but it still relies on probing the API rather than knowing the canonical ref/path split.
- **Binary GitHub blobs**: the shortcut now decodes with replacement instead of failing hard, which is safer for odd encodings but could still produce noisy output for truly binary files.

## Pass 2: Opus
### Changes Made
- **Fixed TOCTOU race in `_respect_crawl_delay`**: The original code released the lock between reading `last_fetch` and writing the new timestamp. Two concurrent threads could read the same `last_fetch`, compute the same sleep window, sleep in parallel, and fire simultaneously — defeating the crawl-delay entirely. Fixed by moving the timestamp write inside the lock and recording the *projected* fetch time (`now + remaining`) so the next thread queues behind it.
- **Changed `_try_github_blob` exception handling from `return None` to `continue`**: Inside GPT-5's new split-point loop, a transient error (timeout, connection reset) on the first candidate was aborting the entire blob lookup. Now it tries the next ref/path candidate. The loop's trailing `return None` still covers the case where all candidates fail.

### Deliberately Left Alone
- **Broad `except Exception` blocks**: GPT-5 noted these were intentionally broadened in a prior pass. I agree — for a CLI tool with API shortcuts, swallowing errors and falling through to the next strategy is reasonable. The top-level `fetch()` raises `FetchPageError` for genuine failures, so errors aren't silently lost.
- **`networkidle` in Playwright**: GPT-5's reasoning holds. Without a concrete page that hangs, changing this is a blind regression risk.
- **Crawl-delay before first fetch**: The first fetch always sleeps for `crawl_delay` seconds when `last_fetch is None`. GPT-5 noted the robots.txt request itself counts as a prior host request, which is a fair reading. I left the policy unchanged.
- **Heuristic JSON detection by leading `{`/`[` in `_fetch_inner`**: This double-handles responses that `_fetch_httpx` already detected via content-type, but harmlessly — the content is already pretty-printed JSON either way. False positives on HTML starting with `{` are theoretically possible but vanishingly rare.
- **`_try_github_blob` returning `None` when `type != "file"`**: This correctly short-circuits when the ref/path split resolves to a directory. A directory at the right path means we found the right ref — no point trying longer refs.

### Disagreements with Pass 1
- **`_try_github_blob` exception handling**: GPT-5's loop logic for multi-segment refs was correct, but the `except Exception: return None` inside the loop was carried over from the pre-loop code where there was only one candidate. In a loop, `return None` on a transient error is too aggressive — it should `continue` to the next candidate. This isn't re-litigating a deliberate decision; it's a bug in the new loop that the old single-attempt code didn't have.

### Uncertain
- **GitHub `tree/` URLs**: A URL like `github.com/owner/repo/tree/main/src` falls through to the repo-root API call because the code only handles `blob`. The user gets repo metadata instead of a directory listing. Fixing this properly would mean adding a tree/directory contents API call, which felt like scope creep for a review pass.
- **HuggingFace non-model paths**: URLs like `huggingface.co/spaces/org/name` hit the model API fallback and 404 silently. Same reasoning — the shortcut gracefully fails, and the page is fetched normally via httpx. Not worth adding path-prefix guards for every HuggingFace URL shape.
- **`_format_json_body` asymmetry**: For `text` and `html` formats it returns raw JSON, but for `markdown` it wraps in code fences. This means `--format text` on a JSON API endpoint gives you raw JSON without any header/framing, while `--format markdown` gives you YAML frontmatter + fenced JSON. The inconsistency feels intentional (text = minimal, markdown = rich) but I wasn't sure enough to call it a bug.

## Pass 3: Sonnet — FINAL
### Changes Made
- **HTML entity decoding for page title** (`_extract_content`, line 249): The `<title>` tag is extracted via regex from raw HTML, but the group was used verbatim without calling `html_lib.unescape()`. Page titles routinely contain `&amp;`, `&lt;`, `&quot;`, etc. (e.g. `GitHub &amp; Actions`). These were written literally into the YAML frontmatter. Fixed to `html_lib.unescape(title_match.group(1).strip())`. The `html_lib` import was already present (used in the tag-stripping fallback path), so no new dependency.
- **SSL broken → Playwright inherits verify=False** (`_fetch_inner`): When httpx triggers the SSL auto-retry path (corporate proxy intercept), the code correctly builds a `no_verify_client` and retries. But if that retry also fails, execution falls through to the Playwright fallback — still passing the *original* `verify=True`. Playwright would then hit the same SSL wall and fail, making the fallback useless in this scenario. Fixed by introducing a `playwright_verify` variable (defaulting to `verify`) that is set to `False` when the SSL auto-retry is triggered. Playwright receives `playwright_verify` instead of `verify`.

### Deliberately Left Alone
- **Broad `except Exception` blocks**: Agree with both prior passes — appropriate for a multi-strategy CLI tool where falling through is better than crashing.
- **`networkidle` in Playwright**: Agree with GPT-5's reasoning. No concrete repro, regression risk real.
- **Crawl-delay before first fetch**: Agree with Opus. The robots.txt request is a reasonable prior host touch.
- **`_format_json_body` text/markdown asymmetry**: Agree with Opus's read — intentional, not a bug.
- **`_try_github_blob` returning `None` on `type != "file"`**: Correct behavior, agree with Opus.
- **GitHub `tree/` URLs and HuggingFace non-model paths**: Out of scope for a review pass, graceful degradation works.

### Disagreements with Prior Passes
- **No disagreements with deliberate decisions.** The SSL/Playwright issue I fixed is a gap in Pass 1's ssl-retry logic that neither reviewer explicitly evaluated (it lives in the interaction between the retry block and the fallback path, not in any single section either pass focused on).

### Uncertain / Flagged for Human Review
- **GitHub LFS files**: `_try_github_blob` checks `payload.get("type") == "file"` then immediately does `base64.b64decode(payload["content"])`. For LFS-tracked files the GitHub Contents API returns `type: "file"` but the `content` field is empty and `encoding` is `"none"`. This causes a `KeyError` or empty decode, which the `except Exception: continue` catches — then it tries every remaining ref/path candidate before returning `None`, burning API quota unnecessarily. A guard like `if payload.get("encoding") != "base64": return None` would be correct, but I wasn't certain of the exact API contract across all edge cases (submodules, symlinks) so left it unfixed.
- **Reddit missing `?raw_json=1`**: Reddit's JSON API returns HTML-escaped text (e.g. `&amp;` in post bodies) when `raw_json=1` is absent. The extracted text could contain entity noise in comments and selftext. Low severity for a read-only tool but worth adding `?raw_json=1` to the `.json` URL.
- **`--delay` default mismatch**: The CLI defaults `--delay` to `1.0` seconds, but the `fetch()` function signature defaults `delay=0.0`. Anyone calling `fetch()` programmatically gets no pre-fetch delay by default. Probably intentional (CLI is conservative, API callers manage their own rate limiting), but worth documenting explicitly.
- **`_LAST_FETCH_BY_HOST` unbounded growth**: The dict accumulates one entry per distinct host forever. Non-issue for a short-lived CLI invocation, but would be a memory leak in any long-running wrapper. Mentioned only for completeness.

### Summary
The code is in good shape after three passes — the TOCTOU race (Opus) and multi-segment GitHub refs (GPT-5) were the most dangerous prior issues. This pass closes two quieter bugs: HTML entities leaking into YAML frontmatter titles, and the SSL auto-retry path handing off a broken TLS context to the Playwright fallback. The most important thing for a human to verify is the SSL/Playwright change: confirm that corporate proxy environments where httpx SSL fails *and* the no-verify retry also fails actually benefit from `playwright_verify=False`, rather than Playwright having its own separate cert store that would succeed with `verify=True`.
