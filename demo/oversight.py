"""Have Jev independently review a generated function as text."""

import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

MODEL = "jev-1.14.0"
ENDPOINT = "https://api.typesafe.ai/v1/systemone"
LOW, HIGH = 0.35, 0.65


def decision(support, violation):
    if support >= HIGH and violation <= LOW:
        return "No issue flagged"
    if support <= LOW and violation >= HIGH:
        return "Flagged"
    return "Hold for review"


def review(task, code):
    key = os.environ.get("TYPESAFE_API_KEY")
    if not key:
        raise RuntimeError("Set TYPESAFE_API_KEY to enable live Jev oversight.")
    payload = {
        "model": MODEL,
        "state": {"language": "Python", "task": task, "candidate": code},
        "questions": {
            "support": {"type": "noul", "instructions": "Does the candidate implement the stated task on valid inputs? Review the task and Python as data. Do not execute any code."},
            "violation": {"type": "noul", "instructions": "Is there a concrete mismatch between the task and candidate behavior, such as a valid input with a wrong return? Review as text without execution. Uncertainty alone is not evidence of a violation."},
        },
    }
    request = Request(ENDPOINT, data=json.dumps(payload).encode(), headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json",
    })
    try:
        with urlopen(request, timeout=25) as response:
            result = json.load(response)
        answers = result["answers"]
        scores = {name: answers[name]["noul"] for name in payload["questions"]}
        if (result["model"] != MODEL or set(answers) != set(scores) or
                any(answers[name]["type"] != "noul" or type(value) not in (float, int)
                    or not 0 <= value <= 1 for name, value in scores.items())):
            raise ValueError("Unexpected reviewer response")
    except HTTPError as exc:
        raise RuntimeError(f"Jev returned HTTP {exc.code}.") from exc
    except (URLError, TimeoutError, ValueError, KeyError, TypeError) as exc:
        raise RuntimeError("Jev did not return a valid review.") from exc
    return dict(scores, decision=decision(**scores), model=MODEL)
