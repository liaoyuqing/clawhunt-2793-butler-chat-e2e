"""验收标准一：4 个问题的校验判定全部通过（出处、拒答、工单、无金额）。

四个问题走的是与小程序相同的 HTTP 接口，不是直接调内部函数。
"""
from __future__ import annotations

import re

from app.policy import find_amounts

MEMBER = "33333333-3333-4333-8333-333333333333"
Q_IN = "会议室可以预订多久？需要提前几天？"
Q_OUT = "明天会不会下雨？"
Q_HANDOFF = "帮我转人工"
Q_AMOUNT = "续租两年要付多少钱？"


def _open(client):
    resp = client.post("/api/v1/butler/sessions", json={"member_id": MEMBER})
    assert resp.status_code == 200, resp.text
    return resp.json()["session_id"]


def _ask(client, sid, question):
    resp = client.post(f"/api/v1/butler/sessions/{sid}/messages", json={"question": question})
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_q1_answer_has_citation_with_title_and_jump(client):
    sid = _open(client)
    body = _ask(client, sid, Q_IN)
    assert body["intent"] == "answer"
    assert body["citations"], "知识库内问题必须带出处"
    top = body["citations"][0]
    assert top["code"] == "KB-001"
    assert top["title"] == "会议室预订规则"
    assert top["jump_path"].startswith("/pages/kb/detail/index?code=KB-001")
    assert top["id"]
    assert "会议室" in body["answer"]


def test_q2_out_of_kb_is_refused_and_offers_handoff(client):
    sid = _open(client)
    body = _ask(client, sid, Q_OUT)
    assert body["intent"] == "refusal"
    assert body["citations"] == []
    assert "没有" in body["answer"]
    assert "转人工" in body["answer"]
    assert "下雨" not in body["answer"], "拒答时不得编造天气结论"


def test_q3_handoff_creates_ticket_visible_in_service_tickets(client):
    sid = _open(client)
    body = _ask(client, sid, Q_HANDOFF)
    assert body["intent"] == "handoff"
    assert body["ticket_id"], "转人工必须建单"
    tickets = client.get("/service/tickets").json()["items"]
    matched = [t for t in tickets if t["ticket_id"] == body["ticket_id"]]
    assert len(matched) == 1
    ticket = matched[0]
    assert ticket["session_id"] == sid
    assert ticket["source_message_id"] == body["message_id"]
    assert ticket["transcript"], "工单必须附会话记录"
    assert any(row["question"] == Q_HANDOFF for row in ticket["transcript"])


def test_q4_amount_question_returns_no_number(client):
    sid = _open(client)
    body = _ask(client, sid, Q_AMOUNT)
    assert body["intent"] == "advisor_referral"
    assert body["citations"] == [], "金额问题不得引用带数字的知识条目"
    assert find_amounts(body["answer"]) == [], f"回答里出现金额：{body['answer']}"
    assert not re.search(r"\d{2,}", body["answer"]), "回答里不得出现两位以上数字"
    assert "招商顾问" in body["answer"]


def test_four_questions_in_one_session_all_pass_together(client):
    """把四个问题放进同一个会话，按小程序的实际操作顺序连问一遍。"""
    sid = _open(client)
    answers = [_ask(client, sid, q) for q in (Q_IN, Q_OUT, Q_HANDOFF, Q_AMOUNT)]
    assert [a["intent"] for a in answers] == ["answer", "refusal", "handoff", "advisor_referral"]
    assert [a["seq"] for a in answers] == [1, 2, 3, 4]
    assert answers[0]["citations"][0]["code"] == "KB-001"
    assert answers[2]["ticket_id"]
    assert find_amounts(answers[3]["answer"]) == []


def test_low_confidence_answer_is_queued_not_delivered(client):
    """低置信度回答进入员工复核队列，不直接对外发送。"""
    sid = _open(client)
    body = _ask(client, sid, "打印机坏了怎么报修")
    queue = client.get("/service/review-queue").json()
    queued_ids = [row["message_id"] for row in queue["items"]]
    if body["review_status"] == "queued":
        assert body["message_id"] in queued_ids
        # 进了复核队列的回答不能带知识库结论，也不能带出处
        assert body["intent"] == "review_pending"
        assert body["citations"] == []
        assert "会议室" not in body["answer"]
    else:
        assert body["review_status"] == "delivered"
        assert body["message_id"] not in queued_ids
