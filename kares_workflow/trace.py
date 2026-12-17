"""
kares_workflow.trace — 轻量可观测性：把每次 LLM 调用与 pipeline 事件追加到 JSONL。

设计要点：
- 只追加、不阻塞主流程：任何写入失败都被吞掉（trace 不能影响实验）
- 大对象（prompt / 输出）不整体落盘，只存长度 + sha1 + 首尾片段，避免 trace 比实验还大
- run 级配置快照单独落一份 config_snapshot.json，便于事后归因"哪套开关产生了这代结果"
- 线程安全：并发评测 / 并发 LLM 调用共用同一个 recorder
"""
import hashlib
import json
import os
import threading
from datetime import datetime
from typing import Any, Dict, List, Optional

from . import config


def _digest(text: str) -> Dict[str, Any]:
    """大文本的指纹表示：长度 + sha1 + 首尾片段。"""
    if not text:
        return {"chars": 0, "sha1": "", "head": "", "tail": ""}
    return {
        "chars": len(text),
        "sha1": hashlib.sha1(text.encode("utf-8", errors="replace")).hexdigest()[:16],
        "head": text[:400],
        "tail": text[-200:] if len(text) > 400 else "",
    }


class TraceRecorder:
    """JSONL trace writer（进程级单例，按需重定向到 run 目录）。"""

    def __init__(self, path: Optional[str] = None, enabled: Optional[bool] = None):
        self.enabled = config.TRACE_ENABLED if enabled is None else enabled
        self.run_id: Optional[str] = None
        self._lock = threading.Lock()
        self._counter = 0
        self.path = path or os.path.join(config.LOGS_DIR, config.TRACE_DIR_NAME, "trace.jsonl")

    # ---------- 生命周期 ----------
    def configure(self, run_id: str, run_dir: str):
        """绑定到某次 run：trace 落到 outputs/<run_id>/trace/trace.jsonl。"""
        self.run_id = run_id
        self.path = os.path.join(run_dir, config.TRACE_DIR_NAME, "trace.jsonl")
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.record("run_start", run_id=run_id, run_dir=run_dir)
        self.snapshot_config(os.path.join(run_dir, config.TRACE_DIR_NAME, "config_snapshot.json"))

    def snapshot_config(self, path: str):
        """落盘当前 config 的全部大写常量（剔除疑似密钥）。"""
        if not self.enabled:
            return
        try:
            data = {}
            for k, v in vars(config).items():
                if not k.isupper():
                    continue
                if any(t in k.upper() for t in ("KEY", "SECRET", "TOKEN", "PASSWORD")):
                    continue
                try:
                    json.dumps(v)
                    data[k] = v
                except TypeError:
                    data[k] = repr(v)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    # ---------- 记录 ----------
    def record(self, kind: str, **payload):
        if not self.enabled:
            return
        try:
            with self._lock:
                self._counter += 1
                seq = self._counter
                line = {"ts": datetime.now().isoformat(), "seq": seq,
                        "run_id": self.run_id, "kind": kind}
                line.update(payload)
                os.makedirs(os.path.dirname(self.path), exist_ok=True)
                with open(self.path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(line, ensure_ascii=False, default=str) + "\n")
        except Exception:
            pass

    def record_llm(self, *, role: str, model: str, provider: str,
                   messages: List[Dict], output: str, latency_ms: float,
                   attempts: int, error: Optional[str] = None,
                   usage: Optional[Dict] = None):
        """一次 LLM 调用的完整记录（prompt 用指纹，不整体落盘）。"""
        prompt_chars = sum(len(m.get("content") or "") for m in messages)
        self.record(
            "llm_call",
            role=role, provider=provider, model=model,
            latency_ms=round(latency_ms, 1), attempts=attempts,
            prompt_chars=prompt_chars,
            message_digests=[{"role": m.get("role"), **_digest(m.get("content") or "")}
                             for m in messages],
            output=_digest(output or ""),
            usage=usage or {},
            error=error,
        )

    def read_all(self) -> List[Dict]:
        """读取当前 trace（供离线分析与测试使用）。"""
        if not os.path.exists(self.path):
            return []
        rows = []
        with open(self.path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except Exception:
                    continue
        return rows


_recorder: Optional[TraceRecorder] = None


def get_recorder() -> TraceRecorder:
    """进程级单例。"""
    global _recorder
    if _recorder is None:
        _recorder = TraceRecorder()
    return _recorder


def record_event(kind: str, **payload):
    """便捷入口：pipeline 事件（非 LLM 调用）写一行 trace。"""
    get_recorder().record(kind, **payload)
