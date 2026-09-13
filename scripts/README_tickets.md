# Ticket CLI — SmartTracking MCP from the shell

Three thin wrappers around the **smarttracking MCP server** for the times the
editor-side MCP connection is unavailable, flaky, or simply not wired into the
current agent. They talk to the *same* server over the *same* stdio transport
that `opencode.json` configures — no second code path, no direct REST hacks, so
all domain rules (state graph, auth, validation) stay enforced.

**Use these whenever opencode cannot reach the ticket system.** They are the
supported fallback; do not invent REST calls or edit ticket md files.

## Prerequisites

- SmartTracking Django API running on `http://127.0.0.1:8092` (`make run` in the
  SmartTracking repo). Verify with `make check-tracker`.
- `TRACKING_API_TOKEN` exported, or present in `SmartTracking/.env` (the client
  falls back to it automatically). Never hardcode it.
- Plain `python3` is enough — the client is stdlib-only.

## The three commands

| Task                               | Script                                             | Makefile                                        |
|------------------------------------| -------------------------------------------------- | ----------------------------------------------- |
| Tickets of the active sprint (SRC) | `python3 scripts/st_sprint_tickets.py`             | `make sprint-tickets`                           |
| Read one ticket (`SRC-88` or `88`) | `python3 scripts/st_ticket.py SRC-88`              | `make ticket TICKET=SRC-88`                     |
| Change a ticket's state            | `python3 scripts/st_transition_ticket.py 88 resolved` | `make ticket-state TICKET=88 STATE=resolved` |

```bash
# 1) active sprint of SRC (add --state open / --project XYZ / --json)
python3 scripts/st_sprint_tickets.py
python3 scripts/st_sprint_tickets.py --state open

# 2) read a ticket — accepts SRC-88, 88, #88
python3 scripts/st_ticket.py SRC-88
python3 scripts/st_ticket.py 88 --json

# 3) transition a ticket (open / in_progress / resolved / closed)
python3 scripts/st_transition_ticket.py 88 --show      # current state + legal moves
python3 scripts/st_transition_ticket.py SRC-88 in_progress
```

`st_transition_ticket.py` always goes through the `transition_ticket` tool —
`update_ticket` rejects a `state` key — and pre-checks `allowed_transitions`
locally, so an illegal move fails fast with the legal set instead of a 409.

## Anything else: the generic client

`scripts/smarttracking_mcp.py` is a minimal JSON-RPC stdio MCP client. It can
call **any** tool the server exposes:

```bash
python3 scripts/smarttracking_mcp.py --tools                       # discover tools
python3 scripts/smarttracking_mcp.py get_meta                      # enums + state graph
python3 scripts/smarttracking_mcp.py list_tickets project=SRC page_size=10
python3 scripts/smarttracking_mcp.py update_ticket ticket_id=88 estimation=5
python3 scripts/smarttracking_mcp.py add_relation ticket_id=88 target_id=77 relation_type=related_to
```

Arguments are `key=value`; values are parsed as JSON when possible
(`page_size=10` → int, `labels=["duel-run"]` → list), otherwise as strings.

As a library:

```python
from smarttracking_mcp import McpClient, parse_ticket_ref

with McpClient() as client:
    ticket = client.call("get_ticket", ticket_id=parse_ticket_ref("SRC-88"))
```

## Configuration & troubleshooting

The client reads `mcp.smarttracking` from `opencode.json` (command +
environment, resolving `{env:VAR}` placeholders). Overrides:

| Variable                     | Effect                                              |
| ---------------------------- | --------------------------------------------------- |
| `SMARTTRACKING_MCP_COMMAND`  | spawn a different server command                    |
| `SMARTTRACKING_URL`          | base URL of the SmartTracking Django app            |
| `TRACKING_API_TOKEN`         | bearer token (else read from `SmartTracking/.env`)  |
| `SMARTTRACKING_MCP_DEBUG=1`  | forward the server's stderr for diagnosis           |

- `401 Authentication required` → token missing/expired.
- `503 … unreachable` → Django app not running; `make check-tracker`.
- `MCP server closed the connection unexpectedly` → re-run with
  `SMARTTRACKING_MCP_DEBUG=1` to see why the subprocess died.

