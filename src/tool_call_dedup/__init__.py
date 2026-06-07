"""tool-call-dedup-py — session-scoped exact-duplicate detection for tool calls."""

from __future__ import annotations

import hashlib
import json
import threading
from dataclasses import dataclass, field
from typing import Any, Callable


class DuplicateToolCall(Exception):
    """Raised when a duplicate tool call is detected."""

    def __init__(self, tool_name: str, call_hash: str) -> None:
        self.tool_name = tool_name
        self.call_hash = call_hash
        super().__init__(
            f"Duplicate call to '{tool_name}' (hash={call_hash[:8]}…) "
            "detected in this session."
        )


def _hash_call(tool_name: str, args: dict) -> str:
    """Compute a stable SHA-256 hash of (tool_name, args)."""
    payload = json.dumps(
        {"tool": tool_name, "args": args},
        sort_keys=True,
        ensure_ascii=False,
        default=str,
    )
    return hashlib.sha256(payload.encode()).hexdigest()


@dataclass
class DedupFilter:
    """
    Session-scoped exact-duplicate detector for tool calls.

    Each unique (tool_name, args) pair is hashed. The second call with the
    same hash raises DuplicateToolCall. Thread-safe.

    Example::

        dedup = DedupFilter()

        dedup.check("search", {"query": "python"})   # OK
        dedup.check("search", {"query": "python"})   # raises DuplicateToolCall

        # Or wrap functions
        @dedup.wrap("search")
        def search(query: str) -> list[str]:
            ...

        search(query="python")  # OK
        search(query="python")  # raises DuplicateToolCall
    """

    _seen: set = field(default_factory=set, init=False, repr=False)
    _lock: threading.Lock = field(
        default_factory=threading.Lock, init=False, repr=False
    )

    def check(self, tool_name: str, args: dict | None = None) -> str:
        """
        Check for duplicates and record this call.

        Args:
            tool_name: Name of the tool being called.
            args: Keyword arguments for the call.

        Returns:
            The call hash string.

        Raises:
            DuplicateToolCall: If this exact (tool_name, args) was seen before.
        """
        args = args or {}
        call_hash = _hash_call(tool_name, args)
        with self._lock:
            if call_hash in self._seen:
                raise DuplicateToolCall(tool_name, call_hash)
            self._seen.add(call_hash)
        return call_hash

    def is_duplicate(self, tool_name: str, args: dict | None = None) -> bool:
        """Return True if this call was seen before, without raising."""
        call_hash = _hash_call(tool_name, args or {})
        with self._lock:
            return call_hash in self._seen

    def record(self, tool_name: str, args: dict | None = None) -> str:
        """Record a call without checking. Returns the hash."""
        call_hash = _hash_call(tool_name, args or {})
        with self._lock:
            self._seen.add(call_hash)
        return call_hash

    def reset(self) -> None:
        """Clear all recorded call hashes."""
        with self._lock:
            self._seen.clear()

    @property
    def seen_count(self) -> int:
        """Number of unique calls recorded."""
        with self._lock:
            return len(self._seen)

    def wrap(self, tool_name: str) -> Callable:
        """Decorator that applies duplicate detection to a tool function.

        Positional and keyword arguments are normalized against the wrapped
        function's signature so that ``f("x")`` and ``f(query="x")`` are
        treated as the same call, and calls with different positional
        arguments are correctly distinguished.
        """
        import functools
        import inspect

        def decorator(fn: Callable) -> Callable:
            try:
                sig = inspect.signature(fn)
            except (TypeError, ValueError):
                sig = None

            @functools.wraps(fn)
            def wrapper(*args: Any, **kwargs: Any) -> Any:
                if sig is not None:
                    bound = sig.bind(*args, **kwargs)
                    bound.apply_defaults()
                    call_args = dict(bound.arguments)
                else:
                    call_args = dict(kwargs)
                self.check(tool_name, call_args)
                return fn(*args, **kwargs)

            return wrapper

        return decorator


__all__ = ["DedupFilter", "DuplicateToolCall"]
