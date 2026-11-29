"""知识库检索的纯函数单测（不依赖数据库与网络）。"""
from __future__ import annotations

from app import kb
from app.kb import KbDoc


def _docs():
    return [
        KbDoc(id="a1", code="KB-001", title="会议室预订规则", body="会议室通过小程序预订，单次最长 4 小时。", jump_path="/p?code=KB-001", keywords=("会议室", "预订")),
        KbDoc(id="a2", code="KB-003", title="打印复印服务", body="黑白每页 2 分，费用计入月度账单。", jump_path="/p?code=KB-003", keywords=("打印", "复印")),
    ]


def test_tokenize_splits_chinese_into_windows():
    tokens = kb.tokenize("会议室预订")
    assert "会议" in tokens
    assert "会议室" in tokens


def test_tokenize_keeps_ascii_words():
    tokens = kb.tokenize("KB-001 parking")
    assert "parking" in tokens


def test_search_ranks_title_hit_above_body_hit():
    hits = kb.search(_docs(), "会议室预订规则是什么")
    assert hits
    assert hits[0].doc.code == "KB-001"
    assert hits[0].score > 0


def test_search_returns_empty_for_unrelated_question():
    assert kb.search(_docs(), "明天会不会下雨") == []


def test_build_snippet_contains_matched_body_term():
    doc = _docs()[1]
    snippet = kb.build_snippet(doc.body, ("费用",))
    assert "费用" in snippet


def test_build_snippet_falls_back_to_body_head_when_term_only_in_title():
    doc = _docs()[1]
    snippet = kb.build_snippet(doc.body, ("打印",))
    assert snippet.strip("…") in doc.body
    assert snippet.strip("…")
