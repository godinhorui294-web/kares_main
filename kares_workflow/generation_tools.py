"""
kares_workflow.generation_tools — 生成期有界工具集。

目的：让生成器在写代码之前就能"看环境"，而不是凭想象实现。
工具刻意保持廉价与只读：
- inspect_instance：摘要一个实例的 JSON 结构（键、规模、数值范围），不整份塞进上下文
- scheduler_api：AST 抽取环境调度器的公开方法与 __init__ 里赋值的属性
- read_baseline：读基线算法源码（截断），参考既有实现
- quick_run：用很小的人口/代数预算试跑一段代码，拿到真实报错或粗略适应度

quick_run 与评测器使用同一个子进程 runner，只是把 pop/gen/budget 全部调小，
因此它是"廉价探针"，不能替代正式评测。
"""
import ast
import json
import os
from typing import Any, Dict, List, Optional

from . import config
from .evaluator import _run_one
from .trace import record_event

_TOOL_DOCS = """\
Tools you may call before writing code (at most {max_calls} calls):
1. inspect_instance(instance_index=int) -> JSON structure/size summary of one instance
2. scheduler_api() -> public methods and attributes of the fixed environment scheduler
3. read_baseline(max_lines=int) -> the reference baseline implementation
4. quick_run(code=str, instance_index=int) -> tiny-budget trial run of your code
   (population {pop} x {gen} generations, NOT the real evaluation)

To call a tool, reply with ONLY one JSON object and nothing else:
{{"tool": "inspect_instance", "args": {{"instance_index": 0}}}}

When you are done probing, output the final complete code in a ```python block.
"""


def _json_summary(obj: Any, depth: int = 0, max_items: int = 6) -> List[str]:
    """通用 JSON 结构摘要：键、类型、规模、数值范围，不展开全部数据。"""
    pad = "  " * depth
    lines: List[str] = []
    if isinstance(obj, dict):
        for k, v in list(obj.items())[:max_items * 2]:
            lines.append(f"{pad}{k}: {type(v).__name__}"
                         + (f"[{len(v)}]" if isinstance(v, (list, dict)) else ""))
            if depth < 2:
                lines.extend(_json_summary(v, depth + 1, max_items))
    elif isinstance(obj, list):
        if not obj:
            lines.append(f"{pad}(empty list)")
            return lines
        nums = [x for x in obj if isinstance(x, (int, float))]
        if nums:
            lines.append(f"{pad}values: min={min(nums)} max={max(nums)} n={len(nums)}")
        else:
            lines.extend(_json_summary(obj[0], depth, max_items))
    return lines


class GenerationTools:
    """有界工具集；未启用时 call() 直接返回错误说明。"""

    def __init__(self, problem, instance_files: List[str],
                 work_dir: Optional[str] = None):
        self.problem = problem
        self.instance_files = instance_files or []
        self.work_dir = work_dir or os.path.join(config.OUTPUTS_DIR, "_gen_tools")
        self.calls: List[Dict] = []

    def describe(self) -> str:
        return _TOOL_DOCS.format(
            max_calls=config.GENERATION_TOOL_MAX_CALLS,
            pop=config.GENERATION_TOOL_QUICK_POP,
            gen=config.GENERATION_TOOL_QUICK_GEN,
        )

    # ---------- tools ----------
    def _inspect_instance(self, instance_index: int = 0) -> Dict:
        if not self.instance_files:
            return {"ok": False, "error": "no instances available"}
        idx = max(0, min(int(instance_index or 0), len(self.instance_files) - 1))
        path = self.instance_files[idx]
        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                data = json.load(f)
        except Exception as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}
        summary = "\n".join(_json_summary(data))
        return {"ok": True, "instance": os.path.basename(path),
                "structure": summary[:1500]}

    def _scheduler_api(self) -> Dict:
        path = getattr(self.problem, "env_scheduler_path", None)
        if not path or not os.path.exists(path):
            return {"ok": False, "error": "no env_scheduler for this problem"}
        try:
            with open(path, "r", encoding="utf-8") as f:
                tree = ast.parse(f.read())
        except Exception as e:
            return {"ok": False, "error": f"parse failed: {e}"}
        out: List[str] = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            out.append(f"class {node.name}:")
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if item.name.startswith("_") and item.name != "__init__":
                        continue
                    args = [a.arg for a in item.args.args]
                    out.append(f"  def {item.name}({', '.join(args)})")
                    if item.name == "__init__":
                        attrs = sorted({t.attr for t in ast.walk(item)
                                        if isinstance(t, ast.Attribute)
                                        and isinstance(t.value, ast.Name)
                                        and t.value.id == "self"})
                        if attrs:
                            out.append(f"    # self attributes: {', '.join(attrs[:20])}")
        return {"ok": True, "scheduler": "\n".join(out)[:1800]}

    def _read_baseline(self, max_lines: int = 120) -> Dict:
        path = getattr(self.problem, "baseline_path", None)
        if not path or not os.path.exists(path):
            return {"ok": False, "error": "baseline not found"}
        with open(path, "r", encoding="utf-8") as f:
            lines = f.read().splitlines()
        keep = max(20, min(int(max_lines or 120), 400))
        return {"ok": True, "lines": len(lines),
                "code": "\n".join(lines[:keep])[:6000]}

    def _quick_run(self, code: str = "", instance_index: int = 0) -> Dict:
        if not config.GENERATION_TOOL_QUICK_RUN:
            return {"ok": False, "error": "quick_run disabled"}
        if not code.strip():
            return {"ok": False, "error": "empty code"}
        if not self.instance_files:
            return {"ok": False, "error": "no instances available"}
        idx = max(0, min(int(instance_index or 0), len(self.instance_files) - 1))
        os.makedirs(self.work_dir, exist_ok=True)
        path = os.path.join(self.work_dir, f"_probe_{len(self.calls)}.py")
        with open(path, "w", encoding="utf-8") as f:
            f.write(code)
        res = _run_one(
            path, self.instance_files[idx], 42,
            timeout=config.GENERATION_TOOL_QUICK_TIMEOUT,
            env_scheduler_path=getattr(self.problem, "env_scheduler_path", None),
            pop_size=config.GENERATION_TOOL_QUICK_POP,
            generations=config.GENERATION_TOOL_QUICK_GEN,
            budget=config.GENERATION_TOOL_QUICK_CEILING,
            work_dir=self.work_dir,
        )
        return {"ok": bool(res.get("ok")),
                "best_fitness": res.get("best_fitness"),
                "evals_used": res.get("evals_used"),
                "error": (res.get("error") or "")[:400] or None}

    # ---------- dispatch ----------
    def call(self, name: str, args: Optional[Dict] = None) -> Dict:
        args = args or {}
        table = {
            "inspect_instance": self._inspect_instance,
            "scheduler_api": self._scheduler_api,
            "read_baseline": self._read_baseline,
            "quick_run": self._quick_run,
        }
        fn = table.get(name)
        if fn is None:
            return {"ok": False, "error": f"unknown tool '{name}'; available: {list(table)}"}
        try:
            result = fn(**{k: v for k, v in args.items() if k in fn.__code__.co_varnames})
        except Exception as e:
            result = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        self.calls.append({"tool": name, "args": args,
                           "ok": result.get("ok"),
                           "error": result.get("error")})
        record_event("generation_tool", tool=name, ok=result.get("ok"),
                     error=(result.get("error") or "")[:160])
        return result


def parse_tool_call(raw: str) -> Optional[Dict]:
    """从模型输出里解析工具调用；解析不到返回 None。"""
    if not raw:
        return None
    text = raw.strip()
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(text[start:end + 1])
    except Exception:
        return None
    if not isinstance(data, dict) or "tool" not in data:
        return None
    return {"tool": data.get("tool"), "args": data.get("args") or {}}
