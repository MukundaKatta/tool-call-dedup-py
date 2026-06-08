"""Tests for tool-call-dedup-py.

These tests use only the Python standard library (``unittest``) so they run
without any third-party dependencies::

    python3 -m unittest discover -s tests
"""

import threading
import unittest

from tool_call_dedup import DedupFilter, DuplicateToolCall


class CheckBehaviourTests(unittest.TestCase):
    def test_first_call_allowed(self):
        dedup = DedupFilter()
        # Should not raise.
        dedup.check("search", {"query": "python"})

    def test_duplicate_raises(self):
        dedup = DedupFilter()
        dedup.check("search", {"query": "python"})
        with self.assertRaises(DuplicateToolCall) as ctx:
            dedup.check("search", {"query": "python"})
        self.assertEqual(ctx.exception.tool_name, "search")
        self.assertEqual(len(ctx.exception.call_hash), 64)  # SHA-256 hex
        self.assertIn("search", str(ctx.exception))

    def test_different_args_allowed(self):
        dedup = DedupFilter()
        dedup.check("search", {"query": "python"})
        dedup.check("search", {"query": "java"})  # different args — OK

    def test_different_tools_allowed(self):
        dedup = DedupFilter()
        dedup.check("search", {"query": "python"})
        dedup.check("fetch", {"query": "python"})  # different tool — OK

    def test_empty_args(self):
        dedup = DedupFilter()
        dedup.check("ping", {})
        with self.assertRaises(DuplicateToolCall):
            dedup.check("ping", {})

    def test_none_args_treated_as_empty(self):
        dedup = DedupFilter()
        dedup.check("ping", None)
        with self.assertRaises(DuplicateToolCall):
            dedup.check("ping", None)

    def test_none_args_equals_empty_dict(self):
        dedup = DedupFilter()
        dedup.check("ping", None)
        with self.assertRaises(DuplicateToolCall):
            dedup.check("ping", {})

    def test_check_returns_hash(self):
        dedup = DedupFilter()
        call_hash = dedup.check("t", {"x": 1})
        self.assertIsInstance(call_hash, str)
        self.assertEqual(len(call_hash), 64)

    def test_arg_order_invariant(self):
        """Same keys/values in a different order produce the same hash."""
        dedup = DedupFilter()
        dedup.check("t", {"a": 1, "b": 2})
        with self.assertRaises(DuplicateToolCall):
            dedup.check("t", {"b": 2, "a": 1})

    def test_value_types_distinguished(self):
        """Different value types are not collapsed into the same call."""
        dedup = DedupFilter()
        dedup.check("t", {"x": 1})
        # "1" (str) must be distinct from 1 (int).
        dedup.check("t", {"x": "1"})


class NonRaisingTests(unittest.TestCase):
    def test_is_duplicate_returns_true(self):
        dedup = DedupFilter()
        dedup.check("t", {"x": 1})
        self.assertTrue(dedup.is_duplicate("t", {"x": 1}))

    def test_is_duplicate_returns_false(self):
        dedup = DedupFilter()
        self.assertFalse(dedup.is_duplicate("t", {"x": 1}))

    def test_is_duplicate_does_not_record(self):
        """is_duplicate must be read-only and not mark the call as seen."""
        dedup = DedupFilter()
        self.assertFalse(dedup.is_duplicate("t", {"x": 1}))
        self.assertFalse(dedup.is_duplicate("t", {"x": 1}))
        self.assertEqual(dedup.seen_count, 0)

    def test_record_without_check(self):
        dedup = DedupFilter()
        dedup.record("t", {"x": 1})
        self.assertTrue(dedup.is_duplicate("t", {"x": 1}))
        # Recording again does not raise.
        dedup.record("t", {"x": 1})

    def test_record_returns_hash(self):
        dedup = DedupFilter()
        call_hash = dedup.record("t", {"x": 1})
        self.assertEqual(len(call_hash), 64)


class StateTests(unittest.TestCase):
    def test_seen_count(self):
        dedup = DedupFilter()
        self.assertEqual(dedup.seen_count, 0)
        dedup.check("a", {"x": 1})
        self.assertEqual(dedup.seen_count, 1)
        dedup.check("b", {"x": 1})
        self.assertEqual(dedup.seen_count, 2)

    def test_seen_count_does_not_grow_on_duplicate_attempt(self):
        dedup = DedupFilter()
        dedup.check("a", {"x": 1})
        with self.assertRaises(DuplicateToolCall):
            dedup.check("a", {"x": 1})
        self.assertEqual(dedup.seen_count, 1)

    def test_reset(self):
        dedup = DedupFilter()
        dedup.check("t", {"x": 1})
        dedup.reset()
        self.assertEqual(dedup.seen_count, 0)
        dedup.check("t", {"x": 1})  # works again after reset


class WrapTests(unittest.TestCase):
    def test_wrap_decorator(self):
        dedup = DedupFilter()

        @dedup.wrap("greet")
        def greet(name=None):
            return f"Hello, {name}!"

        self.assertEqual(greet(name="Alice"), "Hello, Alice!")
        with self.assertRaises(DuplicateToolCall):
            greet(name="Alice")
        # Different args still work.
        self.assertEqual(greet(name="Bob"), "Hello, Bob!")

    def test_wrap_preserves_metadata(self):
        dedup = DedupFilter()

        @dedup.wrap("greet")
        def greet(name=None):
            """Greet someone."""
            return name

        self.assertEqual(greet.__name__, "greet")
        self.assertEqual(greet.__doc__, "Greet someone.")

    def test_wrap_positional_args_distinct(self):
        """Different positional arguments are not treated as duplicates."""
        dedup = DedupFilter()

        @dedup.wrap("search")
        def search(query=None):
            return query

        self.assertEqual(search("python"), "python")
        self.assertEqual(search("java"), "java")  # different value — allowed
        with self.assertRaises(DuplicateToolCall):
            search("python")  # duplicate

    def test_wrap_positional_and_keyword_equivalent(self):
        """A positional call and an equivalent keyword call are the same call."""
        dedup = DedupFilter()

        @dedup.wrap("search")
        def search(query=None):
            return query

        search("python")
        with self.assertRaises(DuplicateToolCall):
            search(query="python")

    def test_wrap_multiple_positional_args(self):
        dedup = DedupFilter()

        @dedup.wrap("op")
        def op(a, b):
            return a + b

        self.assertEqual(op(1, 2), 3)
        self.assertEqual(op(2, 3), 5)  # different args — allowed
        with self.assertRaises(DuplicateToolCall):
            op(1, 2)  # duplicate
        with self.assertRaises(DuplicateToolCall):
            op(a=1, b=2)  # equivalent to op(1, 2)

    def test_wrap_default_value_counts(self):
        """Defaults are applied, so an explicit call equals a defaulted one."""
        dedup = DedupFilter()

        @dedup.wrap("f")
        def f(x=5):
            return x

        f()  # x defaults to 5
        with self.assertRaises(DuplicateToolCall):
            f(5)  # same effective args as the defaulted call

    def test_wrap_variadic_args(self):
        dedup = DedupFilter()

        @dedup.wrap("v")
        def v(*args, **kwargs):
            return (args, kwargs)

        self.assertEqual(v(1, 2), ((1, 2), {}))
        with self.assertRaises(DuplicateToolCall):
            v(1, 2)
        self.assertEqual(v(3), ((3,), {}))  # different args — allowed


class ThreadSafetyTests(unittest.TestCase):
    def test_concurrent_distinct_calls(self):
        """Recording distinct calls from many threads keeps an exact count."""
        dedup = DedupFilter()
        count = 200

        def worker(i):
            dedup.check("t", {"i": i})

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(count)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(dedup.seen_count, count)

    def test_concurrent_identical_calls_dedup(self):
        """Exactly one thread succeeds for an identical concurrent call."""
        dedup = DedupFilter()
        successes = []
        duplicates = []
        barrier = threading.Barrier(50)

        def worker():
            barrier.wait()
            try:
                dedup.check("t", {"x": 1})
                successes.append(1)
            except DuplicateToolCall:
                duplicates.append(1)

        threads = [threading.Thread(target=worker) for _ in range(50)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(len(successes), 1)
        self.assertEqual(len(duplicates), 49)
        self.assertEqual(dedup.seen_count, 1)


if __name__ == "__main__":
    unittest.main()
