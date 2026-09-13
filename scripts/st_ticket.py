#!/usr/bin/env python3
"""Read a single ticket by key or number.

Usage:
    python scripts/st_ticket.py SRC-88
    python scripts/st_ticket.py 88
    python scripts/st_ticket.py 88 --json
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from smarttracking_mcp import DEFAULT_PROJECT, McpError, call_tool, dump, parse_ticket_ref  # noqa: E402


def _names(values) -> str:
	if not values:
		return "-"
	if isinstance(values, list):
		parts = [v.get("name", str(v)) if isinstance(v, dict) else str(v) for v in values]
		return ", ".join(parts) or "-"
	if isinstance(values, dict):
		return str(values.get("name", values))
	return str(values)


def main() -> int:
	parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	parser.add_argument("ticket", help="ticket reference, e.g. SRC-88 or 88")
	parser.add_argument("--project", default=DEFAULT_PROJECT, help=f"project key (default: {DEFAULT_PROJECT})")
	parser.add_argument("--json", action="store_true", help="print the raw JSON payload")
	args = parser.parse_args()

	ticket_id = parse_ticket_ref(args.ticket, args.project)
	try:
		ticket = call_tool("get_ticket", ticket_id=ticket_id)
	except McpError as exc:
		print(str(exc), file=sys.stderr)
		return 1

	if args.json or not isinstance(ticket, dict):
		dump(ticket)
		return 0

	project = str(ticket.get("project", args.project)).upper()
	print(f"{project}-{ticket.get('id')}  {ticket.get('title', '')}")
	print(f"  state       : {ticket.get('state')}")
	print(f"  type        : {ticket.get('type')}   priority: {ticket.get('priority')}   estimation: {ticket.get('estimation')}")
	print(f"  sprint      : {_names(ticket.get('sprint_display') or ticket.get('sprint'))}")
	print(f"  labels      : {_names(ticket.get('labels'))}")
	print(f"  components  : {_names(ticket.get('components'))}")
	print(f"  transitions : {_names(ticket.get('allowed_transitions'))}")
	description = (ticket.get("description") or "").strip()
	if description:
		print("  description :")
		for line in description.splitlines():
			print(f"    {line}")
	return 0


if __name__ == "__main__":
	raise SystemExit(main())

