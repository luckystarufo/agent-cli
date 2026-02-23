# 04 — Context Management Pipeline

Long agentic sessions produce enormous message histories. Left unmanaged, they
hit the 200k-token context limit, causing failed API calls and lost work. The
pipeline below keeps `Agent.messages` lean through three complementary
mechanisms applied in sequence.

---

## The Full Pipeline

```
Each API call
      │
      ▼
[1] _microcompact()          — in-place, no API, no new messages
      │
      ▼
[2] _drain_background_notifications()  — inject finished async work
      │
      ▼
[3] _stream_response()       — actual API call
      │
[at start of turn, before the loop]
      ▼
[0] auto-compact check       — only when ratio ≥ 90 %
```

Steps 1–2 form `_preflight()`, which runs at the top of every loop iteration
in `run_turn()`. Step 0 runs once per user turn, before the loop starts.

---

## Step 0 — Auto-Compact (Macro Compression)

**Where**: `agent.py:run_turn()`, before the while loop
**Trigger**: `last_input_tokens / 200_000 ≥ 0.90`
**Thresholds**:
- `COMPACT_WARNING_THRESHOLD = 0.80` — prints a warning, asks user to `/compact`
- `COMPACT_AUTO_THRESHOLD = 0.90` — triggers automatically without user input

`summarize_conversation()` in `compact.py`:
1. Converts `self.messages` to a flat text transcript, truncating tool results
   to 500 chars and skipping `thinking` blocks.
2. Calls a fast model (Sonnet if the main model is Opus) with a structured
   summarisation prompt.
3. Returns a **single new user message** that replaces the entire history.

The returned message includes an **identity re-injection header**:

```
[You are Agent CLI, an AI coding assistant. Current working directory: /path]
[The conversation was compacted. Summary of the previous session:]

<summary>

[Continue from where we left off. The user's next message follows.]
```

This re-grounds the model in its role after a history wipe, preventing
"who am I?" drift in long sessions that compound multiple compactions.

---

## Step 1 — Microcompact (In-Place Trimming)

**Where**: `agent.py:_microcompact()`
**Trigger**: more than 3 tool-result messages in history
**Cost**: zero — no API call, pure string slicing

When many tool results have accumulated, the oldest ones are usually redundant
— the model needed them at the time but not any more. Microcompact trims each
old result to `200 + 200` chars (head + tail), preserving just enough for the
model to recognise what happened:

```python
block["content"] = (
    content[:200]
    + f"\n…[{dropped} chars microcompacted]…\n"
    + content[-200:]
)
```

"Old" means all tool-result messages except the three most recent. The three
most recent are always kept intact because they likely drove the current step.

**Why this matters**: A single `bash` call running a test suite can produce
30k chars. Microcompact silently shrinks it before the next API call, saving
hundreds of tokens per turn over a long session.

---

## Step 2 — Background Task Drain

**Where**: `agent.py:_drain_background_notifications()`
**Implementation**: calls `bash_tool.drain_background_tasks()`

Background tasks started with `bash run_in_background=true` complete
asynchronously. Without draining, their results are lost. The drain step:

1. Locks `_background_tasks`, collects all entries with status
   `completed | timed_out | error`.
2. Formats each into a notification string with command, stdout, stderr, and
   exit code.
3. Deletes the collected entries from state (one-shot delivery).
4. If anything was collected, appends a `role: user` message:

```
[Background tasks completed]

Background task bg_1 completed
Command: pytest tests/ -q
Output:
... (up to 2000 chars of stdout)
```

The model sees this notification on the very next API call — it can then react,
report results to the user, or start new tasks based on the outcome.

---

## Manual Compaction

The `/compact` slash command calls `summarize_conversation()` directly with the
same `cwd` parameter, producing the same identity-re-injected summary. This
lets the user compact proactively when they know the history is stale, rather
than waiting for the 90% threshold.

---

## Token Tracking

Token counts come from the real API response, not estimates:

```python
# after each _stream_response():
self.last_input_tokens = usage.input_tokens   # actual API count
```

`_context_usage_ratio()` divides this by `MAX_CONTEXT_TOKENS = 200_000`. This
is accurate because it reflects exactly what Anthropic counted, including the
system prompt, thinking tokens, and all history.

The rough character-based estimator in `compact.py:estimate_tokens()` (4 chars
≈ 1 token) exists as a fallback only and is not used in the main pipeline.
