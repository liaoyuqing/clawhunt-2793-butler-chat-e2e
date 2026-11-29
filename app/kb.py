"""知识库检索：纯函数，不依赖数据库与网络，便于单测。"""
from __future__ import annotations

import re
from dataclasses import dataclass

# 中文按双字切分，英文按词切分，保证「会议室」「停车」这类词能被召回。
TOKEN_RE = re.compile(r"[\u4e00-\u9fff]{2,}|[A-Za-z0-9]{2,}")


@dataclass(frozen=True)
class KbDoc:
    id: str
    code: str
    title: str
    body: str
    jump_path: str
    keywords: tuple[str, ...]


@dataclass(frozen=True)
class KbHit:
    doc: KbDoc
    score: float
    matched_terms: tuple[str, ...]


def tokenize(text: str) -> list[str]:
    lowered = text.lower()
    """把中文切成 2 字滑窗 + 3 字滑窗，英文数字保留整词。"""
    tokens: list[str] = []
    for chunk in TOKEN_RE.findall(lowered):
        if chunk.isascii():
            tokens.append(chunk)
            continue
        chars = list(chunk)
        for size in (2, 3):
            for i in range(0, max(1, len(chars) - size + 1)):
                piece = "".join(chars[i : i + size])
                if len(piece) == size:
                    tokens.append(piece)
    seen: list[str] = []
    for t in tokens:
        if t not in seen:
            seen.append(t)
    return seen


def score_doc(doc: KbDoc, question_tokens: list[str]) -> KbHit:
    """命中权重：标题命中 3 分，关键词命中 2.5 分，正文命中 1 分，按问题长度归一。"""
    title_l = doc.title.lower()
    body_l = doc.body.lower()
    kw = [k.lower() for k in doc.keywords]
    raw = 0.0
    matched: list[str] = []
    for token in question_tokens:
        hit = False
        if token in title_l:
            raw += 3.0
            hit = True
        if any(token in k for k in kw):
            raw += 2.5
            hit = True
        if token in body_l:
            raw += 1.0
            hit = True
        if hit:
            matched.append(token)
    # 归一化：以问题 token 数为分母，避免长问题必然高分
    denom = max(6, len(question_tokens))
    score = raw / denom
    return KbHit(doc=doc, score=round(min(score, 1.0), 4), matched_terms=tuple(matched))


def search(docs: list[KbDoc], question: str, limit: int = 3) -> list[KbHit]:
    """返回按分数倒序的命中列表，分数为 0 的不返回。"""
    tokens = tokenize(question)
    hits = [score_doc(d, tokens) for d in docs]
    hits = [h for h in hits if h.score > 0]
    hits.sort(key=lambda h: (-h.score, h.doc.code))
    return hits[:limit]


def build_snippet(body: str, matched: tuple[str, ...], max_len: int = 120) -> str:
    """从正文里截取包含命中词的片段，作为回答的可读正文。"""
    if not body:
        return ""
    start = 0
    for term in matched:
        idx = body.find(term)
        if idx >= 0:
            start = max(0, idx - 20)
            break
    # 命中词只出现在标题里时，退回正文开头，保证片段仍然是正文本身而不是拼接出来的话术。
    piece = body[start : start + max_len]
    return ("…" if start > 0 else "") + piece + ("…" if start + max_len < len(body) else "")
