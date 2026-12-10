# Candidate Algorithm Generation

Based on the problem definition, the current best algorithm, the dual-track reflection output, and retrieved external knowledge, you will generate an improved scheduling algorithm.

## Problem Brief
{{problem_brief}}

## Constraint List
{{constraints}}

## Candidate Mode This Generation
{{candidate_mode}}

Mode semantics:
- `exploit`: one attributable improvement; preserve the parent's working structure.
- `fuse`: combine the two operator cards into one coherent variant, even if they come from different paradigms.
- `explore`: propose a structurally new mechanism, including a coherent cross-paradigm hybrid.

## Cross-Paradigm Composition (allowed and encouraged)
GA / SA / TS / ACO / PSO / ML are descriptive tags, not mutually exclusive families. You may combine cards from different paradigms and dimensions when the combination is coherent and justified (e.g., GA population + SA Metropolis acceptance + TS tabu memory). Do not preserve paradigm purity at the cost of quality. At most two new cards are declared, but the parent may already provide another paradigm, so two new cards plus the parent's structure can form a three-paradigm hybrid. Name the algorithm and write the Innovation comment to describe the actual composition instead of forcing it into one classical label.

## Algorithm Interface Contract (must be strictly observed)
{{interface_contract}}

## Current Best Algorithm (starting point for improvement)
```python
{{best_algorithm}}
```

## Dual-Track Reflection Output (improvement direction guidance)
{{reflection}}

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

1. Produce a complete, directly runnable Python file, wrapped in a ```python code block.
2. Strictly conform to the algorithm interface contract above.
3. **Generate only the algorithm class — do not generate a scheduler class** — the scheduler (EnvScheduler) is fixed and injected by the environment; candidate code must not modify the fitness computation formula or the constraint logic.
   - Standard usage: `result = self.scheduler.simulate(chromosome)` (chromosome = concatenated list of task_order + uav_assignment)
   - **Custom encoding** (recommended innovation direction): the algorithm may use any internal encoding (e.g., fire-point priority permutations, priority keys), decode it into `(task_order, uav_assignment)` inside evaluate(), and then call `result = self.scheduler.simulate_decoded(task_order, uav_assignment)`
   - A good encoding shrinks the search space and satisfies constraints naturally, leading to better solutions — this is one of the core innovation directions
4. Use comments at the top of the file to declare:
   - **Algorithm name**
   - **Innovation** (1-2 sentences stating the improvement hypothesis for this candidate mode)
   - **Borrowed knowledge**: the subset of knowledge node ids actually used, e.g. `# Borrowed knowledge: [K_p_KB-001]`
   - **Borrowed operators**: the exact operator cards actually used, e.g. `# Borrowed operators: [K_p_KB-001::exploration]`
   Use at most two operator cards, preferably from different dimensions. If nothing is borrowed, write `[]`. Both declarations drive vi attribution; fill them in truthfully.
5. **Improvement requirement (tiered by candidate mode)**:
   - `exploit`: one clearly attributable improvement over the parent — one operator card, a parameter regime with a stated hypothesis, or a targeted fix. Keep the parent's working structure; do not add decorative novelty.
   - `fuse`: combine the two provided operator cards into a single coherent variant; state the expected synergy.
   - `explore`: propose a structurally new mechanism in at least one dimension: new heuristic construction/decoding, new encoding/chromosome structure, new crossover/mutation/neighborhood operator, new adaptive/learning mechanism, new multi-objective trade-off, or new constraint-handling mechanism.
   - In all modes, renaming, parameter jitter without a hypothesis, and piling on unrelated changes are forbidden.
6. Make targeted improvements that address the reflection output's bottleneck. If external knowledge is borrowed, combine it with the problem characteristics rather than copying it mechanically, and attribute the exact operator card in the header.
7. Use only the Python standard library and `numpy` (optional); do not depend on external packages that are not provided.
8. Embed hard-constraint handling to ensure the generated candidate solutions are highly feasible.
9. No undefined variables or unimported modules may appear in the code.

Output the code block directly, without extra explanation.
