"""
kares_workflow.diagnostics — per-instance 结构化诊断。

问题：barrier 原来只把评测压扁成一个 mean_fitness 和几行报错文本，
修复 agent 因此只能"盲修"。本模块把同一批评测结果整理成可判读的形态：
- 哪些实例失败、失败类别（超时/运行时/导入/预算）
- 与基线的 per-instance 差值分布（不是均值），区分"普遍偏弱"与"个别实例崩"
- 命中失败位置的函数名（AST 推断），让补丁只改真正出问题的函数
所有结论都由规则生成，不额外调用 LLM；面向 prompt 的文本用英文，
与提示词语言保持一致。
"""
import ast
import math
import os
import re
from typing import Dict, List, Optional

_ERROR_CLASS_RULES = (
    ("timeout", ("timeout", "timed out")),
    ("budget", ("budget exhausted",)),
    ("syntax", ("syntax", "syntaxerror")),
    ("import", ("import:", "importerror", "modulenotfound")),
    ("no_marker", ("no result marker",)),
    ("worker", ("worker:",)),
    ("runtime", ("runtime:", "traceback", "error")),
)


def error_class(err: Optional[str]) -> str:
    """把一条错误文本归到一个稳定类别（用于统计与假设生成）。"""
    if not err:
        return "none"
    low = err.lower()
    for name, needles in _ERROR_CLASS_RULES:
        if any(n in low for n in needles):
            return name
    return "other"


def observations_from_results(instance_files: List[str], results: List[Dict]) -> List[Dict]:
    """evaluator 的原始 per-instance 结果 → 统一观测记录。"""
    obs = []
    for inst, res in zip(instance_files, results):
        ok = bool(res.get("ok")) and res.get("best_fitness") is not None
        err = res.get("error")
        obs.append({
            "instance": os.path.basename(inst),
            "ok": ok,
            "fitness": float(res["best_fitness"]) if ok else None,
            "error": (err or "")[:300] if err else None,
            "error_class": "none" if ok else error_class(err),
            "evals_used": res.get("evals_used"),
            "budget_exhausted": bool(res.get("budget_exhausted")),
        })
    return obs


def build_diagnosis(observations: List[Dict],
                    baseline_fitnesses: Optional[List[Optional[float]]] = None,
                    max_items: int = 5) -> Dict:
    """把观测记录汇总成诊断（pattern + vs_baseline + hypotheses）。"""
    total = len(observations)
    valid = [o for o in observations if o.get("ok") and o.get("fitness") is not None]
    failed = [o for o in observations if not o.get("ok")]
    fitnesses = [o["fitness"] for o in valid]
    mean = sum(fitnesses) / len(fitnesses) if fitnesses else float("-inf")
    if len(fitnesses) > 1:
        mu = mean
        std = math.sqrt(sum((f - mu) ** 2 for f in fitnesses) / len(fitnesses))
    else:
        std = 0.0

    diag: Dict = {
        "completed": len(valid),
        "total": total,
        "mean": mean if valid else None,
        "std": std,
        "failures": [{"instance": o["instance"], "class": o["error_class"],
                      "message": o["error"]} for o in failed[:max_items]],
        "failure_classes": {},
        "budget_exhausted": sum(1 for o in observations if o.get("budget_exhausted")),
        "vs_baseline": None,
        "pattern": "no_result",
        "hypotheses": [],
    }
    for o in failed:
        cls = o["error_class"]
        diag["failure_classes"][cls] = diag["failure_classes"].get(cls, 0) + 1

    # ---- 与基线的逐实例对比 ----
    if baseline_fitnesses and len(baseline_fitnesses) >= len(observations):
        better = worse = same = 0
        deltas = []
        for o, base in zip(observations, baseline_fitnesses):
            if not o.get("ok") or base is None or o.get("fitness") is None:
                continue
            delta = o["fitness"] - float(base)
            deltas.append({"instance": o["instance"], "delta": round(delta, 2)})
            eps = abs(float(base)) * 0.01 + 1e-9
            if delta > eps:
                better += 1
            elif delta < -eps:
                worse += 1
            else:
                same += 1
        if deltas:
            mean_base = sum(float(b) for b in baseline_fitnesses
                            if b is not None) / max(
                1, len([b for b in baseline_fitnesses if b is not None]))
            gap = (mean - mean_base) if valid else None
            deltas.sort(key=lambda d: d["delta"])
            diag["vs_baseline"] = {
                "mean_gap": round(gap, 2) if gap is not None else None,
                "mean_gap_ratio": round(gap / abs(mean_base), 4)
                if (gap is not None and abs(mean_base) > 1e-9) else None,
                "better": better, "worse": worse, "same": same,
                "worst": deltas[:max_items],
                "best": list(reversed(deltas[-max_items:])),
            }

    # ---- 失败形态判定 ----
    vb = diag["vs_baseline"]
    if total == 0:
        diag["pattern"] = "no_instances"
    elif len(valid) == 0:
        diag["pattern"] = "all_failed"
    elif failed:
        diag["pattern"] = "partial_failure"
    elif vb and vb["worse"] > 0 and vb["better"] == 0:
        diag["pattern"] = "uniformly_below"
    elif vb and vb["better"] > 0 and vb["worse"] == 0:
        diag["pattern"] = "uniformly_above"
    elif vb and (vb["better"] > 0 or vb["worse"] > 0):
        diag["pattern"] = "instance_dependent"
    else:
        diag["pattern"] = "no_baseline"

    # ---- 规则化假设（给修复/反思方向，不做因果断言）----
    h = diag["hypotheses"]
    if diag["pattern"] == "all_failed":
        h.append("Every instance failed → the defect is structural (interface or run() "
                 "control flow), not an instance-specific edge case.")
    if diag["pattern"] == "partial_failure":
        h.append(f"{len(failed)}/{total} instances failed → check instance-dependent paths "
                 f"(task/UAV counts, time windows, fire-point layout) and array bounds.")
        if diag["failure_classes"].get("timeout"):
            h.append("Some instances timed out → reduce per-run work or remove unbounded "
                     "loops / extra evaluations outside the pinned loop.")
    if diag["pattern"] == "uniformly_below":
        h.append("Runs everywhere but trails the baseline on every instance → search-capacity "
                 "problem (encoding or operator strength), not a bug.")
    if diag["pattern"] == "instance_dependent":
        h.append("Better on some instances, worse on others → robustness/adaptivity problem; "
                 "look at the worst instances listed above.")
    if diag["budget_exhausted"]:
        h.append(f"{diag['budget_exhausted']} instance(s) hit the evaluation ceiling → remove "
                 f"extra simulate() calls outside the population loop.")
    if valid and std == 0 and len(valid) > 1:
        h.append("All successful instances returned identical fitness → possible degenerate "
                 "search or a cached/hardcoded result.")
    return diag


def format_diagnosis(diag: Optional[Dict]) -> str:
    """诊断 → 可直接塞进提示词的紧凑文本。"""
    if not diag:
        return ""
    lines = [f"[Diagnosis] pattern={diag.get('pattern')} "
             f"completed={diag.get('completed')}/{diag.get('total')} "
             f"mean={diag.get('mean')} std={diag.get('std')}"]
    if diag.get("failures"):
        lines.append("Failures:")
        for f in diag["failures"]:
            lines.append(f"  - {f['instance']} [{f['class']}]: {(f.get('message') or '')[:200]}")
    vb = diag.get("vs_baseline")
    if vb:
        lines.append(f"Vs baseline: better={vb['better']} worse={vb['worse']} same={vb['same']} "
                     f"mean_gap={vb['mean_gap']} (ratio {vb['mean_gap_ratio']})")
        if vb.get("worst"):
            lines.append("Worst instances: " + ", ".join(
                f"{w['instance']}({w['delta']:+.1f})" for w in vb["worst"]))
        if vb.get("best"):
            lines.append("Best instances: " + ", ".join(
                f"{b['instance']}({b['delta']:+.1f})" for b in vb["best"]))
    if diag.get("hypotheses"):
        lines.append("Hypotheses:")
        for s in diag["hypotheses"]:
            lines.append(f"  - {s}")
    return "\n".join(lines)


# ---------- 失败位置定位 ----------
def locate_failing_functions(code: str, error_text: Optional[str],
                             max_functions: int = 3) -> List[str]:
    """从报错文本里的行号反查所在函数名（AST 推断，纯静态）。

    支持形如 "line 123" / 'File "...", line 123' 的行号，以及
    "in function_name" 形式的调用栈帧。
    """
    if not code or not error_text:
        return []
    names: List[str] = []
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []

    # 行号 → 覆盖该行的最内层函数
    funcs = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            start = getattr(node, "lineno", None)
            end = getattr(node, "end_lineno", None)
            if start and end:
                funcs.append((start, end, node.name, len(node.body)))

    for m in re.finditer(r"line\s+(\d+)", error_text or ""):
        ln = int(m.group(1))
        hit = [f for f in funcs if f[0] <= ln <= f[1]]
        if hit:
            # 行号落在多个嵌套函数里时取范围最小的那个
            name = min(hit, key=lambda f: f[1] - f[0])[2]
            if name not in names:
                names.append(name)

    # 调用栈帧里的 "in xxx"
    for m in re.finditer(r"\bin\s+([A-Za-z_]\w*)\b", error_text or ""):
        name = m.group(1)
        if any(f[2] == name for f in funcs) and name not in names:
            names.append(name)

    # 没有行号信息时，退化为"算法主循环相关函数"
    if not names:
        preferred = ("run", "evaluate", "__init__", "local_search", "mutate", "crossover")
        for name in preferred:
            if any(f[2] == name for f in funcs):
                names.append(name)
            if len(names) >= max_functions:
                break
    return names[:max_functions]
