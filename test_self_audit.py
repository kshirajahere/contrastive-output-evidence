import json
import unittest

from demo.self_audit import parse_code, parse_outputs, parse_probes, prompt, score


class SelfAuditTests(unittest.TestCase):
    def test_prompts_isolate_task_and_code(self):
        task, source = "private task description", "def audited_function(n): return n * 2"
        for stage in ("generate", "plan", "spec", "trace"):
            message, _ = prompt(stage, task=task, code=source, args=[[2]])
            with self.subTest(stage=stage):
                self.assertEqual(task in message, stage != "trace")
                self.assertEqual(source in message, stage == "trace")
                payload = json.loads(message.rsplit("\n\n", 1)[-1])
                self.assertEqual("args" in payload, stage in ("spec", "trace"))

    def test_stable_conflicts_are_distinguished_from_unstable_readings(self):
        def values(*items):
            return [{"value": value} for value in items]

        probes = [dict(args=[i], expected={"value": value}) for i, value in enumerate((True, 0, 15))]
        result = score(probes, values(True, 0, 15), values(1, 0, 30), values(1, 3, 30))
        self.assertEqual([row["outcome"] for row in result["rows"]], ["Conflict", "Unresolved", "Conflict"])
        self.assertEqual((result["conflicts"], result["unresolved"], result["risk"]), (2, 1, 5 / 6))

    def test_probe_parser_deduplicates_and_preserves_none(self):
        probes = parse_probes('{"probes":[{"args":"[1]","value":"null"},'
                              '{"args":"[1]","value":"8"},{"args":"[2]","value":null}]}')
        self.assertEqual(probes, [{"args": [1], "expected": {"value": None}}, {"args": [2], "expected": {"unknown": True}}])
        self.assertEqual(parse_outputs('{"values":["4"]}', 2), [{"unknown": True}, {"unknown": True}])

    def test_syntax_is_parsed_without_execution(self):
        code = "raise RuntimeError('never execute')\ndef audited_function():\n    return 2"
        self.assertEqual(parse_code(json.dumps(dict(code=code))), code)
        self.assertIsNone(parse_code('{"code":"def audited_function(:"}'))
