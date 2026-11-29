"""业务编排：会话、问答、工单、复核队列、中台会话日志。"""
from __future__ import annotations

from typing import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import kb as kb_mod
from .kb import KbDoc
from .models import (
    ChatMessage,
    ChatSession,
    KnowledgeEntry,
    Member,
    ReviewQueueItem,
    ServiceTicket,
    utcnow,
)
from .policy import Candidate, compose, finalize
from .settings import get_settings


def load_docs(session: Session, org_id: str) -> list[KbDoc]:
    rows = session.scalars(
        select(KnowledgeEntry).where(
            KnowledgeEntry.org_id == org_id,
            KnowledgeEntry.deleted_at.is_(None),
            KnowledgeEntry.status == "published",
        )
    ).all()
    return [
        KbDoc(
            id=r.id,
            code=r.code,
            title=r.title,
            body=r.body,
            jump_path=r.jump_path,
            keywords=tuple(k for k in r.keywords.split(",") if k),
        )
        for r in rows
    ]


def load_members(session: Session, org_id: str) -> list[dict]:
    rows = session.scalars(select(Member).where(Member.org_id == org_id, Member.deleted_at.is_(None))).all()
    return [
        {
            "member_id": r.id,
            "org_name": r.org_name,
            "contact_name": r.contact_name,
            "phone": r.phone,
            "email": r.email,
        }
        for r in rows
    ]


def open_session(session: Session, org_id: str, site_id: str, member_id: str, channel: str = "miniprogram") -> ChatSession:
    row = ChatSession(org_id=org_id, site_id=site_id, member_id=member_id, channel=channel, created_by=member_id)
    session.add(row)
    session.flush()
    return row


def _next_seq(session: Session, chat_session_id: str) -> int:
    """分配会话内序号。

    先对会话行加行锁（PostgreSQL 上即 SELECT ... FOR UPDATE，SQLite 方言自动忽略），
    让同一会话的并发提问串行取号；表上的 uq_chat_message_session_seq 唯一约束做最后一道兜底，
    真出现撞号会整体回滚，不会写出两条同号日志。
    """
    session.execute(select(ChatSession.id).where(ChatSession.id == chat_session_id).with_for_update())
    rows = session.scalars(select(ChatMessage.seq).where(ChatMessage.session_id == chat_session_id)).all()
    return (max(rows) + 1) if rows else 1


def ask(
    session: Session,
    chat_session: ChatSession,
    member: dict,
    question: str,
    all_members: list[dict],
) -> tuple[ChatMessage, Candidate]:
    """一次提问：检索 → 策略 → 闸门 → 落库（会话日志 + 工单 / 复核队列）。"""
    settings = get_settings()
    docs = load_docs(session, chat_session.org_id)
    hits = kb_mod.search(docs, question)
    others = [m for m in all_members if m["member_id"] != member["member_id"]]

    candidate = compose(
        question,
        hits,
        others,
        settings.confidence_high,
        settings.confidence_low,
    )
    candidate = finalize(candidate, others)

    seq = _next_seq(session, chat_session.id)
    top = candidate.citations[0] if candidate.citations else None
    message = ChatMessage(
        org_id=chat_session.org_id,
        site_id=chat_session.site_id,
        created_by=member["member_id"],
        session_id=chat_session.id,
        member_id=member["member_id"],
        seq=seq,
        question=question,
        answer=candidate.answer,
        intent=candidate.intent,
        confidence=float(candidate.confidence),
        review_status=candidate.review_status,
        kb_entry_id=top["id"] if top else None,
        kb_entry_code=top["code"] if top else None,
        ask_at=utcnow(),
    )
    session.add(message)
    session.flush()

    if candidate.need_ticket:
        ticket = ServiceTicket(
            org_id=chat_session.org_id,
            site_id=chat_session.site_id,
            created_by=member["member_id"],
            member_id=member["member_id"],
            session_id=chat_session.id,
            source_message_id=message.id,
            reason=f"会员在小程序管家会话中请求转人工：{question}",
        )
        session.add(ticket)
        session.flush()
        message.ticket_id = ticket.id

    if candidate.review_status == "queued":
        session.add(
            ReviewQueueItem(
                org_id=chat_session.org_id,
                site_id=chat_session.site_id,
                created_by=member["member_id"],
                message_id=message.id,
                member_id=member["member_id"],
                draft_answer=candidate.draft_answer or candidate.answer,
                confidence=float(candidate.confidence),
            )
        )
    session.flush()
    return message, candidate


def transcript(session: Session, chat_session_id: str) -> list[dict]:
    rows = session.scalars(
        select(ChatMessage).where(ChatMessage.session_id == chat_session_id).order_by(ChatMessage.seq)
    ).all()
    return [
        {
            "seq": r.seq,
            "question": r.question,
            "answer": r.answer,
            "intent": r.intent,
            "confidence": r.confidence,
            "review_status": r.review_status,
            "kb_entry_id": r.kb_entry_id,
            "kb_entry_code": r.kb_entry_code,
            "ticket_id": r.ticket_id,
            "ask_at": r.ask_at.isoformat() if r.ask_at else None,
        }
        for r in rows
    ]
