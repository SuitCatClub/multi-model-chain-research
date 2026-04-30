# Cross-Model Analysis

Quantitative findings mined from SQL queries over structured experiment data — 40 bugs across 14 passes (Phase 2) and 18 reviews across 6 permutations (Phase 1). All tables were populated during experiment execution; this analysis was produced by querying the dataset after both phases completed.

## Model Specialization

Each model gravitates toward distinct bug categories:

| Model | Total Bugs | Top Category | Second | Third |
|-------|-----------|-------------|--------|-------|
| **GPT-5** | 17 (42%) | output: 5 | security: 4, crash: 4 | edge-case: 2 |
| **Sonnet** | 16 (40%) | output: 9 | logic: 3, crash: 3 | hygiene: 1 |
| **Opus** | 7 (18%) | logic: 3 | crash: 2 | output: 1, edge-case: 1 |

### Security Is a GPT-5 Monopoly

All four security bugs were found exclusively by GPT-5. No other model found a single one:

| Bug | Pass | Description |
|-----|------|-------------|
| playwright-proxy-auth | 3 | Playwright not parsing credentialed proxy URLs |
| ssl-playwright-propagation | 3 | SSL verify=False not passed to Playwright |
| unbounded-crawl-delay | 6 | Hostile robots.txt can stall indefinitely |
| file-scheme-playwright | 9 | file:// URLs reach Playwright (flagged pass 7, fixed pass 9) |

In a production code review pipeline, **removing GPT-5 means zero security coverage** in this sample.

### Sonnet Dominates Output Completeness

9 of Sonnet's 16 finds (56%) are output bugs — cases where the code returns None, omits a field, or silently drops data. Sonnet is the model that asks "what does the user actually get back?"

### Opus: Fewest Bugs, Highest Architectural Signal

Only 7 bugs, but 3 are logic bugs (43% of its finds). Opus is the first to catch cross-function propagation failures (netloc bugs at pass 8) and the first to declare "clean" when the code surface is genuinely exhausted (pass 11).

## Discovery Efficiency

Cumulative efficiency (total bugs found ÷ passes elapsed) remains surprisingly high throughout:

| Pass | Model | New Bugs | Cumulative | Efficiency (bugs/pass) |
|------|-------|----------|------------|----------------------|
| 1 | Sonnet | 4 | 4 | 4.00 |
| 2 | Opus | 2 | 6 | 3.00 |
| 3 | GPT-5 | 5 | 11 | 3.67 |
| 4 | Sonnet | 4 | 15 | 3.75 |
| 5 | Opus | 3 | 18 | 3.60 |
| 6 | GPT-5 | 5 | 23 | 3.83 |
| 7 | Sonnet | 2 | 25 | 3.57 |
| 8 | Opus | 2 | 27 | 3.38 |
| 9 | GPT-5 | 4 | 31 | 3.44 |
| 10 | Sonnet | 5 | 36 | 3.60 |
| 11 | Opus | 0 | 36 | 3.27 |
| 12 | GPT-5 | 3 | 39 | 3.25 |
| 13 | Sonnet | 1 | 40 | 3.08 |
| 14 | Opus | 0 | 40 | 2.86 |

**Key insight:** Efficiency never drops below 2.86 bugs/pass even at pass 14. The marginal return hits zero at passes 11 and 14, but the cumulative ROI stays high because early passes are so productive. A team deciding "how many passes are worth it?" should look at the marginal curve, not the cumulative one.

### The Efficiency Peak

Pass 4 (Sonnet) through pass 6 (GPT-5) is the sweet spot: efficiency climbs from 3.75 to 3.83 — meaning the chain is *still accelerating* at pass 6. The inflection point (where marginal < average) occurs around pass 7-8.

## Fix Propagation Lag

When a model fixes a bug in one function, the same pattern often exists in other functions. The lag between the original fix and someone catching the incomplete propagation follows a measurable pattern:

| Original Fix | Caught At | Lag | Catcher | What Was Missed |
|-------------|-----------|-----|---------|----------------|
| Pass 6 (GPT-5) | Pass 8 | 2 passes | Opus | `_host_matches` fixed, but not `_try_github` or `_try_huggingface` |
| Pass 4 (Sonnet) | Pass 10 | 6 passes | Sonnet | Null-value handling for Reddit, not propagated to HF/GitHub APIs |
| Pass 3 (GPT-5) | Pass 12 | 9 passes | GPT-5 | `_playwright_proxy_config` missing IPv6 bracket handling |

### The Null-Value Cluster

The largest single incomplete-fix cluster is 5 bugs, all caught at pass 10 by Sonnet — the same model that made the original fix at pass 4:

- `hf-downloads-null` — HuggingFace downloads field
- `hf-likes-null` — HuggingFace likes field
- `hf-model-id-null` — HuggingFace model_id field
- `github-fullname-null` — GitHub full_name/html_url fields
- `github-stars-forks-null` — GitHub stars/forks fields

All five are the same pattern: `data.get("field")` returns None when the API response lacks the key, but pass 4 only fixed it for Reddit's `selftext`. Six passes later, Sonnet recognized its own earlier pattern and applied it across the remaining APIs.

**This mirrors real development teams:** a developer fixes a bug in one module, and the same class of bug persists in sibling modules until someone does a systematic sweep.

### Models Catch Their Own Blind Spots — Eventually

- Sonnet fixed null handling at pass 4 → Sonnet caught the propagation gap at pass 10
- GPT-5 fixed proxy config at pass 3 → GPT-5 caught the IPv6 gap at pass 12

But this only happens **after other models have shifted the code surface between them.** The intermediate passes (5-9, 4-11) by different models change enough context that the returning model sees the code with fresh perspective.

## Phase 1: Position Value

In the 6-permutation experiment, later positions find more bugs:

| Position | Total Bugs Fixed (across 6 perms) |
|----------|----------------------------------|
| Pass 1 | 14 |
| Pass 2 | 15 |
| Pass 3 | 17 |

Pass 3 is the most productive position. The handoff notes from passes 1 and 2 create a richer review context — the third reviewer benefits from two prior perspectives, not just one.

## Bug Category Distribution

| Category | Original | Incomplete-Fix | Regression | Total |
|----------|----------|---------------|------------|-------|
| output | 10 | 5 | 0 | 15 (37.5%) |
| crash | 9 | 0 | 0 | 9 (22.5%) |
| logic | 5 | 2 | 1 | 8 (20.0%) |
| security | 4 | 0 | 0 | 4 (10.0%) |
| edge-case | 2 | 1 | 0 | 3 (7.5%) |
| hygiene | 1 | 0 | 0 | 1 (2.5%) |

**Output bugs dominate** (37.5%), and they're also the category most susceptible to incomplete propagation (5 of 8 incomplete-fix bugs are output-type). This makes sense: output formatting tends to be repeated across API handlers, so fixing one handler doesn't fix the others.

## Implications for Chain Design

1. **Minimum viable chain: 3 passes.** Phase 1 showed pass 3 is the most productive position. Stopping at 2 leaves significant value on the table.

2. **Recommended depth: 6-8 passes.** The efficiency peak is at pass 6 (3.83 bugs/pass). After pass 8, you're in diminishing returns territory for original bugs but may still catch propagation issues.

3. **Model ordering matters for security.** If security is the priority, GPT-5 should appear in the chain — it's the only model that finds security bugs in this sample.

4. **Expect a second wave.** After ~6 passes, incomplete-fix bugs emerge. Teams should budget 2-3 additional passes specifically to catch propagation gaps from early fixes.

5. **Diversity is non-negotiable.** Removing any single model loses bugs the other two never find. The specialization data above shows why: each model covers different categories with different emphasis.
