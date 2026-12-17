"""
kares_workflow.designer — 设计规格提案（生成端第一阶段）。

把"候选 = 一次生成整份代码"拆成"先出设计规格，再落代码"：
- 规格只描述机制与预算，不给代码，token 成本远低于整份实现
- 规格可被静态验证（design_verifier），在设计期就过滤掉不可行方案，
  避免把一次完整评测预算花在注定失败的候选上
- 规格的六个维度直接复用 config.OPERATOR_CARD_DIMENSIONS，保证设计坐标系
  与 vi 的归因维度一致
"""
import json
import os
import re
from typing import Any, Dict, List, Optional

from . import config
from .llm_client import LLMClient
from .problem_loader import ProblemLoader
from .trace import record_event

# 设计维度与 operator card 维度共用一套坐标系
SPEC_DIMENSIONS = tuple(config.OPERATOR_CARD_DIMENSIONS)


def _extract_json(text: str) -> Optional[Dict]:
    """从 LLM 输出里抽取第一个 JSON 对象（容忍代码围栏与前后缀文本）。"""
    if not text:
        return None
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(1))
        except Exception:
            pass
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        return None
    s = m.group(0)
    try:
        return json.loads(s)
    except Exception:
        for end in range(len(s), 0, -1):
            try:
                return json.loads(s[:end])
            except Exception:
                continue
    return None


def _render_cards(cards: List[Dict], max_chars_per_card: int = 500,
                  max_cards: int = 8) -> str:
    """把检索到的算子卡片渲染成可读清单（带 card_id，供规格声明借用）。"""
    lines = []
    for c in cards[:max_cards]:
        text = (c.get("text") or "").replace("\n", " ")
        lines.append(f"- {c.get('card_id')} [{c.get('dimension')}|{c.get('paradigm')}]: "
                     f"{text[:max_chars_per_card]}")
    return "\n".join(lines) if lines else "(no operator cards available)"


class Designer:
    """生成候选设计规格。"""

    def __init__(self, llm: LLMClient, problem: ProblemLoader,
                 out_dir: Optional[str] = None):
        self.llm = llm
        self.problem = problem
        self.out_dir = out_dir

    def propose(self, *, parent_code: str, reflection_text: str,
                knowledge_text: str, forbidden_patterns: str,
                gen: int, candidate_mode: str,
                retrieved_cards: List[Dict],
                feedback: Optional[str] = None) -> Optional[Dict]:
        """产出设计规格 dict；解析失败返回 None。"""
        tmpl = self.problem.load_prompt_template("design", "design_spec.md")
        if not tmpl:
            return None
        prompt = self.problem.render_prompt(
            tmpl,
            best_algorithm=(parent_code or "")[:6000],
            reflection=reflection_text or "",
            knowledge=knowledge_text or "",
            forbidden_patterns=forbidden_patterns or "",
            candidate_mode=candidate_mode or "exploit",
            operator_cards=_render_cards(retrieved_cards),
            feedback=feedback or "(none)",
        )
        messages = [
            {"role": "system", "content": (
                "You are an algorithm design architect. You specify designs, not code. "
                "Output strictly one JSON object.")},
            {"role": "user", "content": prompt},
        ]
        raw = self.llm.chat_json(messages, role="design")
        spec = _extract_json(raw)
        if not spec:
            record_event("design_parse_failed", gen=gen, chars=len(raw or ""))
            return None
        spec.setdefault("dimensions", {})
        spec.setdefault("borrowed_cards", [])
        spec.setdefault("budget_plan", {})
        spec["_gen"] = gen
        spec["_mode"] = candidate_mode
        return spec

    def save(self, spec: Dict, gen: int, cidx: int) -> Optional[str]:
        """把规格落盘到 outputs/<run>/designs/，供事后分析（论文用）。"""
        if not self.out_dir or not spec:
            return None
        try:
            os.makedirs(self.out_dir, exist_ok=True)
            path = os.path.join(self.out_dir, f"design_gen{gen:03d}_c{cidx}.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(spec, f, ensure_ascii=False, indent=2)
            return path
        except Exception:
            return None


def spec_to_prompt_block(spec: Optional[Dict]) -> str:
    """规格 → 注入代码生成 prompt 的文本块（无规格时返回空串，保持 v1 行为）。"""
    if not spec:
        return ""
    lines = ["[Design specification — implement exactly this design]",
             f"Name: {spec.get('design_name', '(unnamed)')}",
             f"Paradigm: {spec.get('paradigm', 'unspecified')}"]
    dims = spec.get("dimensions") or {}
    for dim in SPEC_DIMENSIONS:
        val = dims.get(dim)
        if val:
            lines.append(f"- {dim}: {val}")
    budget = spec.get("budget_plan") or {}
    if budget:
        lines.append(
            "Budget plan: population_size={p}, generations={g}, extra_evals={e} "
            "({r})".format(p=budget.get("population_size"),
                           g=budget.get("generations"),
                           e=budget.get("extra_evals", 0),
                           r=budget.get("rationale", "")))
    cards = spec.get("borrowed_cards") or []
    if cards:
        lines.append("Borrowed operator cards: " + ", ".join(cards))
    fails = spec.get("expected_failure_modes") or []
    if fails:
        lines.append("Known failure modes to guard against: " + "; ".join(fails))
    invariants = spec.get("invariants") or []
    if invariants:
        lines.append("Invariants that must hold in code: " + "; ".join(invariants))
    return "\n".join(lines)
