"""Tests for tool-call-dedup-py."""

import pytest
from tool_call_dedup import DedupFilter, DuplicateToolCall


def test_first_call_allowed():
    dedup = DedupFilter()
    dedup.check("search", {"query": "python"})  # should not raise


def test_duplicate_raises():
    dedup = DedupFilter()
    dedup.check("search", {"query": "python"})
    with pytest.raises(DuplicateToolCall) as exc_info:
        dedup.check("search", {"query": "python"})
    assert exc_info.value.tool_name == "search"
    assert len(exc_info.value.call_hash) == 64  # SHA-256 hex
    assert "search" in str(exc_info.value)


def test_different_args_allowed():
    dedup = DedupFilter()
    dedup.check("search", {"query": "python"})
    dedup.check("search", {"query": "java"})  # different args — OK


def test_different_tools_allowed():
    dedup = DedupFilter()
    dedup.check("search", {"query": "python"})
    dedup.check("fetch", {"query": "python"})  # different tool — OK


def test_empty_args():
    dedup = DedupFilter()
    dedup.check("ping", {})
    with pytest.raises(DuplicateToolCall):
        dedup.check("ping", {})


def test_none_args_treated_as_empty():
    dedup = DedupFilter()
    dedup.check("ping", None)
    with pytest.raises(DuplicateToolCall):
        dedup.check("ping", None)


def test_is_duplicate_returns_true():
    dedup = DedupFilter()
    dedup.check("t", {"x": 1})
    assert dedup.is_duplicate("t", {"x": 1}) is True


def test_is_duplicate_returns_false():
    dedup = DedupFilter()
    assert dedup.is_duplicate("t", {"x": 1}) is False


def test_record_without_check():
    dedup = DedupFilter()
    dedup.record("t", {"x": 1})
    assert dedup.is_duplicate("t", {"x": 1}) is True
    # Does not raise
    dedup.record("t", {"x": 1})  # record again — no raise


def test_seen_count():
    dedup = DedupFilter()
    assert dedup.seen_count == 0
    dedup.check("a", {"x": 1})
    assert dedup.seen_count == 1
    dedup.check("b", {"x": 1})
    assert dedup.seen_count == 2


def test_reset():
    dedup = DedupFilter()
    dedup.check("t", {"x": 1})
    dedup.reset()
    assert dedup.seen_count == 0
    dedup.check("t", {"x": 1})  # should work after reset


def test_wrap_decorator():
    dedup = DedupFilter()

    @dedup.wrap("greet")
    def greet(name=None):
        return f"Hello, {name}!"

    assert greet(name="Alice") == "Hello, Alice!"
    with pytest.raises(DuplicateToolCall):
        greet(name="Alice")
    # Different args should work
    assert greet(name="Bob") == "Hello, Bob!"


def test_arg_order_invariant():
    """Args with the same keys and values in different order should produce same hash."""
    dedup = DedupFilter()
    dedup.check("t", {"a": 1, "b": 2})
    with pytest.raises(DuplicateToolCall):
        dedup.check("t", {"b": 2, "a": 1})


def test_check_returns_hash():
    dedup = DedupFilter()
    h = dedup.check("t", {"x": 1})
    assert isinstance(h, str)
    assert len(h) == 64


def test_wrap_positional_args_distinct():
    """Different positional arguments must not be treated as duplicates."""
    dedup = DedupFilter()

    @dedup.wrap("search")
    def search(query=None):
        return query

    assert search("python") == "python"
    # Different positional value — must be allowed.
    assert search("java") == "java"
    # Same positional value — must raise.
    with pytest.raises(DuplicateToolCall):
        search("python")


def test_wrap_positional_and_keyword_equivalent():
    """A positional call and an equivalent keyword call are the same call."""
    dedup = DedupFilter()

    @dedup.wrap("search")
    def search(query=None):
        return query

    search("python")
    with pytest.raises(DuplicateToolCall):
        search(query="python")


def test_wrap_multiple_positional_args():
    dedup = DedupFilter()

    @dedup.wrap("op")
    def op(a, b):
        return a + b

    assert op(1, 2) == 3
    assert op(2, 3) == 5  # different args — allowed
    with pytest.raises(DuplicateToolCall):
        op(1, 2)  # duplicate
    with pytest.raises(DuplicateToolCall):
        op(a=1, b=2)  # equivalent to op(1, 2)
