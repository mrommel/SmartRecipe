#!/usr/bin/env python3
"""List all tickets of the active sprint of a project (default: SRC).

Usage:
    python scripts/st_sprint_tickets.py                 # active sprint of SRC
    python scripts/st_sprint_tickets.py --project SRC
    python scripts/st_sprint_tickets.py --state open    # filter by state
    python scripts/st_sprint_tickets.py --json          # raw MCP payload
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from smarttracking_mcp import DEFAULT_PROJECT, McpError, call_tool, dump  # noqa: E402


def _tickets(payload) -> list[dict]:
	if isinstance(payload, list):
		return payload
	if isinstance(payload, dict):
		for key in ("tickets", "results"):
			value = payload.get(key)
			if isinstance(value, list):
				return value
	return []


def _sprint_name(payload) -> str:
	if isinstance(payload, dict):
		sprint = payload.get("sprint")
		if isinstance(sprint, dict):
			return str(sprint.get("name", "active sprint"))
		if isinstance(sprint, str):
			return sprint
	return "active sprint"


def main() -> int:
	parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	parser.add_argument("--project", default=DEFAULT_PROJECT, help=f"project key (default: {DEFAULT_PROJECT})")
	parser.add_argument("--state", help="only show tickets in this state (open/in_progress/resolved/closed)")
	parser.add_argument("--json", action="store_true", help="print the raw JSON payload")
	args = parser.parse_args()

	try:
		payload = call_tool("get_active_sprint_tickets", project_key=args.project.upper())
	except McpError as exc:
		print(str(exc), file=sys.stderr)
		return 1

	if args.json:
		dump(payload)
		return 0

	tickets = _tickets(payload)
	if args.state:
		tickets = [t for t in tickets if str(t.get("state", "")).lower() == args.state.lower()]

	print(f"{args.project.upper()} — {_sprint_name(payload)} ({len(tickets)} ticket(s))")
	if not tickets:
		return 0
	for ticket in tickets:
		key = f"{args.project.upper()}-{ticket.get('id')}"
		state = ticket.get("state", "?")
		kind = ticket.get("type", "?")
		prio = ticket.get("priority", "?")
		estimation = ticket.get("estimation")
		suffix = f" est={estimation}" if estimation is not None else ""
		print(f"  {key:<10} [{state:<12}] {kind:<7} p{prio}{suffix}  {ticket.get('title', '')}")
	return 0


if __name__ == "__main__":
	raise SystemExit(main())

