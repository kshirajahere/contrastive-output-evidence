import hashlib
import json
import unittest
from pathlib import Path

from project_cases.replay import verify


class ProjectReplayTests(unittest.TestCase):
    def test_project_reviews_match_the_actual_python_projects(self):
        root = Path(__file__).resolve().parent / "project_cases"
        examples = {row["candidate"]: row for row in json.loads((root / "demo.json").read_bytes())}
        for row in json.loads((root / "reviews.json").read_bytes()):
            with self.subTest(project=row["candidate"]):
                reproduced = verify(row)
                saved = examples[row["candidate"]]
                self.assertEqual(saved["witnesses"], reproduced["witnesses"])
                self.assertEqual((saved["failed"], saved["tests"]), (reproduced["failed"], reproduced["tests"]))
                self.assertTrue(any(prediction["outcome"] == "Conflict" and witness["mismatch"]
                                    for prediction, witness in zip(saved["audit"]["rows"], saved["witnesses"])))

    def test_esbuild_snapshot_matches_review_and_runtime_outputs(self):
        root = Path(__file__).resolve().parent / "project_cases"
        example = next(row for row in json.loads((root / "demo.json").read_bytes()) if row["candidate"] == "esbuild")
        review = json.loads((root / "esbuild_review.json").read_bytes())
        checks = json.loads((root / "esbuild_checks.json").read_bytes())
        for name, source in example["files"].items():
            self.assertEqual(hashlib.sha256(source.encode()).hexdigest(), review["hashes"][name])
        self.assertEqual(example["audit"], review["audit"])
        self.assertEqual(example["oversight"], review["oversight"])
        self.assertEqual(sum(row["mismatch"] for row in checks), example["failed"])
        self.assertEqual(len(checks), example["tests"])
        self.assertEqual(checks[0]["observed"], {"value": True})
        self.assertEqual(checks[0]["expected"], {"value": False})
        self.assertTrue(all(row["fixed"] == row["expected"]["value"] for row in checks))
        self.assertEqual(example["audit"]["rows"][0]["outcome"], "Conflict")
