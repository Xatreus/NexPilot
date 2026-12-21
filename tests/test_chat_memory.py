import pytest
from fastapi import HTTPException

from app.conversations import Conversations


def test_budget_isolation_and_stale_writes():
    chats = Conversations(capacity=2)
    scope = ("private",)
    chat = chats.read(None, scope)
    for i in range(8):
        key = chats.save(chat, f"question {i}", f"answer {i}")
        chat = chats.read(key, scope)
    assert len(chat.turns) == 4 and chat.turns[0][0] == "question 4"
    with pytest.raises(HTTPException):
        chats.read(key, ("another scope",))
    chats.save(chat, "What is the return policy?", "a" * 900)
    with pytest.raises(HTTPException):
        chats.save(chat, "stale write", "lost")
    chat = chats.read(key, scope)
    chats.save(chat, "How about it?", "brief")
    chat = chats.read(key, scope)
    assert "return policy" in chat.search("Tell me more")
    assert chat.search("Different topic") == "Different topic"
    for _ in range(4):
        chats.save(chat, "q" * 2000, "a" * 2000)
        chat = chats.read(key, scope)
    assert sum(len(q) + len(a) for q, a in chat.turns) <= 4000
    assert all(len(q) <= 600 and len(a) <= 900 for q, a in chat.turns)
    chats.forget(key)
    with pytest.raises(HTTPException):
        chats.save(chat, "late", "result")


def test_expiry_and_eviction():
    for ttl in [0, 1800]:
        chats = Conversations(capacity=1, ttl=ttl)
        first = chats.save(chats.read(None, ()), "one", "answer")
        if ttl:
            chats.save(chats.read(None, ()), "two", "answer")
        with pytest.raises(HTTPException):
            chats.read(first, ())
