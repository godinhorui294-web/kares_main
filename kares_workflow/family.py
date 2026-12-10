"""
kares_workflow.family — algorithm-family classification (GA / SA / TS / ...).

Purpose: make the outer search loop's family trajectory visible and protect
family diversity in the pool. A recurring failure mode of LLM-driven
algorithm discovery is that every candidate converges to one family
(typically GA) regardless of the starting point, because the interface
contract, the elite parent sampling and the barrier's performance floor all
favor incremental edits to the incumbent. Tracking the family of every
candidate turns this from a suspicion into a measurable signal.

Classification is heuristic, not ontological: a small ordered rule set over
the algorithm name first (most reliable signal), then the code text. An
explicit `# Family: X` declaration in the top-of-file comment overrides the
heuristic — generated candidates are encouraged (but not required) to
declare it.
"""
import re
from typing import Optional

# Acronym alternatives are wrapped in (?-i:...) so the camel-case-aware look
# arounds (?<![A-Z])X(?![a-z]) keep their meaning under the case-insensitive
# search: "HybridPSOOptimizer" matches PSO while all-caps prefixes do not.
_RULES = [
    ("DE",  r"differential[\s_]?evolution|(?-i:(?<![A-Z])DE(?![a-z]))"),
    ("PSO", r"particle[\s_]?swarm|(?-i:(?<![A-Z])PSO(?![a-z]))"),
    ("ACO", r"ant[\s_]?colony|(?-i:(?<![A-Z])ACO(?![a-z]))"),
    ("ABC", r"artificial[\s_]?bee|(?-i:(?<![A-Z])ABC(?![a-z]))"),
    ("SA",  r"simulated[\s_]?annealing|anneal"),
    ("TS",  r"tabu"),
    ("VNS", r"variable[\s_]?neighbou?rhood"),
    ("ILS", r"iterated[\s_]?local[\s_]?search|(?-i:(?<![A-Z])ILS(?![a-z]))"),
    ("GA",  r"genetic|evolution|chromosome|crossover|soga|memetic|"
             r"differential[\s_]?mutation[\s_]?population|(?-i:(?<![A-Z])GA(?![a-z]))"),
    ("LS",  r"local[\s_]?search|hill[\s_]?climb|greedy|2[\s_]?opt|3[\s_]?opt|"
             r"neighbou?rhood[\s_]?search|large[\s_]?neighbou?rhood"),
]

_KNOWN_FAMILIES = {fam for fam, _ in _RULES} | {"other"}

_DECL_RE = re.compile(r"^\s*#\s*(?:algorithm\s+)?family\s*:\s*([A-Za-z]+)",
                      re.IGNORECASE | re.MULTILINE)


def _declare_family(code: str) -> Optional[str]:
    """Honor an explicit `# Family: X` declaration in the header comment."""
    head = "\n".join(code.splitlines()[:20])
    m = _DECL_RE.search(head)
    if not m:
        return None
    fam = m.group(1).upper()
    if fam in _KNOWN_FAMILIES:
        return fam
    return None


def classify_family(name: str = "", code: str = "") -> str:
    """Classify an algorithm into a metaheuristic family.

    name: algorithm/class name (most reliable signal, checked first).
    code: full source (checked second, used only when the name is silent).
    Returns one of the rule families or "other".
    """
    if code:
        declared = _declare_family(code)
        if declared:
            return declared
    name = name or ""
    for fam, pat in _RULES:
        if name and re.search(pat, name, re.IGNORECASE):
            return fam
    if code:
        for fam, pat in _RULES:
            if re.search(pat, code, re.IGNORECASE):
                return fam
    return "other"
