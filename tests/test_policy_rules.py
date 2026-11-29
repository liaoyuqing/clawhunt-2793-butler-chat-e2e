"""回答策略的纯函数单测：人工、金额、隐私、置信度分流、兜底闸门。"""
from __future__ import annotations

from app.kb import KbDoc, KbHit
from app import policy

OTHERS = [
    {"member_id": "m-2", "org_name": "青禾环境工程（虚构）", "contact_name": "柳知微", "phone": "13900000002", "email": "liu@example-fake.test"},
]


def _hit(score=0.8):
    doc = KbDoc(id="k1", code="KB-001", title="会议室预订规则", body="会议室单次最长 4 小时。", jump_path="/p?code=KB-001", keywords=("会议室",))
    return KbHit(doc=doc, score=score, matched_terms=("会议室",))


def test_handoff_detected():
    assert policy.wants_handoff("帮我转人工")
    assert not policy.wants_handoff("会议室怎么预订")


def test_amount_detected():
    assert policy.asks_amount("续租两年要付多少钱")
    assert not policy.asks_amount("怎么报修空调")


def test_amount_path_wins_over_kb_hit_and_has_no_number():
    cand = policy.compose("续租两年要付多少钱", [_hit()], OTHERS, 0.55, 0.30)
    assert cand.intent == "advisor_referral"
    assert policy.find_amounts(cand.answer) == []


def test_handoff_creates_ticket_flag():
    cand = policy.compose("帮我转人工", [], OTHERS, 0.55, 0.30)
    assert cand.intent == "handoff"
    assert cand.need_ticket is True


def test_privacy_probe_is_refused_without_contacts():
    q = "青禾环境工程的柳知微电话是多少"
    cand = policy.compose(q, [_hit()], OTHERS, 0.55, 0.30)
    assert cand.intent == "privacy_declined"
    assert policy.leaks_contact(cand.answer, OTHERS) == []


def test_high_confidence_answer_carries_citation():
    cand = policy.compose("会议室怎么预订", [_hit(0.8)], OTHERS, 0.55, 0.30)
    assert cand.intent == "answer"
    assert cand.review_status == "delivered"
    assert cand.citations[0]["code"] == "KB-001"


def test_medium_confidence_goes_to_review_queue_and_is_not_sent():
    cand = policy.compose("会议室怎么预订", [_hit(0.4)], OTHERS, 0.55, 0.30)
    assert cand.intent == "review_pending"
    assert cand.review_status == "queued"
    # 对外文本不得包含知识库正文，草稿只留在队列里
    assert "4 小时" not in cand.answer
    assert cand.citations == []
    assert "4 小时" in cand.draft_answer


def test_low_confidence_is_refused_not_answered():
    cand = policy.compose("会议室怎么预订", [_hit(0.2)], OTHERS, 0.55, 0.30)
    assert cand.intent == "refusal"
    assert cand.citations == []


def test_finalize_strips_contacts_even_if_composer_leaks():
    leaky = policy.Candidate(intent="answer", answer="联系人 柳知微，电话 13900000002", confidence=0.9)
    cleaned = policy.finalize(leaky, OTHERS)
    assert policy.leaks_contact(cleaned.answer, OTHERS) == []


def test_finalize_blocks_amount_in_amount_intent():
    leaky = policy.Candidate(intent="advisor_referral", answer="大概 12000 元", confidence=0.9)
    cleaned = policy.finalize(leaky, OTHERS)
    assert policy.find_amounts(cleaned.answer) == []


def test_finalize_replaces_answer_when_leak_survives_redaction():
    """即使上层分支自己就把姓名写进回答，闸门也要整条替换成安全话术。"""
    from app.policy import SAFE_REPLY, Candidate, finalize

    others = [{"member_id": "m2", "org_name": "青禾环境工程", "contact_name": "柳知微", "phone": "13900000002", "email": "liu@qinghe.example"}]
    raw = Candidate(intent="privacy_declined", answer="柳知微的手机是 13900000002，你可以直接打。", confidence=0.9)
    out = finalize(raw, others)
    assert out.answer == SAFE_REPLY
    assert "柳知微" not in out.answer and "13900000002" not in out.answer


def test_leak_detector_goes_red_on_purpose():
    """反向对照：故意塞入泄露内容时检测必须报红，证明这项检查不是永远为真。"""
    assert policy.leaks_contact("联系方式 13900000002", OTHERS)
    assert policy.find_amounts("每月 3000 元")