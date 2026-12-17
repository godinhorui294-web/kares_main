"""
kares_workflow.retrieval_index — 混合词面检索打分（BM25 + token bigram 余弦）。

为什么不是纯 TF-IDF：知识库以中文为主，而现有分词把中文拆成单字，
单字余弦在所有中文文本之间天然偏高，区分度差；加入 bigram 与 BM25 的 IDF
权重后，"DAG 任务调度" 这类短语才能真正拉开分差。

本模块只做纯计算（不读文件、不依赖 knowledge_base），由调用方传入分词结果，
避免与 knowledge_base 形成循环导入。
"""
import math
from typing import Dict, List, Tuple


def token_bigrams(tokens: List[str]) -> List[str]:
    """相邻 token 组成的 bigram（中文即字 bigram，英文即词 bigram）。"""
    if len(tokens) < 2:
        return list(tokens)
    return [f"{a}_{b}" for a, b in zip(tokens, tokens[1:])]


def _tf(tokens: List[str]) -> Dict[str, int]:
    tf: Dict[str, int] = {}
    for t in tokens:
        tf[t] = tf.get(t, 0) + 1
    return tf


def _cosine(tf1: Dict[str, int], tf2: Dict[str, int]) -> float:
    if not tf1 or not tf2:
        return 0.0
    common = set(tf1) & set(tf2)
    if not common:
        return 0.0
    dot = sum(tf1[t] * tf2[t] for t in common)
    n1 = math.sqrt(sum(v * v for v in tf1.values()))
    n2 = math.sqrt(sum(v * v for v in tf2.values()))
    return dot / (n1 * n2) if n1 and n2 else 0.0


class BM25Index:
    """标准 BM25（k1=1.2, b=0.75），得分按本次查询的最大值归一到 [0,1]。"""

    def __init__(self, docs_tokens: List[List[str]], k1: float = 1.2, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.docs = [t for t in docs_tokens]
        self.n_docs = len(self.docs)
        self.doc_len = [len(d) for d in self.docs]
        self.avg_len = (sum(self.doc_len) / self.n_docs) if self.n_docs else 0.0
        self.tf: List[Dict[str, int]] = [_tf(d) for d in self.docs]
        df: Dict[str, int] = {}
        for tf in self.tf:
            for term in tf:
                df[term] = df.get(term, 0) + 1
        # 带平滑的 IDF，恒为正，避免高频词被负权重奖励
        self.idf = {t: math.log(1.0 + (self.n_docs - c + 0.5) / (c + 0.5))
                    for t, c in df.items()}

    def raw_scores(self, query_tokens: List[str]) -> List[float]:
        scores = [0.0] * self.n_docs
        if not self.n_docs or not query_tokens:
            return scores
        q_terms = set(query_tokens)
        for i, tf in enumerate(self.tf):
            dl = self.doc_len[i] or 1
            norm = self.k1 * (1.0 - self.b + self.b * dl / (self.avg_len or 1.0))
            s = 0.0
            for t in q_terms:
                f = tf.get(t)
                if not f:
                    continue
                s += self.idf.get(t, 0.0) * (f * (self.k1 + 1.0)) / (f + norm)
            scores[i] = s
        return scores

    def scores(self, query_tokens: List[str]) -> List[float]:
        raw = self.raw_scores(query_tokens)
        peak = max(raw) if raw else 0.0
        if peak <= 0:
            return raw
        return [s / peak for s in raw]


class BigramIndex:
    """token bigram 的余弦相似度，用来补足单字层面缺失的短语匹配。"""

    def __init__(self, docs_tokens: List[List[str]]):
        self.tf = [_tf(token_bigrams(d)) for d in docs_tokens]

    def scores(self, query_tokens: List[str]) -> List[float]:
        q = _tf(token_bigrams(query_tokens))
        return [_cosine(q, d) for d in self.tf]


class HybridScorer:
    """三路词面信号合成为一个相似度：w_bm25·bm25 + w_ngram·bigram + w_tfidf·tfidf。"""

    def __init__(self, docs_tokens: List[List[str]],
                 w_bm25: float = 0.5, w_ngram: float = 0.3, w_tfidf: float = 0.2):
        self.bm25 = BM25Index(docs_tokens)
        self.ngram = BigramIndex(docs_tokens)
        self.tfidf_docs = [_tf(d) for d in docs_tokens]
        total = (w_bm25 + w_ngram + w_tfidf) or 1.0
        # 权重归一，保证混合分仍然落在 [0,1]
        self.w_bm25 = w_bm25 / total
        self.w_ngram = w_ngram / total
        self.w_tfidf = w_tfidf / total

    def scores(self, query_tokens: List[str]) -> Tuple[List[float], List[float], List[float], List[float]]:
        """返回 (混合分, bm25, bigram, tfidf)，四者均为 [0,1]。"""
        bm = self.bm25.scores(query_tokens)
        ng = self.ngram.scores(query_tokens)
        q_tf = _tf(query_tokens)
        tf_cos = [_cosine(q_tf, d) for d in self.tfidf_docs]
        mixed = [self.w_bm25 * b + self.w_ngram * n + self.w_tfidf * c
                 for b, n, c in zip(bm, ng, tf_cos)]
        return mixed, bm, ng, tf_cos
