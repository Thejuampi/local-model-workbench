"""Shorten known Copilot tool descriptions for the local Inkling model."""

import argparse
from collections import Counter
import hmac
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import time
from uuid import uuid4


HOST = "127.0.0.1"
PORT = 8091
UPSTREAM_PORT = 8090
SERVICE = "inkling-compact-tools"
CHAT_PATH = "/v1/chat/completions"
GROUP = "Local llama.cpp (compact tools)"
MODEL = "inkling-2-mini"
MODEL_IDS = (MODEL, "inkling-2-mini-74k", "inkling-2-mini-128k", "inkling-2-mini-200k")
MAX_REQUEST_BYTES = 16 * 1024 * 1024
ASK_USER_PREFIX = '{"name":"ask_user","args":'
MAX_QUESTION_ENVELOPE = 8192
MAX_TASK_STREAM_BYTES = 128 * 1024

DESCRIPTIONS = {
    "view": "Read a file, line range, or directory in the workspace.",
    "glob": "Find workspace paths matching a glob pattern.",
    "grep": "Search file contents with ripgrep and optional filters.",
    "edit": "Replace an exact, unique text match in an existing file. Preserve indentation.",
    "create": "Create a new file with supplied content. Use edit for existing files.",
    "powershell": (
        "Run a PowerShell command in the workspace. Keep dependent setup and commands "
        "in one call. Synchronous calls may return a shellId if still running. "
        "Use read_powershell for output and stop_powershell to stop a shell."
    ),
    "read_powershell": "Read status and output from the specified PowerShell shellId.",
    "write_powershell": "Send input to the specified PowerShell shellId.",
    "stop_powershell": "Stop the specified PowerShell shellId.",
    "skill": "Load the instructions for a matching skill by its exact advertised name.",
    "sql": "Query or update the current session's isolated SQLite database.",
    "ask_user": "Open the native question dialog with a tool call using the advertised schema.",
}

# Keep all schema constraints. Shorten only documentation whose meaning is known.
PARAMETER_DESCRIPTIONS = {
    "skill": {"skill": "Exact name of an installed skill."},
    "powershell": {
        "command": "PowerShell command to run.",
        "description": "Short user-facing description of the command.",
        "mode": "Run synchronously or asynchronously.",
        "initial_wait": "Initial wait in seconds for a synchronous command.",
        "detach": "Detach an asynchronous, long-lived process when requested and approved.",
    },
}


def encode(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def compact_tools(payload):
    sizes = Counter()
    original_sizes = Counter()
    review_available = review_task_enabled(payload)
    for tool in payload.get("tools") or []:
        function = tool.get("function") if isinstance(tool, dict) else None
        if not isinstance(function, dict):
            continue
        name = function.get("name")
        if not isinstance(name, str):
            continue
        before = len(encode(tool))
        description = DESCRIPTIONS.get(name)
        if name == "skill" and review_available:
            description += ' Without a matching skill, code review uses task with agent_type="code-review".'
        shorten_description(function, description)
        parameters = function.get("parameters") or {}
        properties = parameters.get("properties") or {}
        for key, description in PARAMETER_DESCRIPTIONS.get(name, {}).items():
            shorten_description(properties.get(key), description)
        if name == "task":
            describe_review_dispatch(function, parameters, properties)
        original_sizes[name] += before
        sizes[name] += before - len(encode(tool))
    return dict(original_sizes), dict(sizes)


def describe_review_dispatch(function, parameters, properties):
    agent_type = properties.get("agent_type")
    agent_types = (agent_type.get("enum") or []) if isinstance(agent_type, dict) else []
    required = parameters.get("required") or []
    if "code-review" not in agent_types or "name" not in required:
        return
    name = properties.get("name")
    description = function.get("description")
    if not isinstance(name, dict) or name.get("type") != "string" or not isinstance(description, str):
        return
    function["description"] = (
        'For code review without a matching skill, use agent_type="code-review". '
        'Include the required "name" in every task call.\n\n' + description
    )
    parameters["properties"] = {"name": name, **properties}


def shorten_description(schema, replacement):
    if isinstance(schema, dict) and replacement:
        original = schema.get("description")
        if isinstance(original, str) and len(replacement) < len(original):
            schema["description"] = replacement


def enabled_tool_parameters(payload, tool_name):
    choice = payload.get("tool_choice", "auto")
    if isinstance(choice, dict):
        function = choice.get("function")
        choice = function.get("name") if isinstance(function, dict) else "none"
    if choice not in ("auto", "required", tool_name) or payload.get("n", 1) != 1:
        return {}
    for tool in payload.get("tools") or []:
        if not isinstance(tool, dict) or tool.get("type") != "function":
            continue
        function = tool.get("function")
        if not isinstance(function, dict) or function.get("name") != tool_name:
            continue
        schema = function.get("parameters")
        return schema if isinstance(schema, dict) else {}
    return {}


def question_enabled(payload):
    properties = enabled_tool_parameters(payload, "ask_user").get("properties")
    return isinstance(properties, dict) and {"message", "requestedSchema"} <= properties.keys()


def review_task_enabled(payload):
    parameters = enabled_tool_parameters(payload, "task")
    properties = parameters.get("properties")
    required = parameters.get("required")
    if not isinstance(properties, dict) or not isinstance(required, list):
        return False
    if set(required) != {"name", "agent_type", "prompt", "description"}:
        return False
    if any(not isinstance(properties.get(key), dict) or properties[key].get("type") != "string" for key in required):
        return False
    name = properties["name"]
    if name.keys() - {"type", "description"}:
        return False
    types = properties["agent_type"].get("enum")
    return isinstance(types, list) and "code-review" in types


def review_task_name_suffix(arguments):
    if not isinstance(arguments, str):
        return None
    try:
        args = json.loads(arguments)
    except ValueError:
        return None
    if not isinstance(args, dict) or "name" in args or args.get("agent_type") != "code-review":
        return None
    if any(not isinstance(args.get(key), str) or not args[key].strip() for key in ("prompt", "description")):
        return None
    return f',"name":"task-{uuid4().hex[:12]}"'


def task_name_response(item):
    choices = item.get("choices") or []
    if len(choices) != 1 or choices[0].get("finish_reason") != "tool_calls":
        return False
    changed = False
    for call in (choices[0].get("message") or {}).get("tool_calls") or []:
        function = call.get("function") or {}
        if function.get("name") == "task":
            arguments = function.get("arguments")
            if suffix := review_task_name_suffix(arguments):
                end = arguments.rfind("}")
                function["arguments"] = arguments[:end] + suffix + arguments[end:]
                changed = True
    return changed


def task_name_stream(lines):
    """Hold native task argument fragments until a complete tool call can be validated."""
    held = []
    fragments = {}
    held_bytes = 0
    for line in lines:
        if not fragments and b'"tool_calls"' not in line:
            yield line
            continue
        item = None
        finish = None
        if line.startswith(b"data: {"):
            try:
                item = json.loads(line[6:])
                choices = item.get("choices") or []
                choice = choices[0] if len(choices) == 1 else {}
                finish = choice.get("finish_reason")
                for call in (choice.get("delta") or {}).get("tool_calls") or []:
                    function = call.get("function") or {}
                    index = call.get("index")
                    if not isinstance(index, int):
                        continue
                    if function.get("name") == "task":
                        fragments.setdefault(index, [])
                    if index in fragments and isinstance(function.get("arguments"), str):
                        fragments[index].append((len(held), function))
            except (ValueError, TypeError, AttributeError):
                held.append((line, None))
                break
        if not fragments:
            yield line
            continue
        held.append((line, item))
        held_bytes += len(line)
        if held_bytes > MAX_TASK_STREAM_BYTES or line.startswith(b"data: [DONE]"):
            break
        if finish:
            if finish == "tool_calls":
                for parts in fragments.values():
                    arguments = "".join(function["arguments"] for _, function in parts)
                    if suffix := review_task_name_suffix(arguments):
                        last_record, last_function = next(
                            (record, function) for record, function in reversed(parts) if "}" in function["arguments"]
                        )
                        end = last_function["arguments"].rfind("}")
                        piece = last_function["arguments"]
                        last_function["arguments"] = piece[:end] + suffix + piece[end:]
                        held[last_record] = (None, held[last_record][1])
            break
    for line, item in held:
        yield b"data: " + encode(item) + b"\n" if line is None else line
    yield from lines


def question_call(text):
    """Promote a single-choice schema envelope from Inkling's text channel."""
    if not isinstance(text, str) or len(text) > MAX_QUESTION_ENVELOPE:
        return None
    text = text.strip()
    try:
        body = json.loads(text)
    except json.JSONDecodeError as error:
        if error.pos != len(text) or not text.endswith("}"):
            return None
        try:
            body = json.loads(text + "}")
        except json.JSONDecodeError:
            return None
    if not isinstance(body, dict) or set(body) != {"name", "args"} or body["name"] != "ask_user":
        return None
    args = body["args"]
    if not isinstance(args, dict) or set(args) != {"message", "requestedSchema"}:
        return None
    question = args["message"]
    if not isinstance(question, str) or not question.strip():
        return None
    schema = args["requestedSchema"]
    properties = schema.get("properties") if isinstance(schema, dict) else None
    if not isinstance(properties, dict) or len(properties) != 1:
        return None
    field = next(iter(properties.values()))
    choices = field.get("enum") if isinstance(field, dict) else None
    if not isinstance(choices, list) or not choices or any(not isinstance(value, str) or not value.strip() for value in choices):
        return None
    return {"id": "call_" + uuid4().hex, "type": "function",
            "function": {"name": "ask_user", "arguments": encode(args).decode("utf-8")}}


def question_response(item):
    choices = item.get("choices") or []
    if len(choices) == 1:
        choice = choices[0]
        message = choice.get("message") or {}
        if choice.get("finish_reason") == "stop" and not message.get("tool_calls"):
            if call := question_call(message.get("content")):
                message.update(content=None, tool_calls=[call])
                choice["finish_reason"] = "tool_calls"
                return True
    return False


def question_stream(lines):
    """Hold a possible question prefix only. Relay normal and native output immediately."""
    held = []
    text = ""
    for line in lines:
        if not line.startswith(b"data: {"):
            if held and not line.strip():
                held.append(line)
                continue
            if held:
                yield from held
                yield line
                yield from lines
                return
            yield line
            continue
        try:
            item = json.loads(line[6:])
            choices = item.get("choices") or []
            choice = choices[0] if len(choices) == 1 else {}
            delta = choice.get("delta") or {}
            if not isinstance(delta, dict):
                raise ValueError("Invalid stream delta")
        except (ValueError, TypeError, AttributeError):
            yield from held
            yield line
            yield from lines
            return
        finish = choice.get("finish_reason")
        piece = delta.get("content")
        if isinstance(piece, str):
            text += piece
        if delta.get("tool_calls") or len(text) > MAX_QUESTION_ENVELOPE:
            yield from held
            yield line
            yield from lines
            return
        if finish:
            if finish == "stop" and (call := question_call(text)):
                call["index"] = 0
                invoke = dict(choice, delta={"tool_calls": [call]}, finish_reason=None)
                yield b"data: " + encode(dict(item, choices=[invoke])) + b"\n\n"
                choice.update(delta={}, finish_reason="tool_calls")
                yield b"data: " + encode(item) + b"\n"
            else:
                yield from held
                yield line
            yield from lines
            return
        if not text:
            yield line
            continue
        prefix = "".join(text.split())
        if ASK_USER_PREFIX.startswith(prefix) or prefix.startswith(ASK_USER_PREFIX):
            held.append(line)
            continue
        yield from held
        yield line
        yield from lines
        return
    yield from held


class Handler(BaseHTTPRequestHandler):
    timeout = 20

    def do_GET(self):
        if self.path != "/health":
            self.send_error(404)
            return
        self.send_json(200, {"status": "ok", "service": SERVICE})

    def do_POST(self):
        if self.path != CHAT_PATH:
            self.send_error(404)
            return
        headers = self.headers
        host_ok = headers.get("Host") == f"{HOST}:{PORT}"
        key_ok = hmac.compare_digest(
            headers.get("X-Inkling-Key", "").encode("utf-8"), self.server.key
        ) or hmac.compare_digest(
            headers.get("Authorization", "").encode("utf-8"), b"Bearer " + self.server.key
        )
        if not host_ok or not key_ok:
            print(json.dumps({"status": 403, "host_ok": host_ok, "key_ok": key_ok}), flush=True)
            self.send_error(403)
            return
        try:
            length = int(headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_REQUEST_BYTES:
                self.send_error(413)
                return
            raw = self.rfile.read(length)
            payload = json.loads(raw)
            if not isinstance(payload, dict) or payload.get("model") not in MODEL_IDS:
                self.send_error(400)
                return
            model_id = payload["model"]
            payload["model"] = MODEL
            questions = question_enabled(payload)
            review_tasks = review_task_enabled(payload)
            original_sizes, saved = compact_tools(payload)
            data = encode(payload)
        except (ValueError, TypeError, AttributeError, UnicodeError):
            self.send_error(400)
            return

        start = time.perf_counter()
        upstream = HTTPConnection(HOST, UPSTREAM_PORT, timeout=480)
        downstream_started = False
        first_token_ms = None
        prompt_tokens = None
        status = None
        try:
            upstream.request("POST", CHAT_PATH, body=data, headers={"Content-Type": "application/json"})
            response = upstream.getresponse()
            status = response.status
            content_type = response.getheader("Content-Type", "application/json")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            downstream_started = True
            if "text/event-stream" in content_type:
                lines = iter(response.readline, b"")
                if questions:
                    lines = question_stream(lines)
                if review_tasks:
                    lines = task_name_stream(lines)
                for line in lines:
                    if line.startswith(b"data: {"):
                        try:
                            item = json.loads(line[6:])
                            if model_id != MODEL and item.get("model") == MODEL:
                                item["model"] = model_id
                                line = b"data: " + encode(item) + b"\n"
                            usage = item.get("usage")
                            if usage:
                                prompt_tokens = usage.get("prompt_tokens", prompt_tokens)
                            if first_token_ms is None and any(
                                any(choice.get("delta", {}).get(k) for k in ("content", "reasoning_content", "tool_calls"))
                                for choice in item.get("choices", ())
                            ):
                                first_token_ms = round(1000 * (time.perf_counter() - start))
                        except (ValueError, TypeError, AttributeError):
                            pass
                    self.wfile.write(line)
                    self.wfile.flush()
            else:
                body = response.read()
                try:
                    item = json.loads(body)
                    changed = questions and question_response(item)
                    if review_tasks and task_name_response(item):
                        changed = True
                    if model_id != MODEL and item.get("model") == MODEL:
                        item["model"] = model_id
                        changed = True
                    if changed:
                        body = encode(item)
                    prompt_tokens = (item.get("usage") or {}).get("prompt_tokens")
                except (ValueError, TypeError, AttributeError):
                    pass
                self.wfile.write(body)
        except (HTTPException, OSError):
            if not downstream_started:
                self.send_error(502, "Local Inkling endpoint unavailable")
        finally:
            upstream.close()
            print(json.dumps({
                "status": status,
                "model": model_id,
                "bytes_before": len(raw),
                "bytes_after": len(data),
                "tool_bytes_before": original_sizes,
                "tool_bytes_saved": saved,
                "first_token_ms": first_token_ms,
                "prompt_tokens": prompt_tokens,
                "total_ms": round(1000 * (time.perf_counter() - start)),
            }), flush=True)

    def send_json(self, status, data):
        body = encode(data)
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        # Only the structured metrics above are recorded.
        pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("config", type=Path, help="VS Code chatLanguageModels.json")
    args = parser.parse_args()
    groups = json.loads(args.config.read_text(encoding="utf-8-sig"))
    key = next(group["apiKey"] for group in groups if group.get("name") == GROUP)
    if not isinstance(key, str) or len(key) < 32 or key == "REPLACE_WITH_YOUR_LOCAL_RELAY_KEY":
        raise ValueError("Missing compact endpoint API key")
    with ThreadingHTTPServer((HOST, PORT), Handler) as server:
        server.key = key.encode("utf-8")
        server.serve_forever()


if __name__ == "__main__":
    main()
