# tool-call-dedup-py

Session-scoped exact-duplicate detection for LLM tool calls. Prevents the same tool+args combination from being called twice in one session.

## Install

```bash
pip install tool-call-dedup-py
```

## Usage

```python
from tool_call_dedup import DedupFilter, DuplicateToolCall

dedup = DedupFilter()

# Raises DuplicateToolCall on the second identical call
dedup.check("search", {"query": "python"})   # OK
dedup.check("search", {"query": "python"})   # raises DuplicateToolCall

# Different args or tools are always allowed
dedup.check("search", {"query": "java"})     # OK — different args
dedup.check("fetch", {"query": "python"})    # OK — different tool

# Non-raising check
if dedup.is_duplicate("search", {"query": "python"}):
    ...

# Record without raising
dedup.record("search", {"q": "go"})

# Wrap a tool function
@dedup.wrap("search")
def search(query=None) -> list[str]:
    ...

# Reset the session
dedup.reset()
print(dedup.seen_count)  # 0
```

## Notes

- Args are serialized with `json.dumps(sort_keys=True)` for order-invariant hashing
- Hashes are SHA-256; collision probability is negligible for agent session sizes

## License

MIT
