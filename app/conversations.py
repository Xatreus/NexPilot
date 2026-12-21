"""Short-lived, application-owned context. Never store provider messages or credentials."""

import re
import time
from collections import OrderedDict
from dataclasses import dataclass
from threading import Lock
from typing import Annotated
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, Field

ConversationId = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]


class Forget(BaseModel):
    conversation_id: ConversationId


@dataclass(frozen=True)
class Conversation:
    scope: tuple
    turns: tuple[tuple[str, str], ...] = ()
    key: str | None = None

    def history(self):
        # Fresh data for each operation. No system, tool or provider-specific roles.
        return [{"question": q, "answer": a} for q, a in self.turns]

    def search(self, question: str) -> str:
        # Only expand referential queries. New topics must stand on their own.
        follow_up = re.compile(
            r"(?i)\b(it|its|they|their|them|this|these|those|that|same|previous|above)\b"
            r"|^(and |what about |how about |tell me more|why\b|elaborate\b)",
        )
        if self.turns and follow_up.search(question):
            # Keep the original subject through several short follow-ups.
            topic = next(
                (q for q, _ in reversed(self.turns) if not follow_up.search(q)),
                self.turns[-1][0],
            )
            return (question + " " + topic[:300])[:2000].strip()
        return question


class Conversations:
    """Bounded to this app instance. Never hold a lock during inference."""

    def __init__(self, capacity=256, ttl=1800):
        self.capacity = capacity
        self.ttl = ttl
        self.lock = Lock()
        self.entries = OrderedDict()

    def _purge(self):
        now = time.monotonic()
        while self.entries and next(iter(self.entries.values()))[0] <= now:
            self.entries.popitem(last=False)

    def read(self, key, scope) -> Conversation:
        if not key:
            return Conversation(scope)
        with self.lock:
            self._purge()
            entry = self.entries.get(key)
            if not entry or entry[1].scope != scope:
                raise HTTPException(409, "Conversation unavailable. Start a new chat.")
            return entry[1]

    def save(self, prior: Conversation, question: str, answer: str) -> str:
        # Keep up to four complete pairs within a 4,000 character history budget.
        turns = ((question[:600], answer[:900]),)
        remaining = 4000 - sum(map(len, turns[0]))
        for pair in reversed(prior.turns[-3:]):
            remaining -= sum(map(len, pair))
            if remaining < 0:
                break
            turns = (pair, *turns)
        with self.lock:
            self._purge()
            key = prior.key or uuid4().hex
            if prior.key:
                current = self.entries.get(key)
                if not current or current[1] is not prior:
                    raise HTTPException(409, "Conversation changed. Start a new chat.")
                del self.entries[key]
            self.entries[key] = (
                time.monotonic() + self.ttl,
                Conversation(prior.scope, turns, key),
            )
            while len(self.entries) > self.capacity:
                self.entries.popitem(last=False)
            return key

    def clear(self):
        with self.lock:
            self.entries.clear()

    def forget(self, key):
        with self.lock:
            self.entries.pop(key, None)
