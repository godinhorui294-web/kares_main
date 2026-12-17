"""base_coder — single-shot full-code generation (fallback mode).

Simplest generation strategy: one LLM call produces the plan plus the complete
code block. Serves as the fallback when diff mode fails, and as the default
path when best_algorithm is empty. Logic migrated from CodeGenerator in the
original code_generator.py.
"""
import json
import os
from typing import Optional

from .. import config
from ..llm_client import LLMClient
from ..problem_loader import ProblemLoader
from ..designer import spec_to_prompt_block
from ..generation_tools import parse_tool_call
from ._utils import extract_code, _parse_header, _parse_operator_cards


class BaseCoder:
    """Single-shot full-code generator (也为可选的设计规格与工具循环提供承载)。"""

    def __init__(self, llm: LLMClient, problem: ProblemLoader):
        self.llm = llm
        self.problem = problem

    def generate(self, *, best_algorithm: str, reflection_text: str,
                 knowledge_text: str, forbidden_patterns: str,
                 gen: int,
                 knowledge_ids: list = None,
                 candidate_mode: str = "exploit",
                 design_spec: Optional[dict] = None,
                 tools=None) -> Optional[dict]:
        """
        Generate a candidate algorithm in a single full-code shot.

        Args:
            knowledge_ids: ids of retrieved knowledge nodes (injected into the
                prompt so the LLM can declare what it borrows)
            design_spec: 设计规格（第一阶段产物）；为空时行为与论文版一致
            tools: GenerationTools 实例；提供时先生成期探针循环再落代码

        Returns: {path, code, name, innovation, raw, mode, fallback_reason,
                  knowledge_ids, design_spec, tool_calls} or None.
        """
        system_tmpl = self.problem.load_prompt_template("system", "system_prompt.md")
        system_prompt = self.problem.render_prompt(
            system_tmpl, forbidden_patterns=forbidden_patterns
        )
        gen_tmpl = self.problem.load_prompt_template("generation", "algorithm_generation.md")
        user_prompt = self.problem.render_prompt(
            gen_tmpl,
            best_algorithm=best_algorithm or "# (no previous algorithm; design from scratch)",
            reflection=reflection_text,
            knowledge=knowledge_text,
            forbidden_patterns=forbidden_patterns,
            knowledge_ids=_format_knowledge_ids(knowledge_ids),
            candidate_mode=candidate_mode,
        )
        # 设计规格作为"实现契约"追加在提示词尾部（无规格时不改变论文版提示词）
        spec_block = spec_to_prompt_block(design_spec)
        if spec_block:
            user_prompt += "\n\n" + spec_block

        # Extra code-block format hints only apply in fallback mode; never
        # append them in diff mode, where they would break SEARCH/REPLACE output.

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        tool_calls = []
        if tools is not None and config.GENERATION_TOOLS_ENABLED:
            raw, tool_calls = self._chat_with_tools(messages, tools)
        else:
            raw = self.llm.chat(messages, role="generation")

        # Robust code extraction: try a looser match before giving up.
        code = extract_code(raw)
        if not code:
            import re
            # try any fenced code block
            m = re.search(r"```.*?\n(.*?)```", raw, re.DOTALL)
            if m:
                code = m.group(1).strip()
            # last resort: the text is mostly code, take everything from the
            # first class definition onward
            elif "class " in raw and "def " in raw:
                class_pos = raw.find("class ")
                if class_pos >= 0:
                    code = raw[class_pos:].strip()

        if not code:
            return None

        name, innovation, declared_ids = _parse_header(code)
        operator_cards = _parse_operator_cards(code[:800])
        path = os.path.join(config.CANDIDATES_DIR, f"candidate_gen{gen:03d}_{name}.py")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(code)
        # Borrowed knowledge ids: prefer the subset declared in the code header;
        # fall back to the full retrieval set when nothing is declared.
        return {"path": path, "code": code, "name": name,
                "innovation": innovation, "raw": raw,
                "mode": "base", "fallback_reason": None,
                "knowledge_ids": declared_ids or list(knowledge_ids or []),
                "operator_cards": operator_cards,
                "design_spec": design_spec,
                "tool_calls": tool_calls}

    def _chat_with_tools(self, messages, tools):
        """生成期探针循环：允许模型先查环境，再产出最终代码。

        判定顺序：先看有没有完整的 python 代码块（有就是最终答案），
        再看是不是工具调用 JSON。工具预算用尽后强制索要代码。
        """
        msgs = list(messages)
        msgs[1] = {"role": "user",
                   "content": messages[1]["content"] + "\n\n" + tools.describe()}
        max_calls = config.GENERATION_TOOL_MAX_CALLS
        for i in range(max_calls + 1):
            raw = self.llm.chat(msgs, role="generation")
            code = extract_code(raw)
            if code and "class " in code:
                return raw, list(tools.calls)
            action = parse_tool_call(raw)
            if action is None or i >= max_calls:
                break
            obs = tools.call(action.get("tool") or "", action.get("args") or {})
            msgs.append({"role": "assistant", "content": raw})
            msgs.append({"role": "user", "content": (
                f"Observation (tool={action.get('tool')}): "
                f"{json.dumps(obs, ensure_ascii=False)[:4000]}\n"
                "Continue: call another tool, or output the final complete code "
                "in a ```python block.")})
        msgs.append({"role": "user", "content": (
            "Tool budget exhausted. Output the final complete code now in a "
            "```python block, with no other text.")})
        raw = self.llm.chat(msgs, role="generation")
        return raw, list(tools.calls)


def _format_knowledge_ids(knowledge_ids) -> str:
    """Format the knowledge id list as prompt placeholder text."""
    if not knowledge_ids:
        return "(no knowledge nodes retrieved for this run)"
    return ", ".join(knowledge_ids)
