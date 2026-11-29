"""验收标准二：中台会话日志条数与提问数一致，出处 ID 可回查到知识条目。"""
from __future__ import annotations

MEMBER = "33333333-3333-4333-8333-333333333333"
QUESTIONS = [
    "会议室可以预订多久？需要提前几天？",
    "明天会不会下雨？",
    "帮我转人工",
    "续租两年要付多少钱？",
    "快递可以代收吗？",
]


def _open(client):
    return client.post("/api/v1/butler/sessions", json={"member_id": MEMBER}).json()["session_id"]


def test_log_count_equals_question_count(client):
    sid = _open(client)
    for q in QUESTIONS:
        client.post(f"/api/v1/butler/sessions/{sid}/messages", json={"question": q})
    logs = client.get("/service/session-logs").json()
    assert logs["total"] == len(QUESTIONS)
    assert len(logs["items"]) == len(QUESTIONS)
    assert [row["question"] for row in logs["items"]] == QUESTIONS


def test_every_log_row_has_member_time_question_answer(client):
    sid = _open(client)
    client.post(f"/api/v1/butler/sessions/{sid}/messages", json={"question": QUESTIONS[0]})
    row = client.get("/service/session-logs").json()["items"][0]
    assert row["member_id"] == MEMBER
    assert row["member_org"] == "云杉智造科技（虚构）"
    assert row["asked_at"]
    assert row["question"] == QUESTIONS[0]
    assert row["answer"]
    assert row["session_id"] == sid


def test_citation_id_traces_back_to_kb_entry(client):
    sid = _open(client)
    client.post(f"/api/v1/butler/sessions/{sid}/messages", json={"question": QUESTIONS[0]})
    row = client.get("/service/session-logs").json()["items"][0]
    assert row["kb_entry_id"]
    assert row["kb_entry_code"] == "KB-001"
    entries = client.get("/kb/entries").json()["items"]
    targets = [e for e in entries if e["id"] == row["kb_entry_id"]]
    assert len(targets) == 1
    assert targets[0]["code"] == "KB-001"
    assert targets[0]["title"] == "会议室预订规则"


def test_all_citation_ids_in_a_full_run_are_traceable(client):
    sid = _open(client)
    for q in QUESTIONS:
        client.post(f"/api/v1/butler/sessions/{sid}/messages", json={"question": q})
    entries = {e["id"]: e for e in client.get("/kb/entries").json()["items"]}
    logs = client.get("/service/session-logs").json()["items"]
    cited = [row for row in logs if row["kb_entry_id"]]
    assert cited, "至少要有一行带出处"
    for row in cited:
        assert row["kb_entry_id"] in entries, f"出处 ID 回查不到：{row['kb_entry_id']}"
        assert entries[row["kb_entry_id"]]["code"] == row["kb_entry_code"]


def test_session_transcript_matches_log_rows(client):
    sid = _open(client)
    for q in QUESTIONS:
        client.post(f"/api/v1/butler/sessions/{sid}/messages", json={"question": q})
    transcript = client.get(f"/api/v1/butler/sessions/{sid}/messages").json()["items"]
    logs = client.get("/service/session-logs").json()["items"]
    assert len(transcript) == len(QUESTIONS)
    assert [t["question"] for t in transcript] == [l["question"] for l in logs]
