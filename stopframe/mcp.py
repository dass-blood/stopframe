"""MCP server over stdio: one JSON-RPC message per line."""

import json
import os
import subprocess
import sys
import threading
import traceback

from . import __version__, cli

PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")
DEFAULT_TIMEOUT = 30
OUTPUT_TAIL = 4096
MAX_LINE = 1 << 20  # bytes in one message or batch
MAX_BATCH = 50

_COMMON = {
    "binary": {"type": "string", "description": "Path to a program built with blood build --dev --symbols"},
    "args": {"type": "array", "items": {"type": "string"}, "description": "Program arguments"},
    "timeout": {"type": "number", "exclusiveMinimum": 0,
                "description": "Seconds before the program is interrupted (default %d)" % DEFAULT_TIMEOUT},
}

TOOLS = [
    {
        "name": "inspect_trap",
        "description": "Run a Blood program until it traps. Returns the trap kind, source "
                       "location, backtrace and decoded locals of each frame.",
        "inputSchema": {"type": "object", "properties": _COMMON, "required": ["binary"]},
    },
    {
        "name": "inspect_breakpoint",
        "description": "Run a Blood program until it reaches file:line (or traps first). Returns "
                       "the backtrace and decoded locals of each frame.",
        "inputSchema": {
            "type": "object",
            "properties": dict(_COMMON, location={"type": "string", "description": "file:line"}),
            "required": ["binary", "location"],
        },
    },
]


class RpcError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class Tail:
    """A pipe to give a program as its output. Keeps only the last bytes."""

    def __init__(self, limit):
        self.limit = limit
        self.kept = b""
        # Written after the program has ended. A process it left behind can
        # hold the pipe open, so waiting for the end of the pipe could hang.
        self.mark = os.urandom(16)
        self.read_end, self.write_end = os.pipe()
        self.thread = threading.Thread(target=self._drain, daemon=True)
        self.thread.start()

    def fileno(self):
        return self.write_end

    def _drain(self):
        while chunk := os.read(self.read_end, 1 << 16):
            data = self.kept + chunk
            end = data.find(self.mark)
            if end >= 0:
                self.kept = data[:end][-self.limit:]
                return
            self.kept = data[-self.limit - len(self.mark):]

    def __enter__(self):
        return self

    def __exit__(self, *_):
        os.write(self.write_end, self.mark)
        self.thread.join()
        os.close(self.write_end)
        os.close(self.read_end)


def check_arguments(tool, arguments):
    schema = tool["inputSchema"]
    if not isinstance(arguments, dict):
        raise RpcError(-32602, "arguments must be an object")
    for name in schema["required"]:
        if name not in arguments:
            raise RpcError(-32602, "missing argument: %s" % name)
    for name, value in arguments.items():
        if name not in schema["properties"]:
            raise RpcError(-32602, "unknown argument: %s" % name)
        if name == "args":
            good = isinstance(value, list) and all(isinstance(a, str) for a in value)
        elif name == "timeout":
            good = (isinstance(value, (int, float)) and not isinstance(value, bool)
                    and 0 < value <= cli.MAX_TIMEOUT)
        else:
            good = isinstance(value, str)
        if not good:
            raise RpcError(-32602, "bad value for %s" % name)


def call_tool(params):
    tool = next((t for t in TOOLS if t["name"] == params.get("name")), None)
    if tool is None:
        raise RpcError(-32602, "unknown tool: %s" % params.get("name"))
    arguments = params.get("arguments", {})
    check_arguments(tool, arguments)
    breaks = [arguments["location"]] if "location" in arguments else []
    # The program must not write into the protocol stream or read from it.
    try:
        with Tail(OUTPUT_TAIL) as output:
            report = cli.inspect(arguments["binary"], arguments.get("args", ()), breaks,
                                 timeout=arguments.get("timeout", DEFAULT_TIMEOUT),
                                 stdin=subprocess.DEVNULL, output=output)
    except cli.Error as e:
        return {"content": [{"type": "text", "text": str(e)}], "isError": True}
    report["output"] = output.kept.decode("utf-8", "replace")
    text = json.dumps(report)
    return {"content": [{"type": "text", "text": text}], "isError": False}


def dispatch(method, params):
    if method == "initialize":
        asked = params.get("protocolVersion")
        return {
            "protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0],
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "stopframe", "version": __version__},
        }
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": TOOLS}
    if method == "tools/call":
        return call_tool(params)
    raise RpcError(-32601, "unknown method: %s" % method)


def handle(line):
    """Answer one line, or return None when there is nothing to answer."""
    try:
        message = json.loads(line)
    except (ValueError, RecursionError):
        return failure(None, -32700, "not JSON")
    if isinstance(message, list) and message:  # a batch, part of 2025-03-26
        if len(message) > MAX_BATCH:
            return failure(None, -32600, "more than %d requests in a batch" % MAX_BATCH)
        return [reply for reply in map(answer, message) if reply is not None] or None
    return answer(message)


def answer(message):
    if not isinstance(message, dict) or not isinstance(message.get("method"), str):
        return failure(None, -32600, "not a request")
    if "id" not in message:
        return None
    params = message.get("params")
    if params is None:
        params = {}
    if not isinstance(params, dict):
        return failure(message["id"], -32602, "params must be an object")
    try:
        result = dispatch(message["method"], params)
    except RpcError as e:
        return failure(message["id"], e.code, str(e))
    except Exception as e:
        # One bad request must not take the server down.
        traceback.print_exc(file=sys.stderr)
        return failure(message["id"], -32603, "internal error: %s" % type(e).__name__)
    return {"jsonrpc": "2.0", "id": message["id"], "result": result}


def failure(request_id, code, message):
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def messages(reader):
    """The lines of a binary stream, with None for each one that is too long."""
    while line := reader.readline(MAX_LINE + 1):
        if len(line) <= MAX_LINE:
            yield line
            continue
        while line and not line.endswith(b"\n"):
            line = reader.readline(MAX_LINE)
        yield None


def serve(reader, writer):
    """Answer requests from one binary stream on another until either one closes."""
    for line in messages(reader):
        if line is None:
            reply = failure(None, -32600, "message longer than %d bytes" % MAX_LINE)
        elif line.strip():
            reply = handle(line)
        else:
            continue
        if reply is None:
            continue
        try:
            writer.write(json.dumps(reply).encode() + b"\n")
            writer.flush()
        except BrokenPipeError:  # the client has gone
            discard(writer)
            break
    return 0


def discard(writer):
    """Send what is still buffered nowhere, or Python complains about it on exit."""
    try:
        target = writer.fileno()
    except OSError:  # not a real file
        return
    null = os.open(os.devnull, os.O_WRONLY)
    os.dup2(null, target)
    os.close(null)
