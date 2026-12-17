"""
kares_workflow.design_verifier — 设计规格验证（生成端第二阶段）。

两层，机械优先：
1. 机械层（不调用 LLM、可独立否决）：维度覆盖、借用卡片是否真的来自本次检索、
   预算算术是否与评测上限相容、是否触碰硬约束（改 scheduler / 外部依赖）
2. 语义层（可选，DESIGN_LLM_VERIFY）：核对"声称借用的算子"是否真的出现在设计里，
   输出结构化 implemented_cards 供机械比对，避免 LLM 只说 PASS

设计取舍：机械层必须能单独让规格 FAIL。否则语义层退化成"永远通过"的自评，
论文里的 verifier 精确率就无从谈起。
"""
import json
import re
from typing import Dict, List, Optional

from . import config
from .llm_client import LLMClient
from .problem_loader import ProblemLoader
from .trace import record_event

_BANNED_PATTERNS = (
    (r"modify\s+the\s+(fitness|scoring|scheduler)", "禁止修改环境调度器/评分逻辑"),
    (r"new\s+scheduler\s+class", "禁止自带调度器类"),
    (r"\b(import|from)\s+(scipy|torch|tensorflow|sklearn|pandas|cvxpy|ortools)\b",
     "只允许标准库与 numpy"),
    (r"open\s*\(\s*['\"][^'\"]*\.json", "设计里不应依赖读取实例文件（评测时才提供）"),
)


def _issue(severity: str, code: str, message: str) -> Dict:
    return {"severity": severity, "code": code, "message": message}


def verify_mechanical(spec: Dict, retrieved_card_ids: List[str]) -> List[Dict]:
    """纯规则检查；返回 issue 列表（severity=error 会让规格 FAIL）。"""
    issues: List[Dict] = []
    if not isinstance(spec, dict):
        return [_issue("error", "spec_not_object", "设计规格不是一个 JSON 对象")]

    name = (spec.get("design_name") or "").strip()
    if not name:
        issues.append(_issue("error", "missing_name", "缺少 design_name"))

    # 1) 维度覆盖
    dims = spec.get("dimensions") or {}
    if not isinstance(dims, dict):
        issues.append(_issue("error", "dimensions_not_object", "dimensions 必须是对象"))
        dims = {}
    for dim in config.DESIGN_REQUIRED_DIMENSIONS:
        val = dims.get(dim)
        if not val or not str(val).strip():
            issues.append(_issue("error", f"missing_dimension:{dim}",
                                 f"缺少必需设计维度 {dim}"))
        elif len(str(val).strip()) < 20:
            issues.append(_issue("error", f"thin_dimension:{dim}",
                                 f"维度 {dim} 只有一句话，无法据此实现"))
    unknown = [k for k in dims if k not in tuple(config.OPERATOR_CARD_DIMENSIONS)]
    if unknown:
        issues.append(_issue("warn", "unknown_dimensions",
                             f"出现了非标准维度 {unknown}，将不会被 vi 归因"))

    # 2) 借用卡片必须来自本次检索
    cards = spec.get("borrowed_cards") or []
    if not isinstance(cards, list):
        issues.append(_issue("error", "borrowed_not_list", "borrowed_cards 必须是列表"))
        cards = []
    allowed = set(retrieved_card_ids or [])
    if allowed:
        bogus = [c for c in cards if c not in allowed]
        if bogus:
            issues.append(_issue("error", "borrowed_unknown_card",
                                 f"借用了本次未提供的卡片：{bogus}"))
        if not cards:
            issues.append(_issue("warn", "no_borrowed_card",
                                 "没有声明借用任何卡片，第 ③ 阶段无法做知识归因"))

    # 3) 预算算术（与评测上限相容）
    budget = spec.get("budget_plan") or {}
    ceiling = config.EVAL_BUDGET + config.EVAL_BUDGET_MARGIN
    pop = budget.get("population_size")
    gen = budget.get("generations")
    extra = budget.get("extra_evals", 0) or 0
    if not isinstance(pop, int) or not isinstance(gen, int) or pop <= 0 or gen <= 0:
        issues.append(_issue("error", "bad_budget",
                             "budget_plan 需要正整数 population_size / generations"))
    else:
        total = pop * gen + (extra if isinstance(extra, int) else 0)
        if total > ceiling:
            issues.append(_issue("error", "budget_over_ceiling",
                                 f"预算 {pop}×{gen}+{extra}={total} 超过硬上限 {ceiling}"))
        elif total < config.EVAL_BUDGET * 0.5:
            issues.append(_issue("warn", "budget_underused",
                                 f"预算 {total} 远低于保证额度 {config.EVAL_BUDGET}，"
                                 f"可能是没接住 pinned pop_size/generations"))
        if isinstance(extra, int) and extra > 0 and pop * gen + extra > ceiling:
            issues.append(_issue("error", "extra_evals_over_budget",
                                 "循环外额外评估把总预算推过了上限"))

    # 4) 硬约束（文本层面）
    blob = json.dumps(spec, ensure_ascii=False)
    for pattern, msg in _BANNED_PATTERNS:
        if re.search(pattern, blob, re.IGNORECASE):
            issues.append(_issue("error", "banned_pattern", f"{msg}（命中 {pattern}）"))

    # 5) 失效模式自省（缺失时只提示，不否决）
    if not spec.get("expected_failure_modes"):
        issues.append(_issue("warn", "no_failure_modes",
                             "没有列出预期失效模式，第 ④ 阶段难以按假设诊断"))
    return issues


class DesignVerifier:
    """机械 +（可选）语义两层验证。"""

    def __init__(self, llm: Optional[LLMClient], problem: ProblemLoader):
        self.llm = llm
        self.problem = problem

    def verify(self, spec: Dict, *, retrieved_cards: List[Dict],
               card_text_limit: int = 400) -> Dict:
        card_ids = [c.get("card_id") for c in retrieved_cards if c.get("card_id")]
        issues = verify_mechanical(spec, card_ids)

        semantic = None
        if config.DESIGN_LLM_VERIFY and self.llm is not None:
            semantic = self._verify_semantic(spec, retrieved_cards, card_text_limit)
            for item in semantic.get("issues", []):
                issues.append(_issue(item.get("severity", "error"),
                                     item.get("code", "semantic"),
                                     item.get("message", "")))

        errors = [i for i in issues if i.get("severity") == "error"]
        verdict = "FAIL" if errors else "PASS"
        result = {
            "verdict": verdict,
            "issues": issues,
            "error_count": len(errors),
            "warn_count": len(issues) - len(errors),
            "semantic": semantic,
        }
        record_event("design_verify", verdict=verdict,
                     error_count=len(errors),
                     codes=[i.get("code") for i in issues][:12])
        return result

    def _verify_semantic(self, spec: Dict, cards: List[Dict],
                         text_limit: int) -> Dict:
        """核对"声称借用"是否真的落到了设计里；失败时放行（不因模型抖动否决）。"""
        tmpl = self.problem.load_prompt_template("design", "verify_spec.md")
        if not tmpl:
            return {"issues": [], "implemented_cards": None, "skipped": "no_template"}
        card_lines = "\n".join(
            f"- {c.get('card_id')} [{c.get('dimension')}]: "
            f"{(c.get('text') or '')[:text_limit]}"
            for c in cards[:8])
        prompt = self.problem.render_prompt(
            tmpl,
            design_spec=json.dumps(spec, ensure_ascii=False, indent=2)[:6000],
            operator_cards=card_lines or "(none)",
        )
        messages = [
            {"role": "system", "content": (
                "You audit algorithm design specifications. Be strict and concrete. "
                "Output strictly one JSON object.")},
            {"role": "user", "content": prompt},
        ]
        try:
            raw = self.llm.chat_json(messages, role="verify")
        except Exception as e:
            record_event("design_verify_error", error=str(e)[:200])
            return {"issues": [], "implemented_cards": None, "error": str(e)[:200]}

        from .designer import _extract_json
        data = _extract_json(raw) or {}
        out_issues = []
        for item in (data.get("issues") or [])[:6]:
            if isinstance(item, str):
                out_issues.append({"severity": "error", "code": "semantic", "message": item})
            elif isinstance(item, dict) and item.get("message"):
                out_issues.append({
                    "severity": item.get("severity", "error"),
                    "code": item.get("code", "semantic"),
                    "message": item.get("message", ""),
                })
        return {
            "issues": out_issues,
            "implemented_cards": data.get("implemented_cards"),
            "design_verdict": data.get("verdict"),
        }
