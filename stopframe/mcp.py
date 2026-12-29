"""MCP server over stdio: one JSON-RPC message per line."""

import json
import subprocess
import sys
import tempfile
import traceback

from . import __version__, cli

PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")
DEFAULT_TIMEOUT = 30
OUTPUT_TAIL = 4096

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
    with tempfile.TemporaryFile() as output:
        try:
            report = cli.inspect(arguments["binary"], arguments.get("args", ()), breaks,
                                 timeout=arguments.get("timeout", DEFAULT_TIMEOUT),
                                 stdin=subprocess.DEVNULL, output=output)
        except cli.Error as e:
            return {"content": [{"type": "text", "text": str(e)}], "isError": True}
        size = output.seek(0, 2)
        output.seek(max(0, size - OUTPUT_TAIL))
        report["output"] = output.read().decode("utf-8", "replace")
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
        return [reply for reply in map(answer, message) if reply is not None] or None
    return answer(message)


def answer(message):
    if not isinstance(message, dict) or not isinstance(message.get("method"), str):
        return failure(None, -32600, "not a request")
    if "id" not in message:
        return None
    params = message.get("params") or {}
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


def serve(reader, writer):
    """Answer requests from one binary stream on another until the end of input."""
    for line in reader:
        if not line.strip():
            continue
        reply = handle(line)
        if reply is not None:
            writer.write(json.dumps(reply).encode() + b"\n")
            writer.flush()
    return 0
