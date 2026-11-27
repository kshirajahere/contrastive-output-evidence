import json
import unittest

from demo.live import decode_review, extract_grok, make_request, parse_json


class DemoTests(unittest.TestCase):
    def setUp(self):
        self.sample = dict(before="def audited_function(n):\n    return n > 5", line=2,
                           replacement="    return n >= 5", calls=[{"args": [4], "kwargs": {}},
                                                                   {"args": [5], "kwargs": {}}],
                           original_return="WITHHELD", prior_prediction="WITHHELD")

    def test_first_prompt_uses_only_the_edited_version(self):
        prompt, schema = make_request("first", self.sample)
        payload = json.loads(prompt.rsplit("\n\n", 1)[-1])
        self.assertEqual(set(payload), {"edited_source", "calls"})
        self.assertIn("return n >= 5", payload["edited_source"])
        self.assertNotIn("WITHHELD", prompt)
        self.assertEqual(schema["properties"]["calls"]["items"]["required"], ["after"])

    def test_audit_uses_a_blind_reverse_order_and_restores_alignment(self):
        prompt, _ = make_request("audit", self.sample)
        payload = json.loads(prompt.rsplit("\n\n", 1)[-1])
        self.assertEqual(payload["calls"], self.sample["calls"][::-1])
        self.assertEqual(payload["original_source"], self.sample["before"])
        self.assertNotIn("WITHHELD", prompt)
        decoded = decode_review('{"calls":[{"before":"false","after":"true","reached":true},'
                                '{"before":"false","after":"false","reached":true}]}', "audit")
        self.assertEqual([row["after"]["value"] for row in decoded["calls"]], [False, True])

    def test_unknown_is_distinct_from_a_return_of_none(self):
        data = decode_review('{"calls":[{"after":null},{"after":"null"}]}', "first")
        self.assertEqual(data["calls"], [{"after": {"unknown": True}}, {"after": {"value": None}}])

    def test_malformed_fixture_and_model_output_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "valid Python"):
            make_request("first", dict(self.sample, replacement="    return ("))
        with self.assertRaisesRegex(ValueError, "Replace one"):
            make_request("first", dict(self.sample, replacement="    return n\n"))
        for value in ("1e999", "NaN", "99999999999999999999", "1e30"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_json(value)
        with self.assertRaisesRegex(RuntimeError, "unsupported value"):
            decode_review('{"calls":[{"after":"1e999"},{"after":"null"}]}', "first")

    def test_the_event_log_must_show_a_final_message_without_tools(self):
        message = '{"calls":[{"after":"1"},{"after":"2"}]}'
        records = [{"type": "available_commands", "tools": []}, {"type": "text", "data": message},
                   {"type": "end", "stopReason": "end_turn", "modelUsage": {"grok-4.6-build": {}}}]
        log = "\n".join(map(json.dumps, records))
        self.assertEqual(extract_grok(log), message)
        with self.assertRaisesRegex(RuntimeError, "advertised tools"):
            extract_grok('{"type":"available_commands","tools":["run_terminal_command"]}\n' + log)
        with self.assertRaisesRegex(RuntimeError, "unexpected action"):
            extract_grok('{"type":"tool_call"}\n' + log)
        with self.assertRaisesRegex(RuntimeError, "complete review"):
            extract_grok(json.dumps(records[1]))
        with self.assertRaisesRegex(RuntimeError, "requested model"):
            extract_grok(log.replace("grok-4.6-build", "another-model"))
