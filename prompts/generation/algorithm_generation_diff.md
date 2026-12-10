# Candidate Algorithm Generation (Diff Mode — SEARCH/REPLACE Incremental Improvement)

Based on the problem definition, the current best algorithm, the dual-track reflection output, and retrieved external knowledge, you will make incremental improvements to the current best algorithm.
You **must not output complete code**; output only SEARCH/REPLACE patch blocks.

## Problem Brief
{{problem_brief}}

## Constraint List
{{constraints}}

## Algorithm Interface Contract (must be strictly observed)
{{interface_contract}}

## Current Algorithm to Modify (patches will be applied on this base)
```python
{{best_algorithm}}
```

## Improvement Plan (must be implemented via SEARCH/REPLACE; do not deviate)
{{reflection}}

## Candidate Mode This Generation
{{candidate_mode}}

Mode semantics:
- `exploit`: one attributable improvement; preserve the parent's working structure.
- `fuse`: combine the two operator cards into one coherent variant, even if they come from different paradigms.
- `explore`: propose a structurally new mechanism, including a coherent cross-paradigm hybrid.

## Cross-Paradigm Composition (allowed and encouraged)
GA / SA / TS / ACO / PSO / ML are descriptive tags, not mutually exclusive families. You may combine cards from different paradigms and dimensions when the combination is coherent and justified (e.g., GA population + SA Metropolis acceptance + TS tabu memory). Do not preserve paradigm purity at the cost of quality. At most two new cards are declared, but the parent may already provide another paradigm, so two new cards plus the parent's structure can form a three-paradigm hybrid. Name the algorithm and write the Innovation comment to describe the actual composition instead of forcing it into one classical label.

## Retrieved External Knowledge (may be borrowed; sources must be attributed)
{{knowledge}}

## Operator Cards (structured, composable)
The retrieved knowledge is presented as operator cards identified by `<node_id>::<dimension>`. Dimensions: `encoding` / `construction` / `exploitation` / `exploration` / `adaptation` / `constraint`. The paradigm (GA/SA/TS/PSO/ACO/ML) is a descriptive tag, not a constraint; cross-paradigm cards may be combined. Use at most two cards, preferably from different dimensions, and declare the exact cards in the header:
`# Borrowed operators: [K_p_KB-001::exploration, K_p_KB-007::adaptation]`

## Knowledge Node IDs Hit by This Retrieval (any borrowed subset must be declared in the top-of-file comment)
{{knowledge_ids}}

## Forbidden Patterns (known failure structures; must not be reproduced)
{{forbidden_patterns}}

## Generation Requirements

1. **Output SEARCH/REPLACE blocks only** — no complete code and no ```python code blocks. Each SEARCH must be copied **verbatim** from the "Current Algorithm to Modify" above (with exact indentation).
2. Strictly conform to the algorithm interface contract above.
3. **Use one SEARCH/REPLACE block to update the top-of-file comment** — "Algorithm name", "Innovation", "Borrowed knowledge", and "Borrowed operators" — to this generation's new values; otherwise the new candidate cannot be recognized. The new algorithm name should directly reflect this generation's core improvement, and the innovation comment must state the improvement hypothesis (1-2 sentences). Declare:
   - `# Borrowed knowledge: [K_p_KB-001]` — the subset of node ids actually used.
   - `# Borrowed operators: [K_p_KB-001::exploration]` — the exact operator cards actually used; at most two, preferably from different dimensions.
   If nothing is borrowed, write `[]`. Both declarations drive vi attribution; fill them in truthfully.
4. **Improvement requirement (tiered by candidate mode)**:
   - `exploit`: one clearly attributable improvement over the parent — one operator card, a parameter regime with a stated hypothesis, or a targeted fix. Keep the parent's working structure; do not add decorative novelty.
   - `fuse`: combine the two provided operator cards into a single coherent variant; state the expected synergy.
   - `explore`: propose a structurally new mechanism in at least one dimension: new heuristic construction/decoding, new encoding/chromosome structure, new crossover/mutation/neighborhood operator, new adaptive/learning mechanism, new multi-objective trade-off, or new constraint-handling mechanism.
   - In all modes, renaming, parameter jitter without a hypothesis, and piling on unrelated changes are forbidden.
5. Make targeted improvements that address the reflection output's bottleneck. If external knowledge is borrowed, combine it with the problem characteristics rather than copying it mechanically, and attribute the exact operator card in the header.
6. Make minimal, targeted changes; preserve all interfaces, variable names, and compatibility constraints; do not break the existing correct algorithmic structure.
7. Use only the Python standard library and `numpy` (optional); do not depend on external packages that are not provided; no undefined variables or unimported modules.
8. Multiple independent modifications may be proposed; arrange the SEARCH/REPLACE blocks sequentially, with no other text between blocks.

Output the SEARCH/REPLACE blocks directly, without extra explanation.
