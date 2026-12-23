"""Minimal Model Context Protocol (MCP) client and server over stdio, standard library only.

Enough of MCP to bridge tools to and from Volmandaat:

* client: start an MCP server as a subprocess, `initialize` (handshake revisions up to
  2025-11-25) or, if the server refuses that, the stateless 2026-07-28 revision
  (`server/discover` + per-request `_meta`); `tools/list` with pagination; `tools/call`.
* server: answers `initialize`, `server/discover`, `ping`, `tools/list` and `tools/call`
  for both eras, over newline-delimited JSON-RPC 2.0 on stdin/stdout.

MCP over stdio: one JSON-RPC message per line, UTF-8, no embedded newlines.
"""
import json
import subprocess
import sys
import threading

from . import __version__

HANDSHAKE_VERSIONS = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")
MODERN_VERSIONS = ("2026-07-28",)
LATEST_HANDSHAKE = HANDSHAKE_VERSIONS[-1]
LATEST_MODERN = MODERN_VERSIONS[-1]
META_VERSION = "io.modelcontextprotocol/protocolVersion"
META_CLIENT_INFO = "io.modelcontextprotocol/clientInfo"
META_CLIENT_CAPS = "io.modelcontextprotocol/clientCapabilities"
META_SERVER_INFO = "io.modelcontextprotocol/serverInfo"

PARSE_ERROR, INVALID_REQUEST, METHOD_NOT_FOUND, INVALID_PARAMS, INTERNAL_ERROR = (
    -32700, -32600, -32601, -32602, -32603)
UNSUPPORTED_VERSION = -32022
MAX_LINE = 16 * 1024 * 1024


def _lines(stream, limit=MAX_LINE):
    """Yield lines of at most `limit` bytes; a longer line is read in chunks, thrown away and
    yielded as None, so one huge line never sits in memory as a whole (audit P8)."""
    while True:
        raw = stream.readline(limit + 1)
        if not raw:
            return
        if len(raw) > limit and not raw.endswith(b"\n"):
            while True:  # discard the rest of the line, chunk by chunk
                more = stream.readline(limit)
                if not more or more.endswith(b"\n"):
                    break
            yield None
            continue
        yield raw


class McpError(Exception):
    def __init__(self, code, message, data=None):
        super().__init__(f"MCP error {code}: {message}")
        self.code, self.message, self.data = code, message, data


class ToolError(Exception):
    """Raise from a tool handler to return a result with isError: true (the model sees it)."""


# ---- client -----------------------------------------------------------------

class McpClient:
    """Talk to one MCP server started as a subprocess (stdio transport)."""

    def __init__(self, command, env=None, cwd=None, timeout=30, name="volmandaat-mcp-bridge"):
        self.timeout = timeout
        self.name = name
        self.proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=None, env=env, cwd=cwd)
        self._lock = threading.Lock()
        self._next = 1
        self._waiting = {}
        self.protocol_version = None
        self.modern = False
        self.server_info = None
        self.instructions = None
        self.tools_changed = threading.Event()
        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()

    # transport
    def _send(self, obj):
        line = json.dumps(obj, separators=(",", ":"), ensure_ascii=False) + "\n"
        with self._lock:
            self.proc.stdin.write(line.encode())
            self.proc.stdin.flush()

    def _read_loop(self):
        for raw in _lines(self.proc.stdout):
            if raw is None:
                continue
            try:
                msg = json.loads(raw)
            except (ValueError, RecursionError):
                continue
            if not isinstance(msg, dict):
                continue
            try:  # a malformed server message must not stop the reader for good (audit P7)
                if "method" in msg:
                    if isinstance(msg["method"], str):
                        self._on_server_message(msg)
                elif isinstance(msg.get("id"), (int, str)) and msg["id"] in self._waiting:
                    slot = self._waiting[msg["id"]]
                    slot["msg"] = msg
                    slot["done"].set()
            except Exception as e:
                print(f"volmandaat-mcp: ignored a bad message from the server: {type(e).__name__}", file=sys.stderr)
        for slot in list(self._waiting.values()):  # server exited
            slot["done"].set()

    def _on_server_message(self, msg):
        method = msg["method"]
        if method == "notifications/tools/list_changed":
            self.tools_changed.set()
        if "id" not in msg:
            return
        if method == "ping":
            self._send({"jsonrpc": "2.0", "id": msg["id"], "result": {}})
        else:  # sampling, roots, elicitation: not offered by the bridge
            self._send({"jsonrpc": "2.0", "id": msg["id"],
                        "error": {"code": METHOD_NOT_FOUND, "message": f"{method} not supported"}})

    def request(self, method, params=None, version=None):
        with self._lock:
            rid, self._next = self._next, self._next + 1
        params = dict(params or {})
        if self.modern or version:
            meta = dict(params.get("_meta", {}))
            meta[META_VERSION] = version or self.protocol_version
            meta[META_CLIENT_INFO] = {"name": self.name, "version": __version__}
            meta[META_CLIENT_CAPS] = {}
            params["_meta"] = meta
        slot = {"done": threading.Event(), "msg": None}
        self._waiting[rid] = slot
        try:
            req = {"jsonrpc": "2.0", "id": rid, "method": method}
            if params:
                req["params"] = params
            self._send(req)
            if not slot["done"].wait(self.timeout):
                self._send({"jsonrpc": "2.0", "method": "notifications/cancelled",
                            "params": {"requestId": rid, "reason": "timeout"}})
                raise McpError(-32001, f"{method} timed out after {self.timeout}s")
        finally:
            self._waiting.pop(rid, None)
        msg = slot["msg"]
        if msg is None:
            raise McpError(INTERNAL_ERROR, "MCP server closed the connection")
        if "error" in msg:
            e = msg["error"] if isinstance(msg["error"], dict) else {}
            raise McpError(e.get("code", INTERNAL_ERROR), e.get("message", "error"), e.get("data"))
        return msg.get("result", {})

    def notify(self, method, params=None):
        msg = {"jsonrpc": "2.0", "method": method}
        if params:
            msg["params"] = params
        self._send(msg)

    # MCP
    def initialize(self, modern=False):
        """Handshake (initialize, up to 2025-11-25); falls back to 2026-07-28 server/discover.
        modern=True goes straight to the stateless 2026-07-28 revision."""
        if modern:
            return self._discover()
        try:
            res = self.request("initialize", {
                "protocolVersion": LATEST_HANDSHAKE, "capabilities": {},
                "clientInfo": {"name": self.name, "version": __version__}})
        except McpError as e:
            if e.code not in (METHOD_NOT_FOUND, INVALID_REQUEST, UNSUPPORTED_VERSION):
                raise
            return self._discover()
        v = res.get("protocolVersion")
        if v not in HANDSHAKE_VERSIONS:
            raise McpError(UNSUPPORTED_VERSION, f"server answered unsupported protocol version {v!r}")
        self.protocol_version = v
        self.server_info = res.get("serverInfo")
        self.instructions = res.get("instructions")
        self.notify("notifications/initialized")
        return res

    def _discover(self):
        res = self.request("server/discover", {}, version=LATEST_MODERN)
        if LATEST_MODERN not in res.get("supportedVersions", []):
            raise McpError(UNSUPPORTED_VERSION, "no protocol version in common with the server")
        self.modern, self.protocol_version = True, LATEST_MODERN
        self.server_info = (res.get("_meta") or {}).get(META_SERVER_INFO)
        self.instructions = res.get("instructions")
        return res

    def list_tools(self):
        self.tools_changed.clear()  # first: a change that is announced while we read must stay set
        tools, cursor = [], None
        try:
            for _ in range(1000):
                res = self.request("tools/list", {"cursor": cursor} if cursor else {})
                tools += res.get("tools", [])
                cursor = res.get("nextCursor")
                if not cursor:
                    break
        except BaseException:
            self.tools_changed.set()    # the change is still not known
            raise
        return tools

    def call_tool(self, name, arguments=None):
        return self.request("tools/call", {"name": name, "arguments": arguments or {}})

    def close(self):
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.wait(5)
        except subprocess.TimeoutExpired:
            self.proc.kill()

    def __enter__(self):
        self.initialize()
        return self

    def __exit__(self, *exc):
        self.close()


# ---- server -----------------------------------------------------------------

class McpServer:
    """A small MCP server. Register tools with tool(), or set list_tools/call_tool for
    dynamic tool sets (the Volmandaat bridge does that), then call serve_stdio()."""

    def __init__(self, name, version="0.1", instructions=None):
        self.info = {"name": name, "version": version}
        self.instructions = instructions
        self._tools = {}
        self.list_tools = self._list_static
        self.call_tool = self._call_static

    def tool(self, name, description, input_schema, handler, output_schema=None, annotations=None):
        if isinstance(input_schema, str):
            from .schema import parse
            input_schema = parse(input_schema)
        t = {"name": name, "description": description, "inputSchema": input_schema}
        if output_schema:
            t["outputSchema"] = output_schema
        if annotations:
            t["annotations"] = annotations
        self._tools[name] = (t, handler)

    def _list_static(self):
        return [t for t, _ in self._tools.values()]

    def _call_static(self, name, args):
        if name not in self._tools:
            raise McpError(INVALID_PARAMS, f"unknown tool {name!r}")
        t, handler = self._tools[name]
        from .schema import SchemaError, validate
        try:
            validate(args, t["inputSchema"])
        except SchemaError as e:
            return error_result(f"invalid arguments: {e}")
        try:
            out = handler(**args)
        except ToolError as e:
            return error_result(str(e))
        return tool_result(out)

    # JSON-RPC dispatch (pure: one message in, one reply or None out)
    def handle(self, msg):
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
            rid = msg.get("id") if isinstance(msg, dict) else None
            return _err(rid, INVALID_REQUEST, "not a JSON-RPC 2.0 request")
        if "id" not in msg:
            return None  # notification: initialized, cancelled, ...
        rid, method = msg["id"], msg["method"]
        params = msg.get("params") or {}
        if not isinstance(params, dict):
            return _err(rid, INVALID_PARAMS, "params must be an object")
        meta = params.get("_meta") if isinstance(params.get("_meta"), dict) else {}
        version = meta.get(META_VERSION)
        modern = version is not None or method == "server/discover"
        if modern and version not in MODERN_VERSIONS:
            return _err(rid, UNSUPPORTED_VERSION, f"unsupported protocol version {version!r}",
                        {"supported": list(MODERN_VERSIONS), "requested": version})
        try:
            if method == "initialize":
                req = params.get("protocolVersion")
                v = req if req in HANDSHAKE_VERSIONS else LATEST_HANDSHAKE
                res = {"protocolVersion": v, "capabilities": {"tools": {"listChanged": False}},
                       "serverInfo": self.info}
                if self.instructions:
                    res["instructions"] = self.instructions
            elif method == "server/discover":
                res = {"supportedVersions": list(MODERN_VERSIONS),
                       "capabilities": {"tools": {"listChanged": False}}, "ttlMs": 0, "cacheScope": "private"}
                if self.instructions:
                    res["instructions"] = self.instructions
            elif method == "ping":
                res = {}
            elif method == "tools/list":
                res = {"tools": self.list_tools()}
                if modern:
                    res.update(ttlMs=0, cacheScope="private")
            elif method == "tools/call":
                name, args = params.get("name"), params.get("arguments") or {}
                if not isinstance(name, str) or not isinstance(args, dict):
                    return _err(rid, INVALID_PARAMS, "tools/call needs name (text) and arguments (object)")
                res = self.call_tool(name, args)
                if not modern and "structuredContent" in res and not isinstance(res["structuredContent"], dict):
                    res = {k: v for k, v in res.items() if k != "structuredContent"}  # object only before 2026
            else:
                return _err(rid, METHOD_NOT_FOUND, f"method {method!r} not found")
        except McpError as e:
            return _err(rid, e.code, e.message, e.data)
        except Exception as e:  # never crash the server on one request
            return _err(rid, INTERNAL_ERROR, f"internal error: {type(e).__name__}")
        if modern:
            res["resultType"] = "complete"
            res["_meta"] = dict(res.get("_meta") or {}, **{META_SERVER_INFO: self.info})
        return {"jsonrpc": "2.0", "id": rid, "result": res}

    def serve_stdio(self, stdin=None, stdout=None):
        stdin = stdin or sys.stdin.buffer
        stdout = stdout or sys.stdout.buffer
        for raw in _lines(stdin):
            if raw is None:
                reply = _err(None, INVALID_REQUEST, "message too large")
            elif not raw.strip():
                continue
            else:
                try:
                    reply = self.handle(json.loads(raw))
                except (ValueError, RecursionError):
                    reply = _err(None, PARSE_ERROR, "invalid JSON")
            if reply is not None:
                stdout.write((json.dumps(reply, separators=(",", ":"), ensure_ascii=False) + "\n").encode())
                stdout.flush()


def _err(rid, code, message, data=None):
    e = {"code": code, "message": message}
    if data is not None:
        e["data"] = data
    return {"jsonrpc": "2.0", "id": rid, "error": e}


def tool_result(value):
    """Wrap a handler's return value as an MCP CallToolResult."""
    if isinstance(value, dict) and "content" in value and isinstance(value["content"], list):
        return value
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    res = {"content": [{"type": "text", "text": text}], "isError": False}
    if not isinstance(value, str):
        res["structuredContent"] = value
    return res


def error_result(message):
    return {"content": [{"type": "text", "text": message}], "isError": True}
