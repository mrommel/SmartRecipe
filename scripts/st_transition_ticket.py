#!/usr/bin/env python3
"""Transition a ticket to a new state (open / in_progress / resolved / closed).

`update_ticket` rejects a `state` key, so state changes always go through the
`transition_ticket` MCP tool, which enforces the transition graph.

Usage:
    python scripts/st_transition_ticket.py SRC-88 in_progress
    python scripts/st_transition_ticket.py 88 resolved
    python scripts/st_transition_ticket.py 88 --show      # list legal moves only
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from smarttracking_mcp import (  # noqa: E402
	DEFAULT_PROJECT,
	McpClient,
	McpError,
	dump,
	parse_ticket_ref,
)


def _allowed(ticket) -> list[str]:
	if not isinstance(ticket, dict):
		return []
	values = ticket.get("allowed_transitions") or []
	return [v.get("value", str(v)) if isinstance(v, dict) else str(v) for v in values]


def main() -> int:
	parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	parser.add_argument("ticket", help="ticket reference, e.g. SRC-88 or 88")
	parser.add_argument("state", nargs="?", help="target state, e.g. in_progress")
	parser.add_argument("--project", default=DEFAULT_PROJECT, help=f"project key (default: {DEFAULT_PROJECT})")
	parser.add_argument("--show", action="store_true", help="only print current state and allowed transitions")
	parser.add_argument("--json", action="store_true", help="print the raw JSON payload")
	args = parser.parse_args()

	ticket_id = parse_ticket_ref(args.ticket, args.project)
	label = f"{args.project.upper()}-{ticket_id}"

	try:
		with McpClient() as client:
			ticket = client.call("get_ticket", ticket_id=ticket_id)
			current = ticket.get("state") if isinstance(ticket, dict) else None
			allowed = _allowed(ticket)

			if args.show or not args.state:
				print(f"{label}: state={current}  allowed={', '.join(allowed) or '-'}")
				return 0 if args.show else 2

			target = args.state.strip().lower()
			if target == current:
				print(f"{label} is already in state {target!r} — nothing to do.")
				return 0
			if allowed and target not in allowed:
				print(
					f"Illegal transition {current!r} -> {target!r} for {label}. "
					f"Allowed: {', '.join(allowed) or '-'}",
					file=sys.stderr,
				)
				return 1

			result = client.call("transition_ticket", ticket_id=ticket_id, state=target)
	except McpError as exc:
		print(str(exc), file=sys.stderr)
		return 1

	if args.json:
		dump(result)
		return 0

	new_state = result.get("state") if isinstance(result, dict) else target
	print(f"{label}: {current} -> {new_state}")
	return 0


if __name__ == "__main__":
	raise SystemExit(main())

