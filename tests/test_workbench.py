import copy
import importlib.util
import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


proxy = load_script("compact-tool-proxy")
overlay = load_script("apply-rdna4-overlay")


def chat_stream(deltas, finish="stop"):
    records = [{"id": "fixture", "model": proxy.MODEL, "choices": [{"index": 0, "delta": delta,
                "finish_reason": None}]} for delta in deltas]
    records.append({"id": "fixture", "model": proxy.MODEL,
                    "choices": [{"index": 0, "delta": {}, "finish_reason": finish}]})
    records.append({"id": "fixture", "choices": [], "usage": {"prompt_tokens": 50}})
    lines = [line for item in records for line in (b"data: " + proxy.encode(item) + b"\n", b"\n")]
    return lines + [b"data: [DONE]\n", b"\n"]


class ConfigurationTests(unittest.TestCase):
    def test_cli_and_editor_use_the_same_relay(self):
        cli = json.loads((ROOT / "config" / "copilot-providers.example.json").read_text(encoding="utf-8"))
        editor, = json.loads((ROOT / "config" / "vscode-chatLanguageModels.example.json").read_text(encoding="utf-8"))
        model, = cli["models"]
        provider, = cli["providers"]
        self.assertEqual(provider["name"], editor["name"])
        self.assertEqual(model["provider"], provider["name"])
        self.assertIn(model["id"], proxy.MODEL_IDS)
        self.assertEqual(model["maxPromptTokens"] + model["maxOutputTokens"], model["maxContextWindowTokens"])
        self.assertEqual({row["id"] for row in editor["models"]}, set(proxy.MODEL_IDS))
        for row in editor["models"]:
            self.assertEqual(row["url"], provider["baseUrl"] + "/chat/completions")
            self.assertEqual(row["maxOutputTokens"], model["maxOutputTokens"])
            self.assertEqual(row["requestHeaders"]["X-Inkling-Key"], provider["apiKey"])


class CompactToolsTests(unittest.TestCase):
    def test_only_known_descriptions_are_shortened(self):
        known = {"type": "function", "function": {
            "name": "powershell",
            "description": "original " * 50,
            "parameters": {
                "type": "object",
                "properties": {"command": {"type": "string", "description": "original " * 50, "minLength": 1}},
                "required": ["command"],
            },
        }}
        unknown = {"type": "function", "function": {"name": "custom", "description": "A custom tool."}}
        payload = {"tools": [copy.deepcopy(known), copy.deepcopy(unknown)]}
        size, saved = proxy.compact_tools(payload)
        self.assertGreater(saved["powershell"], 0)
        self.assertEqual(saved["custom"], 0)
        self.assertEqual(size["powershell"] - saved["powershell"], len(proxy.encode(payload["tools"][0])))
        actual = payload["tools"][0]["function"]
        self.assertEqual(actual["name"], "powershell")
        self.assertEqual(actual["parameters"]["required"], ["command"])
        self.assertEqual(actual["parameters"]["properties"]["command"]["minLength"], 1)
        self.assertEqual(payload["tools"][1], unknown)

    def test_review_dispatch_uses_advertised_agent_and_makes_name_visible(self):
        skill = {"name": "skill", "description": "original " * 50, "parameters": {
            "properties": {"skill": {"type": "string", "description":
                'The skill name to invoke. E.g., "pdf" or "code-reviewer"'}},
            "required": ["skill"],
        }}
        task = {"name": "task", "description": "Launch a specialized agent.", "parameters": {
            "properties": {"description": {"type": "string"}, "prompt": {"type": "string"},
                           "agent_type": {"type": "string", "enum": ["explore", "code-review"]},
                           "name": {"type": "string", "description": "Short agent name."}},
            "required": ["name", "prompt", "agent_type", "description"],
        }}
        other_task = copy.deepcopy(task)
        other_task["parameters"]["properties"]["agent_type"]["enum"] = ["explore"]
        original_task = copy.deepcopy(task)
        original_other = copy.deepcopy(other_task)
        proxy.compact_tools({"tools": [{"type": "function", "function": function}
                                       for function in (skill, task, other_task)]})
        self.assertNotIn("code-reviewer", proxy.encode(skill).decode())
        self.assertIn('agent_type="code-review"', skill["description"])
        self.assertTrue(task["description"].startswith('For code review without a matching skill, use agent_type="code-review".'))
        self.assertIn('required "name"', task["description"])
        self.assertTrue(task["description"].endswith(original_task["description"]))
        self.assertEqual(next(iter(task["parameters"]["properties"])), "name")
        self.assertEqual(task["parameters"], original_task["parameters"])
        self.assertEqual(other_task, original_other)


class ReviewTaskNameTests(unittest.TestCase):
    agent_types = ("code-review", "explore")
    arguments = {"agent_type": "code-review", "description": "Code review PR #63",
                 "prompt": "Review the branch diff for the skills dedup."}

    def test_adds_name_only_for_the_advertised_task_schema(self):
        properties = {key: {"type": "string"} for key in (*self.arguments, "name")}
        properties["agent_type"]["enum"] = list(self.agent_types)
        schema = {"required": list(properties), "properties": properties}
        tool = {"type": "function", "function": {"name": "task", "parameters": schema}}
        self.assertTrue(proxy.review_task_enabled({"tools": [tool]}))
        self.assertFalse(proxy.review_task_enabled({"tools": [tool], "tool_choice": "none"}))
        properties["name"]["pattern"] = "review"
        self.assertFalse(proxy.review_task_enabled({"tools": [tool]}))

    def test_repairs_the_streamed_review_call_and_preserves_parallel_tool_calls(self):
        arguments = proxy.encode(self.arguments).decode() + " "
        view = {"index": 1, "id": "read", "function": {"name": "view", "arguments": "{}"}}
        first = {"index": 0, "id": "review", "function": {"name": "task", "arguments": arguments[:35]}}
        rest = {"index": 0, "function": {"arguments": arguments[35:-1]}}
        end = {"index": 0, "function": {"arguments": arguments[-1:]}}
        incoming = chat_stream([{"tool_calls": [first, view]}, {"tool_calls": [rest]}, {"tool_calls": [end]}],
                               "tool_calls")
        output = list(proxy.task_name_stream(iter(incoming)))
        events = [json.loads(line[6:]) for line in output if line.startswith(b"data: {")]
        self.assertEqual(events[0]["choices"][0]["delta"]["tool_calls"][1], view)
        parts = [event["choices"][0]["delta"]["tool_calls"][0]["function"]["arguments"] for event in events[:3]]
        updated = json.loads("".join(parts))
        self.assertRegex(updated.pop("name"), r"^task-[0-9a-f]{12}$")
        self.assertEqual(updated, self.arguments)
        self.assertEqual(events[-2]["choices"][0]["finish_reason"], "tool_calls")
        self.assertEqual(output[-4:], incoming[-4:])

    def test_preserves_named_unknown_and_incomplete_calls(self):
        for args, finish in [(dict(self.arguments, name="review-pr-63"), "tool_calls"),
                             (dict(self.arguments, agent_type="explore"), "tool_calls"),
                             (self.arguments, "length")]:
            call = {"index": 0, "function": {"name": "task", "arguments": json.dumps(args)}}
            wire = chat_stream([{"tool_calls": [call]}], finish)
            self.assertEqual(list(proxy.task_name_stream(iter(wire))), wire)
        args = self.arguments
        function = {"name": "task", "arguments": json.dumps(args)}
        response = {"choices": [{"message": {"tool_calls": [{"function": function}]}, "finish_reason": "tool_calls"}]}
        self.assertTrue(proxy.task_name_response(response))
        updated = json.loads(function["arguments"])
        self.assertRegex(updated.pop("name"), r"^task-[0-9a-f]{12}$")
        self.assertEqual(updated, args)


class NativeQuestionTests(unittest.TestCase):
    legacy = ('{"name":"ask_user","args":{"message":"Elegí una etiqueta.",'
              '"requestedSchema":{"properties":{"etiqueta":{"type":"string","enum":["Alfa","Beta"],"default":"Alfa"}}}}')

    def test_ask_user_requires_an_advertised_tool_and_enabled_choice(self):
        tool = {"type": "function", "function": {"name": "ask_user", "parameters": {
            "properties": {"message": {"type": "string"}, "requestedSchema": {"type": "object"}}}}}
        self.assertTrue(proxy.question_enabled({"tools": [tool]}))
        self.assertFalse(proxy.question_enabled({"tools": []}))
        self.assertFalse(proxy.question_enabled({"tools": [tool], "tool_choice": "none"}))
        self.assertFalse(proxy.question_enabled({"tools": [tool], "tool_choice": {"function": {"name": "view"}}}))
        legacy = {"type": "function", "function": {"name": "ask_user", "parameters": {
            "properties": {"question": {"type": "string"}, "choices": {"type": "array"}}}}}
        self.assertFalse(proxy.question_enabled({"tools": [legacy]}))

    def test_converts_the_inkling_stream_with_both_native_choices(self):
        beginning = [{"role": "assistant"}, {"reasoning_content": "La decisión es del usuario."}]
        wire = chat_stream(beginning + [{"content": c} for c in self.legacy])
        converted = list(proxy.question_stream(iter(wire)))
        events = [json.loads(line[6:]) for line in converted if line.startswith(b"data: {")]
        self.assertEqual(events[1]["choices"][0]["delta"], beginning[1])
        call, = events[2]["choices"][0]["delta"]["tool_calls"]
        self.assertEqual(call["function"]["name"], "ask_user")
        self.assertEqual(json.loads(call["function"]["arguments"]), json.loads(self.legacy + "}")["args"])
        self.assertEqual(events[3]["choices"][0]["finish_reason"], "tool_calls")
        self.assertEqual(events[4]["usage"], {"prompt_tokens": 50})
        self.assertEqual(converted[-2], b"data: [DONE]\n")

    def test_preserves_examples_native_calls_and_truncated_output(self):
        for content, finish in [("```json\n" + self.legacy + "\n```", "stop"),
                                (self.legacy + "\nEjemplo de JSON.", "stop"),
                                (self.legacy, "length"), ('{"name":"edit","args":{}}', "stop")]:
            outgoing = chat_stream([{"content": content}], finish)
            self.assertEqual(list(proxy.question_stream(iter(outgoing))), outgoing)
        outgoing = chat_stream([{"tool_calls": [{"index": 0, "function": {"name": "ask_user"}}]}], "tool_calls")
        self.assertEqual(list(proxy.question_stream(iter(outgoing))), outgoing)

    def test_converts_buffered_answer_and_rejects_bad_shapes(self):
        item = {"choices": [{"finish_reason": "stop", "message": {"content": self.legacy}}]}
        self.assertTrue(proxy.question_response(item))
        self.assertEqual(item["choices"][0]["finish_reason"], "tool_calls")
        self.assertIsNone(item["choices"][0]["message"]["content"])
        self.assertIsNone(proxy.question_call('{"name":"ask_user","args":{"question":"Test?","choices":[5]}}'))
        self.assertIsNone(proxy.question_call('{"name":"ask_user","args":{"command":"x","question":"Test?"}}'))
        self.assertIsNone(proxy.question_call(self.legacy[:-1]))
        self.assertIsNone(proxy.question_call('{"name":"ask_user","args":{"question":"Test?"}'))


class OverlayTests(unittest.TestCase):
    def test_overlay_is_idempotent_and_preserves_windows_endings(self):
        original = b"first\r\nsecond\r\n"
        result = b"first\r\nchanged\r\n"
        change = {
            "path": "engine/src/example.c",
            "before_sha256": overlay.sha256(b"first\nsecond\n"),
            "after_sha256": overlay.sha256(b"first\nchanged\n"),
            "hunks": [{"line": 1, "delete": 1, "insert": "changed\n"}],
        }
        self.assertEqual(overlay.patched_file(original, change), result)
        self.assertEqual(overlay.patched_file(result, change), result)
        with self.assertRaisesRegex(ValueError, "pinned engine revision"):
            overlay.patched_file(b"unrelated edit\n", change)
