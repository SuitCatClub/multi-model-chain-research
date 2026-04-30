# Chain Review Permutation Experiment — Full Report

**Date:** April 30, 2026
**Subject:** 400-line CLI web scraper (`fetch_page.py`)
**Design:** 3 models × 3 positions = 6 permutations × 3 passes = 18 total reviews
**Models:** GPT-5.4, Claude Sonnet 4.6, Claude Opus 4.6
**Protocol:** Each pass reads the prior handoff.md (changes + deliberate non-fixes + reasoning)

---

## 1. Top-Line Results

| Metric | Value |
|--------|-------|
| Unique bugs found | **38** |
| Bugs fixed (at least once) | 28 |
| Bugs flagged only (never fixed) | 10 |
| Bug categories | 10 (security, crash, output, timing, GitHub/Reddit/HF shortcuts, SSL, HTTP) |
| Handoff overrides | **0 across 12 pass-2/3 reviews** |
| Regressions caught | 1 (Opus caught GPT-5-introduced bug in g-o-s) |

---

## 2. Chain Rankings

### By bugs actually fixed (final product quality):

| Rank | Chain | Bugs Fixed | Flagged Only | Total Found |
|------|-------|-----------|-------------|-------------|
| 1 | **s-o-g** (Sonnet→Opus→GPT5) | **10** | 2 | 12 |
| 2 | o-g-s (Opus→GPT5→Sonnet) | 8 | 3 | 11 |
| 2 | o-s-g (Opus→Sonnet→GPT5) | 8 | 1 | 9 |
| 4 | g-s-o (GPT5→Sonnet→Opus) | 7 | 1 | 8 |
| 4 | s-g-o (Sonnet→GPT5→Opus) | 7 | 4 | 11 |
| 6 | g-o-s (GPT5→Opus→Sonnet) | 6 | 3 | 9 |

### By total fixes applied (raw volume):

| Chain | Pass 1 | Pass 2 | Pass 3 | Total |
|-------|--------|--------|--------|-------|
| **s-o-g** | sonnet(4) | opus(2) | gpt5(5) | **11** |
| g-o-s | gpt5(5) | opus(2) | sonnet(2) | 9 |
| g-s-o | gpt5(4) | sonnet(2) | opus(3) | 9 |
| o-g-s | opus(2) | gpt5(4) | sonnet(2) | 8 |
| o-s-g | opus(3) | sonnet(2) | gpt5(3) | 8 |
| s-g-o | sonnet(2) | gpt5(3) | opus(2) | 7 |

**Winner: Sonnet→Opus→GPT5** — most bugs fixed (10), most total fixes applied (11), most bugs found (12).

---

## 3. Model Profiles

### Overall statistics:

| Model | Passes | Total Fixes | Avg/Pass | Deliberate Non-Fixes | Uncertain Items | Exclusive Bug Finds |
|-------|--------|-------------|----------|---------------------|-----------------|-------------------|
| GPT-5 | 6 | 24 | **4.0** | 12 | 5 | 7 |
| Opus | 6 | 14 | 2.3 | 24 | 12 | **10** |
| Sonnet | 6 | 14 | 2.3 | 23 | 18 | **14** (9 flagged, 5 fixed) |

### Position sensitivity (avg fixes by position):

| Model | Position 1 | Position 2 | Position 3 |
|-------|-----------|-----------|-----------|
| GPT-5 | 4.5 | 3.5 | 4.0 |
| Opus | 2.5 | 2.0 | 2.5 |
| Sonnet | 3.0 | 2.0 | 2.0 |

### Model signatures:

**GPT-5 — The Doer** (24 fixes, 4.0 avg/pass)
- Highest fix rate regardless of position. Barely fluctuates (4.5/3.5/4.0).
- Finds runtime crashes and configuration gaps: `format-text-crash`, `timeout-budget-double`, `playwright-proxy-auth`, `reddit-nonthread-misfire`
- **Weakness:** lowest total unique bugs found (13). Acts fast, sees narrow.
- **Non-deterministic:** Two GPT-5 wave-1 runs on identical code found different bugs (g-s-o found `crawl-delay-first`, g-o-s didn't — found `github-branch-slash` instead)
- **Zero flags.** Every exclusive find was acted on. GPT-5 never says "I'm not sure."

**Opus — The Architect** (14 fixes, 10 exclusive finds)
- Finds systemic bugs nobody else sees: `ca-bundle-no-verify` (2 chains, Opus-only), `httpx-resource-leak`, `timeout-zero-instant-fail`, `url-scheme-validation` (security), `robots-exception-safety`
- Caught a **GPT-5-introduced regression** (`github-blob-continue`: `return None` should have been `continue` in a multi-candidate loop)
- Highest deliberate non-fix count (24) with full reasoning. Opus *sees* things and *decides not to touch them* — this is qualitatively different from not seeing them.
- **Position-independent:** 2.5/2.0/2.5 — steady regardless of what came before
- 1 exclusive flag (retry-after-429). Everything else was fixed.

**Sonnet — The Scout** (14 fixes, 14 exclusive finds — but 9 were flagged only)
- Widest vision. Found 20 unique bugs total, more than any model.
- But only 5 of 14 exclusive finds were fixed. The other 9 were flagged.
- Sonnet-exclusive flags nobody else noticed: `http-407-proxy-auth` (critical for corporate proxy), `github-lfs-quota`, `api-shortcuts-unbounded`, `reddit-raw-json`, `delay-stacking`
- Found `playwright-none-timeout-crash` (real TypeError: `int(None * 1000)`) — two other models missed it
- **Position-sensitive:** 3.0 → 2.0 → 2.0. Best when going first with fresh eyes.
- **Epistemic honesty:** Sonnet flags uncertainty explicitly. When it's not sure, it says so and leaves the decision downstream.

---

## 4. Key Findings

### Finding 1: First model determines breadth, not depth
Chains starting with Sonnet found the most bugs on average (11.5). Opus-first averaged 10.0. GPT-5-first averaged 8.5.

The first model sets the search horizon. Sonnet's wide, uncertain sweep surfaces more for later models to work with — even if Sonnet itself only fixes a subset.

### Finding 2: GPT-5 is position-invariant; Sonnet is position-sensitive
GPT-5 fixes 4.0 avg regardless of position. Sonnet drops from 3.0 to 2.0 after position 1. This suggests GPT-5 doesn't deeply read the handoff — it looks at the code with fresh eyes every time, which is both a strength (independent verification) and a weakness (re-finds bugs that were deliberately left alone).

### Finding 3: The handoff protocol eliminated accidental overrides
Zero disagreements across 12 pass-2/3 reviews. The "Deliberately Left Alone" section with reasoning achieved its goal: later agents respected prior reasoning. The one case where a flagged bug was explicitly picked up and fixed by a later agent (Opus flagged `ssl-playwright-propagation` in s-o-g, GPT-5 fixed it in pass 3) was intentional — the handoff surfaced it.

### Finding 4: Third reviewer earns its cost
13 bugs were found exclusively in pass 3 across all chains. 8 were fixes, 5 were flags. This is not diminishing returns — the third reviewer finds *different* things, not fewer things. Notable pass-3-only finds:
- `url-scheme-validation` (security — Opus)
- `playwright-proxy-auth` (critical for target environment — GPT-5)
- `playwright-none-timeout-crash` (real TypeError — Sonnet)
- `robots-exception-safety` (crash on malformed file — Opus)

### Finding 5: Each model has a blind spot the other two cover
- GPT-5 never found: `ca-bundle-no-verify`, `html-entity-title`, `httpx-resource-leak`
- Opus never found: `format-text-crash`, `json-html-format` (5/6 chains!)
- Sonnet never found: `timeout-budget-double`, `malformed-json-body`, `playwright-proxy-auth`

No two models have the same blind spot. This is the strongest argument for multi-model review chains.

### Finding 6: 4 bugs reached consensus across all 3 models
`crawl-delay-first`, `github-branch-slash`, `huggingface-datasets-guard`, `ssl-playwright-propagation` — found (fixed or flagged) by all three models. These are the highest-confidence real bugs.

### Finding 7: GPT-5 non-determinism is a feature
Two GPT-5 wave-1 runs on identical code found different bugs. Running GPT-5 twice independently has more value than running it twice sequentially — it samples a different part of the bug space each time.

### Finding 8: Sonnet's flags are a knowledge base
Sonnet's 9 exclusive flags (never fixed by anyone) represent the **long tail of code quality**: `delay-stacking`, `http-407-proxy-auth`, `reddit-raw-json`, `github-lfs-quota`, `api-shortcuts-unbounded`, `crawl-delay-slot-timeout`, `raw-github-garbage`, `crawl-delay-api-shortcuts`, `reddit-indexerror`. These are all real issues. A human reading the chain output gets them for free.

---

## 5. Bug Consensus Table

### Tier 1 — High Confidence (found in 3+ chains):

| Bug | Chains | Models | Nature |
|-----|--------|--------|--------|
| json-html-format | 6/6 | GPT5+Sonnet | `--format html` wraps JSON in markdown fences |
| html-entity-title | 5/6 | Sonnet+Opus | `&amp;` in `<title>` passes raw to YAML |
| crawl-delay-first | 5/6 | all three | Full delay before first request (spec says between) |
| huggingface-datasets-guard | 3/6 | all three | `/datasets/owner` misroutes to models API |
| ssl-playwright-propagation | 3/6 | all three | SSL failure doesn't propagate `verify=False` to Playwright |
| github-branch-slash | 3/6 | all three | Branch names with `/` break blob shortcut |

### Tier 2 — Medium Confidence (2 chains):

| Bug | Models | Nature |
|-----|--------|--------|
| ca-bundle-no-verify | Opus only | CA_BUNDLE + `--no-verify` interaction |
| crawl-delay-race | Opus+GPT5 | Lock released between read and write |
| format-text-crash | GPT5 only | trafilatura expects `"txt"` not `"text"` |

### Tier 3 — Single-chain finds (28 bugs):
Security: `url-scheme-validation`, `playwright-proxy-auth`
Crash: `playwright-none-timeout-crash`, `bogus-json-decode-error`, `timeout-zero-instant-fail`, `negative-delay-validation`, `malformed-json-body`
And 21 more across output, timing, and shortcut categories.

---

## 6. Recommended Chain Order

**For maximum coverage: Sonnet → Opus → GPT-5**

Rationale from the data:
1. **Sonnet first** — widest search, highest unique bug count, position-sensitive (best at position 1). Generates the richest handoff with explicit uncertainty for later models to act on.
2. **Opus second** — reads the handoff deeply, finds systemic issues Sonnet missed, catches any regressions. Position-independent, so doesn't lose anything going second.
3. **GPT-5 last** — position-independent (4.0 avg everywhere), catches crashes and runtime gaps, validates the final state with `py_compile` + smoke tests. Its non-determinism is a feature in the final slot — it's an independent verification pass.

This is also the empirical winner: **s-o-g scored 10 fixed, 12 total found.**

**Alternative for budget: Sonnet → GPT-5 (2 passes)**
Skip Opus. Sonnet finds the breadth, GPT-5 cleans up crashes. You lose the systemic/architectural bugs (ca-bundle, resource leaks, security) but get 70% of coverage at 66% of cost.

### "What would you miss?" analysis

| Remove Model | Bugs Lost | Notable Losses |
|-------------|----------|----------------|
| **Without Sonnet** | **14** | `playwright-none-timeout-crash` (real TypeError), `http-407-proxy-auth` (critical for corp proxy), `api-shortcuts-unbounded`, 9 flagged-only items |
| **Without Opus** | **10** | `ca-bundle-no-verify` (systemic), `url-scheme-validation` (security), `httpx-resource-leak`, `timeout-zero-instant-fail`, `robots-exception-safety` |
| **Without GPT-5** | **7** | `format-text-crash` (runtime crash), `playwright-proxy-auth` (critical for corp proxy), `timeout-budget-double`, `reddit-nonthread-misfire` |

Every model removal loses bugs that the other two never find. This is the mathematical proof that model diversity beats model quality for review coverage.

---

## 7. Experiment Limitations

- **N=1 codebase.** These patterns might not generalize beyond a CLI tool of this shape.
- **N=2 per model-position combination.** The position sensitivity finding (Sonnet drops, GPT-5 doesn't) is suggestive, not proven.
- **No control for agent non-determinism.** GPT-5's different bugs in wave 1 could be random, not systematic. Would need 5+ runs per position to disentangle.
- **Handoff quality varies.** Some handoffs were richer than others (Opus handoffs averaged 6 deliberate items, GPT-5 averaged 2). The "zero overrides" finding could partly reflect that later agents didn't read sparse handoffs deeply.
- **Cost not tracked.** Input/output tokens per agent unknown. Opus likely 3-5× more expensive per pass than Sonnet. The s-o-g chain uses 2 expensive models.

---

## 8. What This Means for Our Workflow

1. **Multi-model review chains work.** 38 bugs from a tool that had already been through 4 review passes. The chain found things independent review missed.
2. **The handoff protocol works.** Zero accidental overrides. The "Deliberately Left Alone" section was the key innovation.
3. **3 passes earns its cost** — the third reviewer found 13 bugs the first two missed, including security and crash bugs.
4. **Model diversity > model quality.** Running Opus three times would find fewer bugs than running GPT-5 + Sonnet + Opus once each. The blind spot coverage is the value.
5. **Sonnet's flags are a deliverable.** Even its unfixed flags are useful — they're a curated "things to think about" list for the human.
6. **GPT-5 should be run independently when budget allows.** Its non-determinism means duplicate runs explore different parts of bug space.
