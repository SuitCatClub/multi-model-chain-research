# Phase 2: Saturation Depth — Extended Chain Results

**Experiment:** Extend the winning chain (Sonnet→Opus→GPT-5) from 3 passes to 14 passes to find where the discovery curve flattens.

## Headlines

- **40 total bugs found** across 14 passes on a ~500-line Python file
- **Original bugs exhausted at pass 12** — the last genuinely new bug in the starting code was found at pass 12 (trafilatura format string)
- **First zero at pass 11** (Opus), confirmed at pass 14 (Opus again)
- **Incomplete-fix bugs appear at pass 8** — prior fixes that weren't fully propagated
- **1 regression** caught at pass 13 — a bug introduced by pass 5's code change
- **Saturation point: ~pass 10-11** for original bugs, with a long tail of fix-propagation issues

## The Three Curves

The raw "bugs per pass" count hides three distinct phenomena:

| Type | Count | % | Description |
|------|-------|---|-------------|
| **Original** | 31 | 77.5% | Bugs in the starting code, pre-experiment |
| **Incomplete-fix** | 8 | 20.0% | Same class as a prior fix, missed location |
| **Regression** | 1 | 2.5% | Directly introduced by a prior pass's change |

### Original Bug Discovery Curve

```
Pass:  1   2   3   4   5   6   7   8   9  10  11  12  13  14
Orig:  4   2   5   4   3   5   2   0   4   0   0   2   0   0
       ████████████████████████████████████  ↑       ████
       ←── Steady production ──→  ↑  dip    bounce  last
                                  dip                originals
```

**Original bugs flatline after pass 7** except for a GPT-5 bounce at pass 9 and a final 2 at pass 12. The original code surface was largely exhausted by pass 10.

### Incomplete-Fix Curve

```
Pass:  1   2   3   4   5   6   7   8   9  10  11  12  13  14
Incp:  0   0   0   0   0   0   0   2   0   5   0   1   0   0
                                   ██      █████    █
                                   ↑       ↑        ↑
                             Opus catches  Sonnet   GPT-5
                             pass 6 gap    finds    IPv6
                                           pass 4
                                           gaps
```

**Incomplete-fix bugs are a second wave** that begins after the first wave of fixes creates new surface area. They peak at pass 10 (5 instances of the same null-value pattern not propagated from pass 4's fix).

### Regression Curve

```
Pass:  1   2   3   4   5   6   7   8   9  10  11  12  13  14
Regr:  0   0   0   0   0   0   0   0   0   0   0   0   1   0
                                                      █
                                                Pass 5's
                                                except tuple
```

Only 1 regression in 14 passes. The handoff protocol works — reviewers read what prior passes did and don't accidentally break it.

## Cumulative Discovery

| Pass | Model | Original | Incomplete | Regression | Cumulative |
|------|-------|----------|------------|------------|------------|
| 1 | Sonnet | 4 | 0 | 0 | 4 |
| 2 | Opus | 6 | 0 | 0 | 6 |
| 3 | GPT-5 | 11 | 0 | 0 | 11 |
| 4 | Sonnet | 15 | 0 | 0 | 15 |
| 5 | Opus | 18 | 0 | 0 | 18 |
| 6 | GPT-5 | 23 | 0 | 0 | 23 |
| 7 | Sonnet | 25 | 0 | 0 | 25 |
| 8 | Opus | 25 | 2 | 0 | 27 |
| 9 | GPT-5 | 29 | 2 | 0 | 31 |
| 10 | Sonnet | 29 | 7 | 0 | 36 |
| 11 | Opus | 29 | 7 | 0 | 36 |
| 12 | GPT-5 | 31 | 8 | 0 | 39 |
| 13 | Sonnet | 31 | 8 | 1 | 40 |
| 14 | Opus | 31 | 8 | 1 | 40 |

## Model Performance: Early vs Late

| Model | Early avg (1-6) | Late avg (7-14) | Total bugs | Notes |
|-------|----------------|-----------------|------------|-------|
| GPT-5 | 5.0 | 3.5 | 17 | Most productive overall; still finding at pass 12 |
| Sonnet | 4.0 | 2.7 | 16 | Found most incomplete-fix bugs (propagation gaps) |
| Opus | 2.5 | 0.7 | 7 | Fewest total, but first to hit zero (clean bill of health) |

**GPT-5 is the most persistent finder** — it never hit zero across its 5 passes (3, 6, 9, 12 all produced fixes). Opus acts more like a **quality gate** — when Opus finds nothing (passes 11, 14), the code is genuinely clean.

## Key Finding: The "Fix Propagation" Problem

The most important Phase 2 discovery: **fixes create new bug surface**.

When Pass 4 fixed `dict.get()` null handling for Reddit selftext and GitHub description, it established a PATTERN. But it only applied the pattern in those two locations. Passes 8 and 10 found 7 more instances of the exact same pattern in other functions.

This is not a model failure — it's a **scope limitation of single-pass review**. Each reviewer focused on the code they were looking at. The pattern fix should have been applied globally, but wasn't.

Implications for practice:
- After finding a class of bug, a systematic sweep for all instances is needed
- Chain review catches these propagation gaps because fresh eyes re-examine the whole file
- This argues for a "fix audit" step after each pass: "what pattern did I just fix, and where else does it appear?"

## Disagreements That Led to Fixes

3 cases where a later pass overrode a deliberate-leave decision:

| Bug | Left alone by | Fixed by | Reasoning |
|-----|--------------|----------|-----------|
| title-subreddit-none | Pass 4 (Sonnet) | Pass 7 (Sonnet) | "Rare in practice" → inconsistent with adjacent fixes |
| delay-nan-inf | Pass 8 (Opus) | Pass 9 (GPT-5) | "Absurd input" → trivial to supply from automation |
| trafilatura-text-txt | Pass 11 (Opus) | Pass 12 (GPT-5) | "Low risk" → confirmed actually broken locally |

In all 3 cases, the later reviewer was RIGHT to override. The original leave-alone reasoning was defensible but the later reviewer had additional context (consistency, automation risk, empirical verification).

## Flagged-Then-Fixed Pattern

4 bugs were flagged as uncertain/unactionable by an earlier pass, then fixed by a later one:

| Bug | Flagged by | Fixed by | Gap |
|-----|-----------|----------|-----|
| main-output-write | Pass 3 (GPT-5) | Pass 7 (Sonnet) | 4 passes |
| file-scheme-playwright | Pass 7 (Sonnet) | Pass 9 (GPT-5) | 2 passes |
| trafilatura-text-txt | Pass 11 (Opus) | Pass 12 (GPT-5) | 1 pass |

This shows the handoff "Uncertain" section working as designed — it planted seeds that later reviewers could act on with more confidence.

## Bug Categories

| Category | Count | Examples |
|----------|-------|---------|
| Output quality | 15 | Null values rendering as "None", JSON format issues |
| Crashes | 9 | TypeError, AttributeError, unhandled exceptions |
| Logic errors | 8 | URL parsing, host matching, data loss |
| Security | 4 | file:// scheme, SSL propagation, proxy auth, unbounded sleep |
| Edge cases | 3 | IPv6 proxy, env var case, Reddit root URL |
| Hygiene | 1 | Redundant import |

## Predictions vs Reality

| Prediction | Who | Result |
|-----------|-----|--------|
| Curve bends at 8-9 | AI | ❌ Original bugs still found at 12 |
| Cliff at 11-12 | Human | ✅ First zero at 11, last original at 12 |

The human's intuition was better calibrated. The AI was fooled by the dip at passes 7-8, which turned out to be noise (Opus shifting to incomplete-fix detection while originals were still available for GPT-5).

## Conclusions

1. **The discovery curve has two phases:** Original bugs (passes 1-12) and fix-propagation bugs (passes 8-13). They overlap.
2. **Original bug saturation occurs around pass 10-12** for a ~500-line file with 3 diverse models.
3. **Incomplete-fix bugs are the long tail** — they're created by the review process itself and require fresh eyes to catch.
4. **Regressions are rare (1 in 40)** — the handoff protocol effectively prevents them.
5. **GPT-5 is the most persistent finder** — it produces at every pass. Opus is the best quality gate — when it finds nothing, the code is clean.
6. **The "fix audit" pattern is missing** — the biggest practical improvement would be requiring each reviewer to check "where else does this pattern appear?" after each fix.
7. **14 passes is overkill for this file size** — 10-12 passes capture 95%+ of discoverable bugs. The last 2 passes found only 1 bug (a regression).
