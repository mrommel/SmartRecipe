"""Minimal stdio client for the SmartTracking MCP server.

The server is spawned exactly the way opencode spawns it (see ``opencode.json``
-> ``mcp.smarttracking``): as a subprocess speaking newline-delimited JSON-RPC
2.0 on stdin/stdout.  No third-party dependency is required — everything used
here is stdlib, so the scripts run with the plain ``.venv`` of this repo (or
even the system Python).

Usage as a library::

    from smarttracking_mcp import McpClient

    with McpClient() as client:
        data = client.call("get_active_sprint_tickets", project_key="SRC")

Usage as a CLI (generic escape hatch for any tool)::

    python scripts/smarttracking_mcp.py get_meta
    python scripts/smarttracking_mcp.py list_tickets project=SRC page_size=10

Configuration is read from ``opencode.json`` at the repository root; the
``{env:VAR}`` placeholders in its ``environment`` block are resolved against the
current environment (so ``TRACKING_API_TOKEN`` must be exported).  Overrides:

    SMARTTRACKING_MCP_COMMAND   whitespace-separated command to spawn instead
    SMARTTRACKING_URL           base URL of the SmartTracking Django app
    TRACKING_API_TOKEN          bearer token for the REST API
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
OPENCODE_JSON = REPO_ROOT / "opencode.json"

DEFAULT_PROJECT = "SRC"
SERVER_NAME = "smarttracking"

_ENV_PLACEHOLDER = re.compile(r"\{env:([A-Za-z_][A-Za-z0-9_]*)}")


class McpError(RuntimeError):
	"""Raised when the MCP server (or the REST API behind it) reports an error."""


def _resolve_placeholders(value: str) -> str:
	return _ENV_PLACEHOLDER.sub(lambda m: os.environ.get(m.group(1), ""), value)


def _read_env_file(path: Path) -> dict[str, str]:
	"""Parse a minimal ``KEY=value`` .env file (comments and blanks ignored)."""
	values: dict[str, str] = {}
	try:
		lines = path.read_text(encoding="utf-8").splitlines()
	except OSError:
		return values
	for line in lines:
		line = line.strip()
		if not line or line.startswith("#") or "=" not in line:
			continue
		key, value = line.split("=", 1)
		values[key.strip()] = value.strip().strip("'\"")
	return values


def _token_fallback(command: list[str]) -> dict[str, str]:
	"""Look for TRACKING_API_TOKEN in the .env files of this repo / the MCP server."""
	if os.environ.get("TRACKING_API_TOKEN"):
		return {}
	candidates = [REPO_ROOT / ".env"]
	for part in command[1:]:
		candidate = Path(part)
		if candidate.suffix == ".py" and candidate.parent.is_dir():
			candidates.append(candidate.parent / ".env")
	for env_file in candidates:
		token = _read_env_file(env_file).get("TRACKING_API_TOKEN")
		if token:
			return {"TRACKING_API_TOKEN": token}
	return {}


def _server_config() -> tuple[list[str], dict[str, str]]:
	"""Return ``(command, extra_env)`` for the smarttracking MCP server."""
	command: list[str] = []
	extra_env: dict[str, str] = {}

	override = os.environ.get("SMARTTRACKING_MCP_COMMAND")
	if override:
		command = shlex.split(override)

	if OPENCODE_JSON.is_file():
		try:
			config = json.loads(OPENCODE_JSON.read_text(encoding="utf-8"))
		except json.JSONDecodeError as exc:  # pragma: no cover - config typo
			raise McpError(f"{OPENCODE_JSON} is not valid JSON: {exc}") from exc
		server = config.get("mcp", {}).get(SERVER_NAME, {})
		if not command:
			command = [str(part) for part in server.get("command", [])]
		for key, raw in (server.get("environment") or {}).items():
			resolved = _resolve_placeholders(str(raw))
			if resolved:
				extra_env[key] = resolved

	if not command:
		raise McpError(
			"No MCP server command found. Add mcp.smarttracking.command to "
			f"{OPENCODE_JSON} or set SMARTTRACKING_MCP_COMMAND."
		)

	# The real environment always wins over the config file, so an exported
	# token/URL can be used without editing opencode.json.
	for key in ("SMARTTRACKING_URL", "TRACKING_API_TOKEN", "TRACKING_HTTP_TIMEOUT"):
		if os.environ.get(key):
			extra_env[key] = os.environ[key]

	if not extra_env.get("TRACKING_API_TOKEN"):
		extra_env.update(_token_fallback(command))

	return command, extra_env


class McpClient:
	"""Spawn the MCP server over stdio and call its tools."""

	def __init__(self, command: Optional[list[str]] = None, env: Optional[dict[str, str]] = None,
	             timeout: float = 60.0, debug: bool = False) -> None:
		cfg_command, cfg_env = _server_config()
		self._command = command or cfg_command
		self._env = {**os.environ, **cfg_env, **(env or {})}
		self._timeout = timeout
		self._debug = debug or bool(os.environ.get("SMARTTRACKING_MCP_DEBUG"))
		self._proc: Optional[subprocess.Popen] = None
		self._next_id = 0

	# ── lifecycle ──────────────────────────────────────────────────────
	def __enter__(self) -> "McpClient":
		self.start()
		return self

	def __exit__(self, *_exc: Any) -> None:
		self.close()

	def start(self) -> None:
		if self._proc is not None:
			return
		self._proc = subprocess.Popen(
			self._command,
			stdin=subprocess.PIPE,
			stdout=subprocess.PIPE,
			stderr=None if self._debug else subprocess.DEVNULL,
			env=self._env,
			text=True,
			bufsize=1,
		)
		self._request("initialize", {
			"protocolVersion": "2024-11-05",
			"capabilities": {},
			"clientInfo": {"name": "smartrecipe-scripts", "version": "1.0.0"},
		})
		self._notify("notifications/initialized", {})

	def close(self) -> None:
		proc, self._proc = self._proc, None
		if proc is None:
			return
		try:
			if proc.stdin:
				proc.stdin.close()
			proc.wait(timeout=5)
		except Exception:  # pragma: no cover - best effort shutdown
			proc.kill()

	# ── JSON-RPC plumbing ──────────────────────────────────────────────
	def _send(self, message: dict) -> None:
		assert self._proc is not None and self._proc.stdin is not None
		self._proc.stdin.write(json.dumps(message) + "\n")
		self._proc.stdin.flush()

	def _notify(self, method: str, params: dict) -> None:
		self._send({"jsonrpc": "2.0", "method": method, "params": params})

	def _request(self, method: str, params: dict) -> dict:
		self._next_id += 1
		request_id = self._next_id
		self._send({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params})
		return self._read_response(request_id)

	def _read_response(self, request_id: int) -> dict:
		assert self._proc is not None and self._proc.stdout is not None
		while True:
			line = self._proc.stdout.readline()
			if not line:
				raise McpError(
					"MCP server closed the connection unexpectedly. Is the SmartTracking "
					"Django API running (make check-tracker)? Re-run with "
					"SMARTTRACKING_MCP_DEBUG=1 to see its stderr."
				)
			line = line.strip()
			if not line:
				continue
			try:
				message = json.loads(line)
			except json.JSONDecodeError:
				continue  # stray log output on stdout — ignore
			if message.get("id") != request_id:
				continue  # notification or unrelated response
			if "error" in message:
				raise McpError(json.dumps(message["error"]))
			result = message.get("result")
			return result if isinstance(result, dict) else {}

	# ── tool API ───────────────────────────────────────────────────────
	def call(self, tool: str, **arguments: Any) -> Any:
		"""Call an MCP tool and return its parsed JSON payload."""
		self.start()
		args = {k: v for k, v in arguments.items() if v is not None}
		result = self._request("tools/call", {"name": tool, "arguments": args})
		payload = self._payload(result)
		if result.get("isError") or (isinstance(payload, dict) and payload.get("error")):
			raise McpError(json.dumps(payload, indent=2, ensure_ascii=False))
		return payload

	@staticmethod
	def _payload(result: dict) -> Any:
		for item in result.get("content", []):
			if item.get("type") == "text":
				text = item.get("text", "")
				try:
					return json.loads(text)
				except json.JSONDecodeError:
					return text
		return result.get("structuredContent", result)

	def list_tools(self) -> list[dict]:
		self.start()
		return self._request("tools/list", {}).get("tools", [])


# ── shared helpers for the thin CLI wrappers ───────────────────────────────
def call_tool(tool: str, **arguments: Any) -> Any:
	"""One-shot convenience wrapper: spawn, call, shut down."""
	with McpClient() as client:
		return client.call(tool, **arguments)


def parse_ticket_ref(ref: str, project: str = DEFAULT_PROJECT) -> int:
	"""Accept ``88``, ``SRC-88``, ``SRC 88`` or ``#88`` and return the numeric id."""
	text = str(ref).strip().lstrip("#")
	match = re.fullmatch(r"(?:([A-Za-z]+)[-_ ]?)?(\d+)", text)
	if not match:
		raise SystemExit(f"Cannot parse ticket reference {ref!r}; expected e.g. '{project}-88' or '88'.")
	prefix, number = match.groups()
	if prefix and prefix.upper() != project.upper():
		print(f"note: ticket prefix {prefix.upper()} differs from project {project.upper()}", file=sys.stderr)
	return int(number)


def dump(data: Any) -> None:
	print(json.dumps(data, indent=2, ensure_ascii=False))


def _coerce(value: str) -> Any:
	try:
		return json.loads(value)
	except json.JSONDecodeError:
		return value


def main(argv: list[str]) -> int:
	if not argv or argv[0] in {"-h", "--help"}:
		print(__doc__)
		print("Available tools: python scripts/smarttracking_mcp.py --tools")
		return 0
	if argv[0] == "--tools":
		with McpClient() as client:
			for tool in client.list_tools():
				print(f"{tool['name']}: {tool.get('description', '')}")
		return 0

	tool, *rest = argv
	arguments: dict[str, Any] = {}
	for item in rest:
		if "=" not in item:
			raise SystemExit(f"Arguments must be key=value pairs, got {item!r}")
		key, value = item.split("=", 1)
		arguments[key] = _coerce(value)
	try:
		dump(call_tool(tool, **arguments))
	except McpError as exc:
		print(str(exc), file=sys.stderr)
		return 1
	return 0


if __name__ == "__main__":
	raise SystemExit(main(sys.argv[1:]))

