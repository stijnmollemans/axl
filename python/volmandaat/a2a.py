"""A2A <-> Volmandaat bridge (A2A protocol v1.0, JSON-RPC binding).

Two directions, the same rules as the MCP bridge (capabilities, pinning, untrusted text, audit):

* A2aGateway: remote A2A agents become Volmandaat tools named <prefix><alias>.<skill>. Volmandaat peers
  (robots, agents, devices) call them over an encrypted, mutually authenticated channel and
  must present a capability token from the owner; argument bounds in the token are enforced
  before the A2A agent sees anything. Skill descriptions are pinned; agent text comes back
  wrapped as untrusted.
* A2aServer: Volmandaat tools (through a DeviceBridge, or anything with list_tools / call_tool)
  become an A2A agent: an Agent Card at /.well-known/agent-card.json and a JSON-RPC endpoint.
  Callers authenticate with a bearer key that maps to an allow-list of skills; the bridge
  holds the Volmandaat capability tokens and the devices enforce them.

Standard library only (urllib, http.server). A2A transport security is HTTPS: put A2aServer
behind a TLS reverse proxy; A2aClient refuses plain http except to localhost.

Volmandaat was conceived by Stijn Mollemans. See NOTICE.
"""
import fnmatch
import hashlib
import hmac
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .bridge import AUDIT_DOWN, Pins, ToolFailure, ToolHost, _AxlValue, _Tool, _audit_write, _mark_text
from .schema import json_to_axl

__all__ = ["A2A_VERSION", "A2aError", "A2aClient", "A2aGateway", "A2aServer", "TERMINAL", "INTERRUPTED"]

A2A_VERSION = "1.0"
CARD_PATH = "/.well-known/agent-card.json"
MAX_BODY = 1 << 20          # 1 MiB per request or response
TERMINAL = {"TASK_STATE_COMPLETED", "TASK_STATE_FAILED", "TASK_STATE_CANCELED", "TASK_STATE_REJECTED"}
INTERRUPTED = {"TASK_STATE_INPUT_REQUIRED", "TASK_STATE_AUTH_REQUIRED"}
STATES = TERMINAL | INTERRUPTED | {"TASK_STATE_SUBMITTED", "TASK_STATE_WORKING"}

# JSON-RPC error codes of A2A v1.0 (spec section 5.4)
TASK_NOT_FOUND, TASK_NOT_CANCELABLE, PUSH_NOT_SUPPORTED, UNSUPPORTED_OPERATION = -32001, -32002, -32003, -32004
CONTENT_TYPE_NOT_SUPPORTED, INVALID_AGENT_RESPONSE, VERSION_NOT_SUPPORTED = -32005, -32006, -32009
_REASON = {TASK_NOT_FOUND: "TASK_NOT_FOUND", TASK_NOT_CANCELABLE: "TASK_NOT_CANCELABLE",
           PUSH_NOT_SUPPORTED: "PUSH_NOTIFICATION_NOT_SUPPORTED", UNSUPPORTED_OPERATION: "UNSUPPORTED_OPERATION",
           CONTENT_TYPE_NOT_SUPPORTED: "CONTENT_TYPE_NOT_SUPPORTED", INVALID_AGENT_RESPONSE: "INVALID_AGENT_RESPONSE",
           VERSION_NOT_SUPPORTED: "VERSION_NOT_SUPPORTED"}


class A2aError(Exception):
    def __init__(self, code, message, data=None):
        super().__init__(f"{code}: {message}")
        self.code, self.message, self.data = code, message, data


def _now():
    t = time.time()
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + ".%03dZ" % int((t % 1) * 1000)


def _local(url):
    host = urllib.parse.urlsplit(url).hostname or ""
    return host in ("localhost", "127.0.0.1", "::1")


def _origin(url):
    u = urllib.parse.urlsplit(url)
    port = u.port or {"https": 443, "http": 80}.get(u.scheme)
    return f"{u.scheme}://{(u.hostname or '').lower()}:{port}"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow redirects: a 30x could move the request (and its bearer key) to another
    host or downgrade https to http after our checks (audit P5)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, f"redirect to {newurl} refused", headers, fp)


_OPENER = urllib.request.build_opener(_NoRedirect)


def text_of(parts):
    return "\n".join(p["text"] for p in parts or [] if isinstance(p, dict) and isinstance(p.get("text"), str))


def data_of(parts):
    return [p["data"] for p in parts or [] if isinstance(p, dict) and "data" in p]


# ---- client --------------------------------------------------------------------------

class A2aClient:
    """Minimal A2A v1.0 client (JSON-RPC binding).

    base: the agent's origin (https://agent.example.com) or the full card URL.
    bearer: optional API key or token sent as "Authorization: Bearer ...".
    """

    def __init__(self, base, bearer=None, timeout=60, allow_http=False, allow_cross_origin=False):
        if not base.startswith("https://") and not (allow_http or _local(base)):
            raise ValueError("A2A agents must be reached over https (plain http only to localhost)")
        self.card_url = base if base.endswith(".json") else base.rstrip("/") + CARD_PATH
        self.bearer, self.timeout, self.allow_http = bearer, timeout, allow_http
        self.allow_cross_origin = allow_cross_origin
        self.card, self.rpc_url = None, None
        self._ids = iter(range(1, 1 << 62))

    def _http(self, url, body=None):
        headers = {"A2A-Version": A2A_VERSION, "Accept": "application/json"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        if self.bearer:
            headers["Authorization"] = "Bearer " + self.bearer
        req = urllib.request.Request(url, data=body, headers=headers, method="POST" if body is not None else "GET")
        try:
            with _OPENER.open(req, timeout=self.timeout) as r:
                raw = r.read(MAX_BODY + 1)
        except urllib.error.HTTPError as e:
            raw = e.read(MAX_BODY + 1)
            if not raw:
                raise A2aError(e.code, f"HTTP {e.code}") from None
        if len(raw) > MAX_BODY:
            raise A2aError(INVALID_AGENT_RESPONSE, "response too large")
        try:
            return json.loads(raw)
        except ValueError:
            raise A2aError(INVALID_AGENT_RESPONSE, "response is not JSON") from None

    def fetch_card(self):
        card = self._http(self.card_url)
        for f in ("name", "description", "version", "supportedInterfaces", "capabilities", "skills"):
            if f not in card:
                raise A2aError(INVALID_AGENT_RESPONSE, f"Agent Card lacks '{f}'")
        for itf in card["supportedInterfaces"]:
            if (isinstance(itf, dict) and itf.get("protocolBinding") == "JSONRPC"
                    and str(itf.get("protocolVersion", "")).split(".")[0] == "1"):
                url = itf.get("url", "")
                if not isinstance(url, str) or (not url.startswith("https://")
                                                and not (self.allow_http or (_local(url) and _local(self.card_url)))):
                    raise A2aError(INVALID_AGENT_RESPONSE, "agent endpoint is not https")
                if not self.allow_cross_origin and _origin(url) != _origin(self.card_url):
                    # the card must not send our bearer key to another host (audit P5)
                    raise A2aError(INVALID_AGENT_RESPONSE, f"agent endpoint {_origin(url)} is not on the card's "
                                                           "origin; pass allow_cross_origin=True to trust it")
                self.card, self.rpc_url = card, url
                return card
        raise A2aError(VERSION_NOT_SUPPORTED, "agent offers no JSON-RPC interface for A2A 1.x")

    def rpc(self, method, params):
        if self.rpc_url is None:
            self.fetch_card()
        rid = next(self._ids)
        reply = self._http(self.rpc_url, json.dumps({"jsonrpc": "2.0", "id": rid, "method": method,
                                                     "params": params}).encode())
        if not isinstance(reply, dict) or reply.get("jsonrpc") != "2.0" or reply.get("id") != rid:
            raise A2aError(INVALID_AGENT_RESPONSE, "malformed JSON-RPC response")
        if "error" in reply:
            e = reply["error"] if isinstance(reply["error"], dict) else {}
            raise A2aError(e.get("code", -32603), str(e.get("message", "error"))[:300], e.get("data"))
        return reply.get("result")

    def send_message(self, parts, context_id=None, task_id=None, metadata=None, return_immediately=False):
        msg = {"messageId": str(uuid.uuid4()), "role": "ROLE_USER", "parts": parts}
        if context_id:
            msg["contextId"] = context_id
        if task_id:
            msg["taskId"] = task_id
        if metadata:
            msg["metadata"] = metadata
        res = self.rpc("SendMessage", {"message": msg, "configuration": {
            "acceptedOutputModes": ["text/plain", "application/json"], "returnImmediately": return_immediately}})
        if not isinstance(res, dict) or (("task" in res) == ("message" in res)):
            raise A2aError(INVALID_AGENT_RESPONSE, "SendMessage must return exactly one of task or message")
        return res

    def get_task(self, task_id, history_length=None):
        p = {"id": task_id}
        if history_length is not None:
            p["historyLength"] = history_length
        return self.rpc("GetTask", p)

    def cancel_task(self, task_id):
        return self.rpc("CancelTask", {"id": task_id})


# ---- direction 1: A2A agents -> Volmandaat tools ---------------------------------------------

_SKILL_SCHEMA = ("{text?: text<..20000>, data?: any, task_id?: text<1..200>, context_id?: text<1..200>}")
_TASK_SCHEMA = "{task_id: text<1..200>, cancel?: bool}"


def _short(state):
    return state[len("TASK_STATE_"):].lower() if isinstance(state, str) and state.startswith("TASK_STATE_") else "unknown"


def _untrusted(s):
    return {"$untrusted": s}


class A2aGateway(ToolHost):
    """Expose the skills of remote A2A agents as Volmandaat tools.

    agents: {alias: A2aClient}. Each skill becomes "<prefix><alias>.<skill id>" with arguments
    {text?, data?, task_id?, context_id?}; "<prefix><alias>.task" reads or cancels a task.
    Strict by default: a skill is blocked until a person approves it (approve(), a pins file
    or `python -m volmandaat.bridge approve`); Pins(tofu=True) trusts skills on first use.
    """

    def __init__(self, agents, signer, root, prefix="a2a.", pins=None, audit=None, state=None):
        super().__init__(signer, root, audit, name="volmandaat-a2a-gateway", state=state)
        self.agents, self.prefix = dict(agents), prefix
        self.pins = pins or Pins()
        self.refresh()

    def refresh(self):
        from .schema import parse
        tools = {}
        for alias, client in self.agents.items():
            try:
                card = client.fetch_card()
            except (A2aError, OSError, ValueError) as e:
                import sys
                print(f"volmandaat-a2a: agent {alias} unavailable: {e}", file=sys.stderr)
                continue
            for sk in card.get("skills", []):
                if not isinstance(sk, dict) or not isinstance(sk.get("id"), str):
                    continue
                name = f"{self.prefix}{alias}.{sk['id']}"
                doc = f"{sk.get('name', sk['id'])}: {sk.get('description', '')}"
                if sk.get("examples"):
                    doc += "\nExamples: " + " | ".join(str(e) for e in sk["examples"][:5])
                t = _Tool(name, doc, parse(_SKILL_SCHEMA), self._send(client, sk["id"]), untrusted_doc=True)
                t.blocked = self.pins.check(name, t.hash)
                tools[name] = t
            tname = f"{self.prefix}{alias}.task"
            tools[tname] = _Tool(tname, f"Read or cancel a task of A2A agent '{alias}'.", parse(_TASK_SCHEMA),
                                 self._task(client), untrusted_doc=False)
        with self._lock:
            self.tools = tools
        return [n for n, t in tools.items() if t.blocked]

    def approve(self, name):
        t = self._tool(name)
        self.pins.approve(name, t.hash)
        t.blocked = None

    def handle(self, conn, msg):
        for t in list(self.tools.values()):
            if t.blocked:  # approvals can arrive while the gateway runs
                t.blocked = self.pins.check(t.name, t.hash)
        return super().handle(conn, msg)

    @staticmethod
    def _convert(res):
        """SendMessageResponse / Task -> Volmandaat value; remote free text is marked untrusted."""
        out = _AxlValue()
        if "message" in res:
            msg = res["message"]
            out["state"] = "message"
            if msg.get("contextId"):
                out["context_id"] = _untrusted(str(msg["contextId"]))  # the agent chose it (R-P13)
            parts = msg.get("parts", [])
        else:
            task = res.get("task", res)
            state = task.get("status", {}).get("state")
            if state not in STATES:
                raise ToolFailure("A2A agent returned an unknown task state")
            if state in ("TASK_STATE_FAILED", "TASK_STATE_REJECTED"):
                raise ToolFailure(f"A2A task {str(task.get('id'))[:80]} ended in state {_short(state)}", untrusted=True)
            out["state"] = _short(state)
            # ids are chosen by the remote agent: marked like its text, so a model never reads
            # them as instructions and a value such as "b64:..." stays plain text (R-P13)
            out["task_id"] = _untrusted(str(task.get("id", "")))
            if task.get("contextId"):
                out["context_id"] = _untrusted(str(task["contextId"]))
            status_text = text_of((task.get("status", {}).get("message") or {}).get("parts"))
            if status_text:
                out["status"] = _untrusted(status_text)  # e.g. the question when input is required
            parts = [p for a in task.get("artifacts", []) or [] for p in a.get("parts", [])]
        txt = text_of(parts)
        if txt:
            out["text"] = _untrusted(txt)
        data = data_of(parts)
        if data:
            out["data"] = _mark_text(json_to_axl(data[0] if len(data) == 1 else data))  # text inside is outside text too
        return out

    def _send(self, client, skill_id):
        def call(args):
            parts = []
            if "text" in args:
                parts.append({"text": args["text"]})
            if "data" in args:
                parts.append({"data": args["data"], "mediaType": "application/json"})
            if not parts:
                raise ToolFailure("give 'text' and/or 'data'")
            try:
                res = client.send_message(parts, context_id=args.get("context_id"), task_id=args.get("task_id"),
                                          metadata={"skill": skill_id})
            except A2aError as e:
                raise ToolFailure(f"A2A error {e.code} ({_REASON.get(e.code, 'see agent')})") from None
            return self._convert(res)
        return call

    def _task(self, client):
        def call(args):
            try:
                t = client.cancel_task(args["task_id"]) if args.get("cancel") else client.get_task(args["task_id"])
            except A2aError as e:
                raise ToolFailure(f"A2A error {e.code} ({_REASON.get(e.code, 'see agent')})") from None
            return self._convert({"task": t})
        return call


# ---- direction 2: Volmandaat tools -> A2A agent ------------------------------------------------

def _err(code, message, **meta):
    e = {"code": code, "message": message}
    if code in _REASON:
        e["data"] = [{"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": _REASON[code],
                      "domain": "a2a-protocol.org", "metadata": {k: str(v) for k, v in meta.items()}}]
    return e


class _RpcError(Exception):
    def __init__(self, code, message, **meta):
        super().__init__(message)
        self.err = _err(code, message, **meta)


class A2aServer:
    """Serve Volmandaat tools as an A2A v1.0 agent.

    backend: an object with list_tools() -> [{name, description, inputSchema}] and
             call_tool(name, args) -> MCP-style result ({content, structuredContent?, isError}),
             for example volmandaat.bridge.DeviceBridge.
    keys:    {bearer key: [glob patterns of allowed skills]}. Requests without a known key are
             refused; each key only sees its own tasks.
    """

    def __init__(self, backend, keys, name="Volmandaat bridge", description=None, url=None,
                 version="1.0.0", audit=None, max_tasks=256, public_skills=False, max_task_bytes=65536):
        self.backend, self.audit = backend, audit
        self._keys = {hashlib.sha256(k.encode()).digest(): list(v) for k, v in keys.items()}
        self.name, self.version, self.url = name, version, url
        self.description = description or ("Volmandaat devices and services (robots, sensors, business systems). "
                                           "Every call is checked against a signed Volmandaat capability and logged.")
        # Tasks are kept per bearer key, max_tasks each (oldest dropped first): one caller
        # cannot push out another caller's tasks (audit round 2, R-P12). A request message
        # larger than max_task_bytes is not kept in the task history.
        self.tasks = {}              # key hash -> OrderedDict(task id -> task)
        self.max_tasks, self.max_task_bytes = max_tasks, max_task_bytes
        self.public_skills = public_skills
        self._lock = threading.Lock()
        self.httpd = None

    # -- Agent Card --
    def card(self, key=None):
        """Agent Card. Skills are listed only to a caller with a valid bearer key, and only the
        ones that key may use (Volmandaat's rule: discover needs a capability; audit P6). An anonymous
        caller sees the card without skills unless public_skills=True."""
        skills = []
        if key is None and not self.public_skills:
            tools = []
        else:
            allowed = self._keys.get(key, ["*"] if self.public_skills else [])
            tools = [t for t in self.backend.list_tools()
                     if any(fnmatch.fnmatchcase(t["name"], p) for p in allowed)]
        for t in tools:
            skills.append({
                "id": t["name"], "name": t["name"], "description": t.get("description", ""),
                "tags": ["axl"], "inputModes": ["application/json"], "outputModes": ["application/json", "text/plain"],
                "examples": [json.dumps({"skill": t["name"], "arguments": {}})]})
        return {
            "name": self.name, "description": self.description, "version": self.version,
            "supportedInterfaces": [{"url": self.url, "protocolBinding": "JSONRPC", "protocolVersion": A2A_VERSION}],
            "capabilities": {"streaming": False, "pushNotifications": False,
                             "extendedAgentCard": not self.public_skills},
            "securitySchemes": {"bearer": {"httpAuthSecurityScheme": {"scheme": "Bearer"}}},
            "securityRequirements": [{"schemes": {"bearer": {"list": []}}}],
            "defaultInputModes": ["application/json"], "defaultOutputModes": ["application/json", "text/plain"],
            "skills": skills}

    # -- JSON-RPC --
    def _key(self, auth):
        if not isinstance(auth, str) or not auth.startswith("Bearer "):
            return None
        h = hashlib.sha256(auth[7:].encode()).digest()
        for k in self._keys:            # constant-time comparison of key hashes
            if hmac.compare_digest(k, h):
                return k
        return None

    def handle_rpc(self, body, headers):
        """Process one JSON-RPC request body; returns the response object (dict)."""
        try:
            req = json.loads(body)
        except (ValueError, RecursionError):  # also deeply nested bodies (audit P7)
            return {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        if not isinstance(req, dict) or req.get("jsonrpc") != "2.0" or not isinstance(req.get("method"), str):
            return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "invalid request"}}
        rid = req.get("id")
        try:
            version = headers.get("A2A-Version") or "0.3"
            if version.split(".")[0] != "1":
                raise _RpcError(VERSION_NOT_SUPPORTED, f"A2A version {version} not supported; use 1.0",
                                supported="1.0")
            key = self._key(headers.get("Authorization"))
            if key is None:
                raise _RpcError(-32000, "authentication required: send Authorization: Bearer <key>")
            params = req.get("params") if isinstance(req.get("params"), dict) else {}
            method = req["method"]
            if method == "SendMessage":
                result = self._send(key, params)
            elif method == "GetTask":
                result = self._view(self._get(key, params.get("id")), params.get("historyLength"))
            elif method == "CancelTask":
                task = self._get(key, params.get("id"))
                raise _RpcError(TASK_NOT_CANCELABLE, "task already finished", taskId=task["id"])
            elif method == "ListTasks":
                result = self._list(key, params)
            elif method == "GetExtendedAgentCard":
                result = self.card(key)
            elif method in ("SendStreamingMessage", "SubscribeToTask"):
                raise _RpcError(UNSUPPORTED_OPERATION, f"{method} is not supported by this agent")
            elif "PushNotificationConfig" in method:
                raise _RpcError(PUSH_NOT_SUPPORTED, "push notifications are not supported")
            else:
                raise _RpcError(-32601, f"method {method!r} not found")
            return {"jsonrpc": "2.0", "id": rid, "result": result}
        except _RpcError as e:
            return {"jsonrpc": "2.0", "id": rid, "error": e.err}

    def _get(self, key, task_id):
        with self._lock:
            task = self.tasks.get(key, {}).get(task_id) if isinstance(task_id, str) else None
        if task is None:   # other callers' tasks are invisible
            raise _RpcError(TASK_NOT_FOUND, "task not found", taskId=task_id)
        return task

    @staticmethod
    def _view(task, history_length=None, artifacts=True):
        t = dict(task)
        if isinstance(history_length, int) and history_length >= 0:
            t["history"] = t["history"][-history_length:] if history_length else []
        if not artifacts:
            t.pop("artifacts", None)
        return t

    def _list(self, key, p):
        size = p.get("pageSize", 50)
        size = max(1, min(100, size if isinstance(size, int) else 50))
        with self._lock:
            items = list(reversed(self.tasks.get(key, {}).values()))
        if p.get("contextId"):
            items = [t for t in items if t["contextId"] == p["contextId"]]
        if p.get("status"):
            items = [t for t in items if t["status"]["state"] == p["status"]]
        tok = p.get("pageToken", "")
        start = int(tok) if isinstance(tok, str) and tok.isdigit() and len(tok) <= 9 else 0
        page = items[start:start + size]
        nxt = str(start + size) if start + size < len(items) else ""
        return {"tasks": [self._view(t, p.get("historyLength"), bool(p.get("includeArtifacts"))) for t in page],
                "nextPageToken": nxt, "pageSize": size, "totalSize": len(items)}

    def _agent_msg(self, text, context_id, task_id=None):
        m = {"messageId": str(uuid.uuid4()), "role": "ROLE_AGENT", "parts": [{"text": text}], "contextId": context_id}
        if task_id:
            m["taskId"] = task_id
        return m

    def _send(self, key, params):
        msg = params.get("message")
        if not (isinstance(msg, dict) and isinstance(msg.get("messageId"), str) and msg.get("role") == "ROLE_USER"
                and isinstance(msg.get("parts"), list) and msg["parts"]):
            raise _RpcError(-32602, "params.message needs messageId, role ROLE_USER and parts")
        if msg.get("taskId"):
            task = self._get(key, msg["taskId"])
            raise _RpcError(UNSUPPORTED_OPERATION, "task is in a terminal state and accepts no messages",
                            taskId=task["id"])
        for p in msg["parts"]:
            if not isinstance(p, dict) or sum(k in p for k in ("text", "data", "raw", "url")) != 1:
                raise _RpcError(-32602, "each part holds exactly one of text, raw, url, data")
            if "raw" in p or "url" in p:
                raise _RpcError(CONTENT_TYPE_NOT_SUPPORTED, "files are not supported; send a data part")
        ctx = msg.get("contextId") or str(uuid.uuid4())
        calls = [d for d in data_of(msg["parts"]) if isinstance(d, dict) and isinstance(d.get("skill"), str)]
        meta = msg.get("metadata") if isinstance(msg.get("metadata"), dict) else {}
        data = data_of(msg["parts"])
        if not calls and data and isinstance(meta.get("skill"), str):   # skill in metadata, arguments as data
            calls = [{"skill": meta["skill"], "arguments": data[0]}]
        allowed = self._keys[key]
        if not calls:   # no structured call: answer with a message that explains how (no task)
            names = [t["name"] for t in self.backend.list_tools()
                     if any(fnmatch.fnmatchcase(t["name"], p) for p in allowed)]
            return {"message": self._agent_msg(
                "Send a data part {\"skill\": <id>, \"arguments\": {...}}. Skills available to you: "
                + ", ".join(names), ctx)}
        call = calls[0]
        skill, args = call["skill"], call.get("arguments", {})
        tid = str(uuid.uuid4())
        user_msg = dict(msg, contextId=ctx, taskId=tid)
        size = len(json.dumps(user_msg, default=str))
        if size > self.max_task_bytes:
            user_msg = dict(user_msg, parts=[{"text": f"[message of {size} bytes not kept]"}])
        task = {"id": tid, "contextId": ctx, "history": [user_msg], "artifacts": []}
        # a plan names other tools: each of them must be on the caller's list too (None: unknown)
        uses = getattr(self.backend, "uses", None)
        used = uses(skill, args) if uses else [skill]
        if not all(isinstance(n, str) and any(fnmatch.fnmatchcase(n, p) for p in allowed) for n in used) \
                or not isinstance(args, dict):
            state, reply = "TASK_STATE_REJECTED", f"skill {skill!r} is not allowed for this key" \
                if isinstance(args, dict) else "arguments must be an object"
        elif self.audit and self.audit.broken:
            state, reply = "TASK_STATE_REJECTED", AUDIT_DOWN
        else:
            try:
                res = self.backend.call_tool(skill, args)
            except Exception as e:   # unknown tool, unreachable device, ...
                res = {"content": [{"type": "text", "text": getattr(e, "message", type(e).__name__)}],
                       "isError": True}
            text = text_of([{"text": c.get("text")} for c in res.get("content", []) if c.get("type") == "text"])
            if res.get("isError"):
                state, reply = "TASK_STATE_FAILED", text or "the tool failed"
            else:
                state, reply = "TASK_STATE_COMPLETED", None
                parts = []
                if "structuredContent" in res:
                    parts.append({"data": res["structuredContent"], "mediaType": "application/json"})
                elif text:
                    parts.append({"text": text, "mediaType": "text/plain"})
                task["artifacts"] = [{"artifactId": str(uuid.uuid4()), "name": "result", "parts": parts}]
        status = {"state": state, "timestamp": _now()}
        if reply:
            status["message"] = self._agent_msg(reply, ctx, tid)
            task["history"].append(status["message"])
        task["status"] = status
        with self._lock:
            mine = self.tasks.setdefault(key, OrderedDict())
            mine[tid] = task
            while len(mine) > self.max_tasks:
                mine.popitem(last=False)
        _audit_write(self.audit, direction="a2a->axl", caller=hashlib.sha256(key).hexdigest()[:16], skill=skill,
                     args=args, outcome=_short(state))
        cfg = params.get("configuration") if isinstance(params.get("configuration"), dict) else {}
        return {"task": self._view(task, cfg.get("historyLength"))}

    # -- HTTP --
    def serve(self, host="127.0.0.1", port=0, path="/a2a"):
        server = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _reply(self, code, obj):
                body = json.dumps(obj, ensure_ascii=False).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path.split("?")[0] == CARD_PATH:
                    return self._reply(200, server.card(server._key(self.headers.get("Authorization"))))
                self._reply(404, {"error": "not found"})

            def do_POST(self):
                if self.path.split("?")[0] != path:
                    return self._reply(404, {"error": "not found"})
                n = int(self.headers.get("Content-Length") or 0)
                if n <= 0 or n > MAX_BODY:
                    return self._reply(413, {"jsonrpc": "2.0", "id": None,
                                             "error": {"code": -32600, "message": "body missing or too large"}})
                if not (self.headers.get("Content-Type") or "").startswith("application/json"):
                    return self._reply(415, {"jsonrpc": "2.0", "id": None,
                                             "error": {"code": -32600, "message": "Content-Type must be application/json"}})
                self._reply(200, server.handle_rpc(self.rfile.read(n), self.headers))

        self.httpd = ThreadingHTTPServer((host, port), Handler)
        h, p = self.httpd.server_address[:2]
        if self.url is None:   # behind a TLS proxy, pass the public https URL instead
            self.url = f"http://{h}:{p}{path}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        return h, p

    def close(self):
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()
