"""
Trace Store
===========
Persists DecisionTrace objects and lets you replay a chain of decisions
for a given agent (or a whole multi-agent task) in order.

Follows the same dual-layer pattern as your AEGIS memory system:
Redis-backed when available, in-process dict fallback otherwise.
This keeps VERITAS runnable standalone (e.g. in tests, in a demo)
without requiring infra to be up.
"""

from __future__ import annotations

import json
import logging
from typing import Optional

from .models import DecisionTrace

logger = logging.getLogger("veritas.trace_store")

try:
    import redis.asyncio as aioredis
    REDIS_AVAILABLE = True
except ImportError:
    REDIS_AVAILABLE = False


class TraceStore:
    """Append-only store for decision traces, queryable by agent or chain."""

    def __init__(self, redis_url: Optional[str] = None, namespace: str = "veritas:trace"):
        self.namespace = namespace
        self._redis = None
        self._memory: dict[str, DecisionTrace] = {}
        self._by_agent: dict[str, list[str]] = {}   # agent_id -> [trace_id, ...] in order
        self._redis_url = redis_url

    async def connect(self) -> bool:
        """Attempt Redis connection; silently fall back to memory on failure."""
        if not REDIS_AVAILABLE or not self._redis_url:
            logger.info("veritas.trace_store: running in-memory (no redis configured)")
            return False
        try:
            self._redis = aioredis.from_url(self._redis_url, decode_responses=True)
            await self._redis.ping()
            logger.info("veritas.trace_store: connected to redis")
            return True
        except Exception as e:
            logger.warning(f"veritas.trace_store: redis unavailable ({e}), falling back to memory")
            self._redis = None
            return False

    async def record(self, trace: DecisionTrace) -> str:
        """Persist a trace. Returns trace_id."""
        if self._redis:
            key = f"{self.namespace}:{trace.trace_id}"
            await self._redis.set(key, json.dumps(trace.to_dict()))
            await self._redis.rpush(f"{self.namespace}:agent:{trace.agent_id}", trace.trace_id)
        else:
            self._memory[trace.trace_id] = trace
            self._by_agent.setdefault(trace.agent_id, []).append(trace.trace_id)
        return trace.trace_id

    async def get(self, trace_id: str) -> Optional[DecisionTrace]:
        if self._redis:
            raw = await self._redis.get(f"{self.namespace}:{trace_id}")
            return DecisionTrace.from_dict(json.loads(raw)) if raw else None
        return self._memory.get(trace_id)

    async def get_chain_for_agent(self, agent_id: str, limit: int = 50) -> list[DecisionTrace]:
        """Return the most recent decision traces for an agent, oldest first."""
        if self._redis:
            ids = await self._redis.lrange(f"{self.namespace}:agent:{agent_id}", -limit, -1)
        else:
            ids = self._by_agent.get(agent_id, [])[-limit:]
        traces = []
        for tid in ids:
            t = await self.get(tid)
            if t:
                traces.append(t)
        return traces

    async def replay_reasoning_chain(self, trace_id: str) -> list[DecisionTrace]:
        """
        Walk parent_trace_id links backward from a given trace to reconstruct
        the full multi-step reasoning chain that led to it. This is the core
        "why did the agent do X" replay capability.
        """
        chain = []
        current_id = trace_id
        seen = set()
        while current_id and current_id not in seen:
            seen.add(current_id)
            trace = await self.get(current_id)
            if not trace:
                break
            chain.append(trace)
            current_id = trace.parent_trace_id
        return list(reversed(chain))
