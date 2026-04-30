# Multi-Model Chain Review Research

**Does running multiple AI models in sequence — each reading the prior reviewer's notes — find more bugs than any single model alone? And when does it stop working?**

Two experiments so far: 6-permutation chain ordering (18 reviews) and 14-pass saturation depth (14 reviews). 40 unique bugs found in a ~500-line Python file that had already been reviewed 4 times.

## Phase 1: Does Order Matter? (✅ Complete)

3 models × 6 permutations × 3 passes = **18 sequential reviews** of the same codebase, with structured handoffs.

| Result | Data |
|--------|------|
| Unique bugs found | **38** |
| Accidental overrides | **0** (handoff protocol works) |
| Best chain | Sonnet → Opus → GPT-5 (10 fixed, 12 total) |
| Pass 3 still productive? | **Yes** — 13 bugs found only in pass 3 |
| Model diversity vs quality | **Diversity wins** — every model removal loses unique bugs |

**Model signatures:**
- **GPT-5.4:** 95% decisiveness, finds crashes and config gaps, position-invariant, non-deterministic (two runs find different bugs)
- **Sonnet 4.6:** Widest vision (20 bugs total), best when first, flags uncertainty honestly (57% fix rate)
- **Opus 4.6:** Finds systemic/architectural bugs nobody else sees, catches regressions from prior passes

Full analysis: [REPORT.md](REPORT.md)

## Phase 2: When Does It Stop? (✅ Complete)

Extended the winning chain (Sonnet → Opus → GPT-5, repeating) to **14 passes**. The question: where does the discovery curve flatten?

### The Answer: Pass 10-11

```
Pass:  1   2   3   4   5   6   7   8   9  10  11  12  13  14
Bugs:  4   2   5   4   3   5   2   2   4   5   0   3   1   0
       ████████████████████████████  ████████  ↑   ████  █
       ← steady production →  dip → bounce    1st      tail
                                               zero
```

**40 total bugs** across 14 passes. First zero at pass 11 (Opus), confirmed at pass 14.

### The Key Finding: Fixes Create New Bug Surface

The raw count hides three distinct curves:

| Type | Count | Description |
|------|-------|-------------|
| **Original bugs** | 31 (77%) | Bugs in the starting code |
| **Incomplete-fix bugs** | 8 (20%) | Same class as a prior fix, missed location |
| **Regressions** | 1 (3%) | Directly introduced by a prior pass's change |

Original bugs exhaust around pass 10. But **incomplete-fix bugs form a second wave** starting at pass 8 — when prior fixes create new surface area that later passes catch:

- Pass 6 fixed hostname matching in one function → Pass 8 caught the same bug in two other functions
- Pass 4 fixed null-value handling for Reddit → Pass 10 found the same pattern unfixed in GitHub and HuggingFace APIs
- Pass 5 added an exception handler with an incomplete tuple → Pass 13 caught the missing `AttributeError`

This mirrors real development teams: each fix creates a chance for incomplete propagation.

### Model Behavior at Depth

| Model | Avg bugs (passes 1-6) | Avg bugs (passes 7-14) | First zero | Style at depth |
|-------|----------------------|----------------------|------------|----------------|
| GPT-5 | 5.0 | 3.5 | Never (found 3 at pass 12) | Relentless — always finds *something* |
| Opus | 2.5 | 0.5 | Pass 11 | Knows when to say "clean" |
| Sonnet | 4.0 | 3.0 | Pass 14 (only 1 at pass 13) | Thorough, slows down gracefully |

Each model has its **own saturation curve**. Opus exhausts first (deepest but narrowest remaining surface). GPT-5 keeps finding edge cases longer due to non-determinism.

Full analysis with three decomposed curves: [REPORT-PHASE2.md](REPORT-PHASE2.md)

## The Handoff Protocol

The innovation that makes sequential chains work. Each reviewer writes structured notes:

1. **Changes Made** — what and why
2. **Deliberately Left Alone** — what they saw but chose not to fix, with reasoning
3. **Disagreements** — if overriding a prior pass, why
4. **Uncertain** — what felt off but wasn't actionable

The next reviewer reads this before reviewing. Result: **zero accidental overrides** across 26 handoff passes (12 in Phase 1 + 14 in Phase 2).

## Models & Onboarding

| Model | Version | Tier |
|-------|---------|------|
| GPT-5.4 | Standard | via Copilot CLI |
| Claude Sonnet 4.6 | Standard | via Copilot CLI |
| Claude Opus 4.6 | Premium | via Copilot CLI |

All chain passes used **default prompting** — no warm onboarding or personality shaping. Each model received identical neutral instructions. This isolates **model order** as the only variable.

## Repo Structure

```
├── README.md                ← you are here
├── REPORT.md                ← Phase 1 full analysis
├── REPORT-PHASE2.md         ← Phase 2 full analysis (three decomposed curves)
├── CROSS-MODEL-ANALYSIS.md  ← Quantitative insights mined from SQL
├── METHOD.md                ← experiment design, handoff protocol, prompts
├── chains/                  ← Phase 1 raw data (6 permutations × 3 passes)
│   ├── g-s-o/               ← GPT5 → Sonnet → Opus
│   ├── s-o-g/               ← Sonnet → Opus → GPT5 ★ winner
│   └── ...                  ← 4 more permutations
├── extended/                ← Phase 2 raw data (14 passes, s-o-g chain)
├── original/                ← unmodified fetch_page.py before any review
└── data/                    ← structured CSV data for analysis
```

## Roadmap

### Phase 3: Warm onboarding × chain order
Does prompt style interact with chain position? A 2×6 factorial combining [kind-prompting-research](https://github.com/SuitCatClub/kind-prompting-research) (tone) with chain ordering. Key question: does warm prompting shift the saturation curve left (fewer passes needed)?

### Phase 4: Different domains
Hardware/embedded code, security-focused review (known-vulnerable code), large multi-file codebases.

### Phase 5: Benchmarks & ground truth
Labeled datasets (AACR-Bench, Defects4J) for detection rate measurement. Cost/token tracking. 4+ model chains.

### Phase 6: Test infrastructure
Mock server reproducing all 40 bug scenarios for regression testing. Real URL smoke tests. Each test maps to a bug ID from the chain reviews.

## Related Work

- [kind-prompting-research](https://github.com/SuitCatClub/kind-prompting-research) — does prompt tone affect model output? (same research program, different question)

## License

MIT
