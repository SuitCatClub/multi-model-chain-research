# multi-model-chain-research

**Does the order of AI models in a sequential review chain affect what bugs are found?**

An empirical experiment: 3 models × 6 permutations × 3 passes = 18 reviews of the same codebase, with structured handoffs between each pass.

## The Question

When multiple AI models review code sequentially (each reading the prior reviewer's notes), does:
- The **order** matter?
- The **handoff protocol** prevent accidental overrides?
- A **third reviewer** still find new bugs?
- Each model have **blind spots** the others cover?

## Key Findings

| Finding | Evidence |
|---------|----------|
| **38 unique bugs** found across 6 chains | From a tool already reviewed 4× prior |
| **Order matters** — Sonnet→Opus→GPT-5 wins | 10 fixed, 12 total (best of 6 permutations) |
| **Zero accidental overrides** across 12 handoff passes | "Deliberately Left Alone" section is the key innovation |
| **Pass 3 found 13 new bugs** | Including security and crash bugs — not diminishing returns |
| **Every model removal loses unique bugs** | No two models share a blind spot |
| **Model diversity > model quality** | Running 3 different models beats running 1 model 3× |

## Models Tested

| Model | Role | Signature |
|-------|------|-----------|
| GPT-5.4 | The Doer | 95% decisiveness, finds crashes, position-invariant |
| Claude Sonnet 4.6 | The Scout | Widest vision (20 bugs), 57% decisiveness, best when first |
| Claude Opus 4.6 | The Architect | Finds systemic bugs nobody else sees, catches regressions |

### Onboarding

All 18 chain passes used **default prompting** — no warm onboarding or personality shaping. Each model received identical, neutral instructions: review the code, follow the handoff protocol, write structured notes.

This was deliberate. The experiment isolates **model order** as the variable. Adding warm-v4 onboarding (see [kind-prompting-research](https://github.com/SuitCatClub/kind-prompting-research)) would introduce a confound — we wouldn't know if results came from ordering or prompt style.

The **pre-experiment** baseline reviews (before the chain experiment began) did use mixed onboarding:

| Pre-experiment pass | Model | Onboarding |
|---------------------|-------|------------|
| 1 | Claude Sonnet 4.6 | Default (cold) |
| 2 | Claude Sonnet 4.6 | Warm v4 |
| 3 | Claude Opus 4.6 | Warm v4 |
| 4 | GPT-5.4 | Permissive ("find anything, don't hold back") |

A follow-up experiment combining chain ordering × onboarding style would test whether warm prompting amplifies or dampens the model specialization patterns we found.

## Repo Structure

```
├── README.md              ← you are here
├── REPORT.md              ← full analysis (8 sections, all data tables)
├── METHOD.md              ← experiment design, handoff protocol, prompts used
├── chains/                ← raw experiment data
│   ├── g-s-o/             ← GPT5 → Sonnet → Opus
│   │   ├── fetch_page.py  ← final state after 3 passes
│   │   └── handoff.md     ← all 3 pass notes
│   ├── g-o-s/             ← GPT5 → Opus → Sonnet
│   ├── s-g-o/             ← Sonnet → GPT5 → Opus
│   ├── s-o-g/             ← Sonnet → Opus → GPT5 ★ winner
│   ├── o-g-s/             ← Opus → GPT5 → Sonnet
│   └── o-s-g/             ← Opus → Sonnet → GPT5
├── original/              ← the unmodified fetch_page.py before any chain
└── data/                  ← structured data for analysis
    └── bugs.csv           ← all 77 bug observations across 18 passes
```

## The Handoff Protocol

The key innovation that made sequential chains work:

Each reviewer writes a `handoff.md` with:
1. **Changes Made** — what and why
2. **Deliberately Left Alone** — what they saw but chose not to fix, with reasoning
3. **Disagreements** — if they overrode a prior pass, why
4. **Uncertain** — what felt off but wasn't actionable

The next reviewer reads this before reviewing. They can still override — but must do so consciously, not accidentally.

**Result:** Zero accidental overrides across 12 pass-2/3 reviews.

## Roadmap

### Phase 1: Chain order (✅ complete)
Does the order of models in a sequential review chain affect outcomes? **Yes.** Sonnet→Opus→GPT-5 wins. Model diversity beats model quality. Pass 3 still finds new bugs. See [REPORT.md](REPORT.md).

### Phase 2: Saturation depth (✅ complete)
Extended the winning chain (s-o-g) to 14 passes. **40 bugs found total** — original bugs saturate at pass 10-11, but incomplete-fix bugs form a second wave through pass 13. Key finding: **fixes create new bug surface** (propagation gaps). Human predicted saturation at 11-12 — correct. See [REPORT-PHASE2.md](REPORT-PHASE2.md).

### Phase 3: Warm onboarding × chain order
**Does prompt style interact with chain position?** A 2×6 factorial experiment:
- **Factor A:** Onboarding style — default (cold) vs [warm-v4](https://github.com/SuitCatClub/kind-prompting-research) (kind prompting with personality shaping)
- **Factor B:** Chain order — all 6 permutations

Questions to answer:
- Does warm prompting make Sonnet more decisive (currently 57% vs GPT-5's 95%)?
- Does it change Opus's architectural focus or make it more/less likely to flag vs fix?
- Does warm-first vs cold-first affect the tone cascade through the handoff chain?
- Is there an interaction between onboarding style and position sensitivity (Sonnet is position-sensitive, GPT-5 is not)?

This directly bridges our two research tracks: [kind-prompting-research](https://github.com/SuitCatClub/kind-prompting-research) (prompt tone) and this repo (chain ordering).

### Phase 4: Different domains
- **Hardware / embedded code** — do model blind spots shift when the domain is register manipulation, timing, and memory-mapped I/O?
- **Security-focused review** — feed known-vulnerable code (e.g., OWASP Juice Shop, CWE examples) where ground truth exists, and measure detection rate per chain order.
- **Large codebases** — scale from a single 400-line file to multi-file projects (1K–10K+ lines) to test whether handoff protocols hold under real-world complexity.

### Phase 5: Benchmarks & ground truth
- **Run against labeled datasets** (e.g., AACR-Bench, Defects4J) where the bugs are known — move from "how many bugs did we find?" to "what percentage of real bugs did each chain catch?"
- **Cost / token tracking per chain** — measure ROI so teams can decide which permutations are worth the spend.
- **Test 4+ model chains** — add a fourth model (e.g., Gemini, Grok) to see if diversity benefits keep scaling.

## Related Work

- [kind-prompting-research](https://github.com/SuitCatClub/kind-prompting-research) — does prompt tone affect model output? (same research program, different question)

## License

MIT
