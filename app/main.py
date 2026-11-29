"""接口层：对外是 TDesign + TypeScript 小程序调用的 JSON 接口，对内是中台 /service/* 台账接口。

S3-MINI（会员小程序 v1）与 S3-KB（知识库带出处问答）在本单里以接口桩替代，
对接点见 README「与 S3-MINI / S3-KB 的对接点」一节。
"""
from __future__ import annotations

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from . import service
from .db import session_scope
from .models import ChatMessage, ChatSession, KnowledgeEntry, Member, ReviewQueueItem, ServiceTicket
from .settings import get_settings

app = FastAPI(title="butler-chat-e2e", version="1.0.0")


class OpenSessionIn(BaseModel):
    member_id: str
    channel: str = "miniprogram"


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=500)


@app.get("/healthz")
def healthz() -> dict:
    return {"status": "ok"}


@app.get("/kb/entries")
def list_kb() -> dict:
    settings = get_settings()
    with session_scope() as s:
        rows = s.scalars(
            select(KnowledgeEntry).where(
                KnowledgeEntry.org_id == settings.org_id,
                KnowledgeEntry.deleted_at.is_(None),
            ).order_by(KnowledgeEntry.code)
        ).all()
        return {
            "items": [
                {"id": r.id, "code": r.code, "title": r.title, "jump_path": r.jump_path, "status": r.status}
                for r in rows
            ]
        }


@app.get("/api/v1/kb/entries")
def list_kb_v1() -> dict:
    return list_kb()


@app.get("/members")
def list_members() -> dict:
    settings = get_settings()
    with session_scope() as s:
        rows = s.scalars(select(Member).where(Member.org_id == settings.org_id)).all()
        return {
            "items": [
                {"member_id": r.id, "org_name": r.org_name, "status": r.status} for r in rows
            ]
        }


@app.post("/api/v1/butler/sessions")
def open_chat_session(body: OpenSessionIn) -> dict:
    settings = get_settings()
    with session_scope() as s:
        member = s.scalar(select(Member).where(Member.id == body.member_id, Member.deleted_at.is_(None)))
        if member is None:
            raise HTTPException(status_code=404, detail="member_not_found")
        row = service.open_session(s, settings.org_id, settings.site_id, member.id, body.channel)
        return {"session_id": row.id, "member_id": member.id, "channel": row.channel}


@app.post("/api/v1/butler/sessions/{session_id}/messages")
def ask_in_session(session_id: str, body: AskIn) -> dict:
    """小程序 pages/butler/chat 的发送接口：返回回答、出处、置信度与是否建单。"""
    with session_scope() as s:
        chat_session = s.scalar(select(ChatSession).where(ChatSession.id == session_id, ChatSession.deleted_at.is_(None)))
        if chat_session is None:
            raise HTTPException(status_code=404, detail="session_not_found")
        members = service.load_members(s, chat_session.org_id)
        me = next((m for m in members if m["member_id"] == chat_session.member_id), None)
        if me is None:
            raise HTTPException(status_code=404, detail="member_not_found")
        message, candidate = service.ask(s, chat_session, me, body.question, members)
        return {
            "session_id": chat_session.id,
            "message_id": message.id,
            "seq": message.seq,
            "question": message.question,
            "answer": message.answer,
            "intent": message.intent,
            "confidence": message.confidence,
            "review_status": message.review_status,
            "citations": candidate.citations,
            "ticket_id": message.ticket_id,
            "ask_at": message.ask_at.isoformat() if message.ask_at else None,
        }


@app.get("/api/v1/butler/sessions/{session_id}/messages")
def session_messages(session_id: str) -> dict:
    with session_scope() as s:
        chat_session = s.scalar(select(ChatSession).where(ChatSession.id == session_id))
        if chat_session is None:
            raise HTTPException(status_code=404, detail="session_not_found")
        return {"session_id": session_id, "items": service.transcript(s, session_id)}


def _ticket_payload(s, ticket: ServiceTicket) -> dict:
    messages = s.scalars(
        select(ChatMessage).where(ChatMessage.session_id == ticket.session_id).order_by(ChatMessage.seq)
    ).all()
    member = s.scalar(select(Member).where(Member.id == ticket.member_id))
    return {
        "ticket_id": ticket.id,
        "member_id": ticket.member_id,
        "member_org": member.org_name if member else None,
        "session_id": ticket.session_id,
        "source_message_id": ticket.source_message_id,
        "reason": ticket.reason,
        "status": ticket.status,
        "created_at": ticket.created_at.isoformat() if ticket.created_at else None,
        "transcript": [
            {"seq": m.seq, "question": m.question, "answer": m.answer, "intent": m.intent,
             "kb_entry_code": m.kb_entry_code, "ask_at": m.ask_at.isoformat() if m.ask_at else None}
            for m in messages
        ],
    }


@app.get("/service/tickets")
def list_tickets() -> dict:
    """中台工单列表：每条工单附完整会话记录。"""
    with session_scope() as s:
        rows = s.scalars(
            select(ServiceTicket).where(ServiceTicket.deleted_at.is_(None)).order_by(ServiceTicket.created_at)
        ).all()
        return {"items": [_ticket_payload(s, t) for t in rows], "total": len(rows)}


@app.get("/api/v1/service/tickets")
def list_tickets_v1() -> dict:
    return list_tickets()


@app.get("/service/session-logs")
def session_logs() -> dict:
    """中台会话日志：会员、时间、问题、回答、出处 ID。条数必须与提问数一致。"""
    with session_scope() as s:
        rows = s.scalars(select(ChatMessage).order_by(ChatMessage.ask_at, ChatMessage.seq)).all()
        members = {m.id: m for m in s.scalars(select(Member)).all()}
        items = [
            {
                "message_id": r.id,
                "member_id": r.member_id,
                "member_org": members[r.member_id].org_name if r.member_id in members else None,
                "session_id": r.session_id,
                "seq": r.seq,
                "asked_at": r.ask_at.isoformat() if r.ask_at else None,
                "question": r.question,
                "answer": r.answer,
                "intent": r.intent,
                "kb_entry_id": r.kb_entry_id,
                "kb_entry_code": r.kb_entry_code,
                "ticket_id": r.ticket_id,
                "review_status": r.review_status,
            }
            for r in rows
        ]
        return {"items": items, "total": len(items)}


@app.get("/service/review-queue")
def review_queue() -> dict:
    """低置信度回答的员工复核队列：这些回答没有直接对外发送。"""
    with session_scope() as s:
        rows = s.scalars(select(ReviewQueueItem).order_by(ReviewQueueItem.created_at)).all()
        return {
            "items": [
                {"id": r.id, "message_id": r.message_id, "member_id": r.member_id,
                 "draft_answer": r.draft_answer, "confidence": r.confidence, "status": r.status}
                for r in rows
            ],
            "total": len(rows),
        }
