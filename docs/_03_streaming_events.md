# 03 — Generator-Based Streaming & Event Architecture

The agent loop and the UI are completely decoupled. `agent.py` never touches
the terminal; `cli.py` never knows whether a tool succeeded. They communicate
through a stream of typed `AgentEvent` objects.

---

## AgentEvent

```python
@dataclass
class AgentEvent:
    type: str   # see catalogue below
    data: Any = None
```

`run_turn()` is a **generator** — it `yield`s events as they occur and the
caller renders them in real time.

### Event Type Catalogue

| type | data | when |
|---|---|---|
| `thinking_start` | — | model begins extended thinking |
| `thinking_delta` | `str` | chunk of thinking text |
| `thinking_stop` | — | thinking block complete |
| `text_start` | — | model begins a text response |
| `text_delta` | `str` | chunk of text |
| `text_stop` | — | text block complete |
| `tool_call` | `{name, input}` | agent is about to call a tool |
| `tool_result` | `{name, output, is_error}` | tool finished |
| `tool_denied` | `{name, message}` | user denied the permission prompt |
| `warning` | `str` | non-fatal info (context %, compaction) |
| `error` | `str` | API or connection error |
| `interrupted` | `str` | Ctrl+C was pressed |
| `usage` | `{input_tokens, output_tokens, ...}` | API reported usage |
| `done` | — | turn complete |

---

## Streaming Flow Inside `_stream_response()`

```
client.messages.stream(...)
  │
  ├─ content_block_start  →  detect block type (thinking / text / tool_use)
  ├─ content_block_delta  →  yield thinking_delta or text_delta
  └─ content_block_stop   →  yield thinking_stop or text_stop
                              append finalized block to assistant_content
  │
  └─ message_stop
       │
       └─ stream.get_final_message()
             ├─ rebuild assistant_content from final (captures .signature on thinking)
             ├─ update cost_tracker
             └─ yield usage event
```

Ctrl+C during streaming sets `_interrupted = True` (via `agent.interrupt()`),
which the stream loop checks every event. The partial response is saved with
an `[interrupted]` suffix so the conversation history stays coherent.

---

## The Outer Tool Loop

`run_turn()` keeps streaming until the model produces no `tool_use` blocks:

```
while not interrupted:
    _preflight()
    yield from _stream_response()          # may yield tool_call events
    tool_use_blocks = [... from last msg ...]
    if not tool_use_blocks:
        break
    execute each tool → append tool_results message
    # loop: model sees results, decides whether to call more tools
```

This means a single user turn may involve many API round-trips and many batches
of tool calls — all surfaced to the CLI as a continuous event stream.

---

## CLI Rendering (`cli.py` + `ui/render.py`)

`StreamRenderer` maintains three mutually exclusive states: **spinner**,
**thinking**, and **text**. Transitions are event-driven:

```python
for event in agent.run_turn(user_input):
    match event.type:
        case "text_start":
            renderer.stop_spinner()
            renderer.start_text()
        case "text_delta":
            renderer.add_text_delta(event.data)
        case "tool_call":
            renderer.show_tool_call(event.data["name"], event.data["input"])
            renderer.start_spinner()   # spinner while tool runs
        case "tool_result":
            renderer.stop_spinner()
            renderer.show_tool_result(...)
        case "done":
            renderer.show_cost(...)
```

The spinner stops the moment real content arrives, so the user sees output as
early as possible.

---

## Graceful Ctrl+C

Ctrl+C is intercepted in `cli.py` with a custom `SIGINT` handler that calls
`agent.interrupt()`. The stream loop in `agent.py` catches the flag on the
next event iteration, closes the stream cleanly, saves the partial response,
and yields an `interrupted` event. The original `SIGINT` handler is restored
in the `finally` block so subsequent Ctrl+C works normally.
