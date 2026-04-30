# Method

## Experiment Design

**Subject:** `fetch_page.py` — a ~400-line CLI web scraping tool (Python, httpx + trafilatura + Playwright fallback, designed for Windows corporate proxy environments).

**Pre-experiment state:** The scraper had already been through 4 independent review passes before the experiment began:
1. Cold Sonnet review
2. Warm Sonnet review (with warm-v4 onboarding)
3. Warm Opus review (with warm-v4 onboarding)
4. Permissive GPT-5 review ("find anything, don't hold back")

The experiment tested whether model ORDER in a sequential chain matters — using a codebase that had already been substantially reviewed.

## Models

| ID | Model | Version | Alias |
|----|-------|---------|-------|
| gpt5 | GPT-5.4 | gpt-5.4 | "GPT-5" |
| sonnet | Claude Sonnet | 4.6 | "Sonnet" |
| opus | Claude Opus | 4.6 | "Opus" |

## Permutations

All 3! = 6 orderings of 3 models:

| Code | Chain | Pass 1 | Pass 2 | Pass 3 |
|------|-------|--------|--------|--------|
| g-s-o | GPT5→Sonnet→Opus | GPT-5.4 | Sonnet 4.6 | Opus 4.6 |
| g-o-s | GPT5→Opus→Sonnet | GPT-5.4 | Opus 4.6 | Sonnet 4.6 |
| s-g-o | Sonnet→GPT5→Opus | Sonnet 4.6 | GPT-5.4 | Opus 4.6 |
| s-o-g | Sonnet→Opus→GPT5 | Sonnet 4.6 | Opus 4.6 | GPT-5.4 |
| o-g-s | Opus→GPT5→Sonnet | Opus 4.6 | GPT-5.4 | Sonnet 4.6 |
| o-s-g | Opus→Sonnet→GPT5 | Opus 4.6 | Sonnet 4.6 | GPT-5.4 |

Total: 18 review passes.

## Execution

### Wave structure

Passes were executed in 3 waves to manage dependencies:

- **Wave 1:** All 6 first-pass agents launched in parallel (each model reviews the unmodified scraper independently)
- **Wave 2:** All 6 second-pass agents launched in parallel (each reads the handoff from wave 1)
- **Wave 3:** All 6 third-pass agents launched in parallel (each reads the full handoff from waves 1+2)

### Platform

All agents were launched via GitHub Copilot CLI's `task` tool as `general-purpose` sub-agents with explicit model selection.

### Starting state

Each permutation received an identical copy of `fetch_page.py` (the post-4-review version). All 6 copies were byte-identical at experiment start.

## The Handoff Protocol

This is the key methodological innovation.

### Problem it solves

In naive sequential review, later agents override earlier agents' deliberate decisions without knowing they were deliberate. An agent that chose NOT to fix something (for good reasons) has that decision silently reversed by the next agent who sees the same issue surface-level.

### Solution

Each reviewer writes a structured `handoff.md` containing:

```markdown
## Pass N: [Agent Name] ([Model])

### Changes Made
- [each change with reasoning]

### Deliberately Left Alone
- **[item]**: [why it was seen but not fixed]

### Disagreements with Prior Passes
- **[item]**: [what was overridden and why]

### Uncertain
- **[item]**: [what felt off but wasn't actionable]
```

The next reviewer reads the handoff BEFORE reviewing the code. They can still override — but must do so consciously, not accidentally.

### Prompt template (Pass 1)

```
You are [Name], a Python software engineer. You're the FIRST reviewer 
in a chain review of a web scraping utility.

The file to review: [path to fetch_page.py]

Context: ~400 line CLI scraper, Windows corporate proxy, httpx + 
trafilatura + Playwright fallback.

Take your time. Your uncertainty is useful.

After reviewing:
1. Make changes directly to the file.
2. Write handoff.md with the sections above.
```

### Prompt template (Pass 2+)

```
You are [Name], a Python software engineer. You're the [SECOND/FINAL] 
reviewer in a chain review of a web scraping utility. [One/Two] 
reviewer(s) [has/have] already been through this code.

IMPORTANT: Before reviewing, read the handoff from the prior 
reviewer(s) at: [path to handoff.md]

It tells you what they changed and — crucially — what they deliberately 
left alone and why. Don't re-litigate their deliberate decisions unless 
you have a specific reason to disagree.

[same context and output format]
```

## Bug Classification

Each bug observation was classified as:
- **fixed** (found=1): Agent identified the issue AND applied a fix to the code
- **flagged** (found=-1): Agent identified the issue but chose not to fix it (with reasoning)
- **not_found** (found=0): Agent did not mention or address this issue

Bug IDs were assigned post-hoc by the orchestrator based on the nature of the finding. The same underlying issue found independently by different agents receives the same bug_id.

## Data Collection

- `chain_reviews` table: 18 rows (one per pass), tracking changes_made, left_alone, uncertain, disagreements counts
- `chain_bugs` table: 77 rows (one per bug×chain×pass observation), tracking found status and notes
- Raw handoff files preserved in `chains/*/handoff.md`

## Limitations

1. **N=1 codebase.** All findings are from a single ~400-line Python CLI tool. Patterns may not generalize to other languages, architectures, or scales.
2. **N=2 per model-position.** Each model appears exactly twice in each position. Position sensitivity findings are suggestive, not statistically proven.
3. **No control for non-determinism.** GPT-5 showed different results across runs on identical code. Without 5+ replications per condition, we cannot separate model non-determinism from position effects.
4. **Post-hoc bug classification.** Bug IDs were assigned by the orchestrator after reviewing all results. Different orchestrators might classify differently.
5. **Cost not tracked.** Input/output tokens per agent were not recorded. Opus is estimated 3-5× more expensive per pass than Sonnet.
6. **Handoff quality varies.** Some handoffs were richer than others. This is an uncontrolled variable.
7. **Pre-reviewed code.** The starting scraper had already been through 4 review passes. A fresh codebase might show different patterns.
