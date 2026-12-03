"""Unified Intermediate Representation (UIR) for agent sessions."""
from __future__ import annotations
from dataclasses import dataclass, field, asdict
from typing import Any, Optional
import json


@dataclass
class ToolCall:
    call_id: str
    name: str
    arguments: dict
    output: Optional[str] = None
    status: str = "completed"  # completed | error | pending
    start_ms: Optional[int] = None
    end_ms: Optional[int] = None


@dataclass
class Block:
    # kind: text | reasoning | tool | file
    kind: str
    text: str = ""
    tool: Optional[ToolCall] = None
    extra: dict = field(default_factory=dict)


@dataclass
class Message:
    role: str  # user | assistant
    blocks: list = field(default_factory=list)
    time_ms: Optional[int] = None
    model: Optional[str] = None
    provider: Optional[str] = None
    agent: Optional[str] = None
    raw_id: Optional[str] = None


@dataclass
class SessionMeta:
    source: str  # opencode | dsh | workbuddy | antigravity
    session_id: str
    title: str = ""
    cwd: str = ""
    created_ms: Optional[int] = None
    updated_ms: Optional[int] = None
    native_archived: Optional[bool] = None  # None = agent has no native archive
    message_count: int = 0
    path: str = ""  # native storage locator
    excerpt: str = ""  # first real user message, whitespace-collapsed (list view preview)


def make_excerpt(text: str, limit: int = 160) -> str:
    """Collapse whitespace and cut to `limit` chars for list previews."""
    s = " ".join((text or "").split())
    return s if len(s) <= limit else s[:limit].rstrip() + "…"


@dataclass
class Session:
    meta: SessionMeta
    messages: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    def to_json(self, **kw) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, **kw)

    def to_transcript(self, max_tool_output: int = 2000) -> str:
        """Plain-text fallback used when native write is impossible."""
        out = []
        for m in self.messages:
            for b in m.blocks:
                if b.kind == "text":
                    out.append(f"[{m.role}] {b.text}")
                elif b.kind == "reasoning":
                    continue
                elif b.kind == "tool" and b.tool:
                    t = b.tool
                    o = (t.output or "")[:max_tool_output]
                    out.append(f"[tool:{t.name}] {json.dumps(t.arguments, ensure_ascii=False)[:500]}\n-> {o}")
        return "\n\n".join(out)
