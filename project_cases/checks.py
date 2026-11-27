"""Acceptance cases for the authored project contracts, separate from the reviewers."""

from copy import deepcopy


def task(name, duration, *deps):
    return {"id": name, "duration": duration, "deps": list(deps)}


def work(tasks, done=()):
    return {"tasks": tasks, "done": list(done)}


WORKFLOW = (
    ("empty board", work([]), {"ready": [], "finish": {}, "makespan": 0}),
    ("completed work starts at zero", work([task("design", 8), task("ship", 4, "design")], ["design"]),
     {"ready": ["ship"], "finish": {"design": 0, "ship": 4}, "makespan": 4}),
    ("parallel review and build", work([task("launch", 1, "build", "review"), task("review", 3),
                                       task("build", 5)]),
     {"ready": ["build", "review"], "finish": {"build": 5, "review": 3, "launch": 6}, "makespan": 6}),
    ("diamond with an already finished root",
     work([task("deploy", 2, "web", "docs"), task("docs", 3, "brief"), task("web", 7, "brief"),
           task("brief", 9)], ["brief"]),
     {"ready": ["docs", "web"], "finish": {"brief": 0, "docs": 3, "web": 7, "deploy": 9}, "makespan": 9}),
    ("zero duration is different from done", work([task("handoff", 6, "checkpoint"), task("checkpoint", 0)]),
     {"ready": ["checkpoint"], "finish": {"checkpoint": 0, "handoff": 6}, "makespan": 6}),
    ("two disconnected tracks", work([task("qa", 4, "fix"), task("catalog", 2), task("fix", 3)]),
     {"ready": ["catalog", "fix"], "finish": {"catalog": 2, "fix": 3, "qa": 7}, "makespan": 7}),
    ("release across programming and content teams",
     work([task("publish", 3, "qa", "help"), task("brief", 2), task("ui", 5, "brief"),
           task("qa", 2, "ui", "api"), task("help", 4, "brief"), task("api", 7, "brief"),
           task("announce", 1, "publish")], ["brief"]),
     {"ready": ["api", "help", "ui"], "finish": {"brief": 0, "api": 7, "help": 4, "ui": 5,
                                                  "qa": 9, "publish": 12, "announce": 13}, "makespan": 13}),
    ("pending cycle", work([task("a", 1, "b"), task("b", 2, "a")]), ValueError),
    ("completed cycle", work([task("a", 1, "b"), task("b", 2, "a")], ["a", "b"]), ValueError),
    ("missing dependency", work([task("a", 1, "missing")]), ValueError),
    ("duplicate task", work([task("a", 1), task("a", 3)]), ValueError),
    ("boolean duration", work([task("a", True)]), ValueError),
    ("unknown completed task", work([task("a", 1)], ["missing"]), ValueError),
)


def event(kind, id=None, sku=None, qty=None):
    return dict(kind=kind, **{key: value for key, value in (("id", id), ("sku", sku), ("qty", qty))
                             if value is not None})


def stock(initial, *events):
    return {"stock": initial, "events": list(events)}


def report(stock, available, active=(), rejected=()):
    return {"stock": stock, "available": available, "active": list(active), "rejected": list(rejected)}


STOCKROOM = (
    ("empty warehouse", stock({}), report({}, {})),
    ("first hold", stock({"lamp": 6}, event("reserve", "a", "lamp", 4)),
     report({"lamp": 6}, {"lamp": 2}, ["a"])),
    ("competing holds", stock({"lamp": 6}, event("reserve", "a", "lamp", 4), event("reserve", "b", "lamp", 3)),
     report({"lamp": 6}, {"lamp": 2}, ["a"], [1])),
    ("cancel frees quantity", stock({"lamp": 6}, event("reserve", "a", "lamp", 4), event("cancel", "a"),
                                    event("reserve", "b", "lamp", 6)),
     report({"lamp": 6}, {"lamp": 0}, ["b"])),
    ("shipment consumes exactly once", stock({"lamp": 6}, event("reserve", "a", "lamp", 4), event("ship", "a"),
                                             event("ship", "a"), event("cancel", "a")),
     report({"lamp": 2}, {"lamp": 2}, rejected=[2, 3])),
    ("shipped ID is spent", stock({"lamp": 6}, event("reserve", "a", "lamp", 2), event("ship", "a"),
                                   event("reserve", "a", "lamp", 2)),
     report({"lamp": 4}, {"lamp": 4}, rejected=[2])),
    ("canceled ID is spent", stock({"lamp": 6}, event("reserve", "a", "lamp", 2), event("cancel", "a"),
                                    event("reserve", "a", "lamp", 2)),
     report({"lamp": 6}, {"lamp": 6}, rejected=[2])),
    ("failed ID can be retried", stock({"lamp": 1}, event("reserve", "a", "lamp", 2),
                                      event("restock", sku="lamp", qty=2), event("reserve", "a", "lamp", 2)),
     report({"lamp": 3}, {"lamp": 1}, ["a"], [0])),
    ("independent SKUs and sorted active IDs",
     stock({"lamp": 3}, event("reserve", "z", "lamp", 1), event("restock", sku="desk", qty=1),
           event("reserve", "a", "desk", 1)), report({"lamp": 3, "desk": 1}, {"lamp": 2, "desk": 0}, ["a", "z"])),
    ("unknown SKU", stock({"lamp": 4}, event("reserve", "a", "desk", 1)),
     report({"lamp": 4}, {"lamp": 4}, rejected=[0])),
    ("busy receiving and shipping shift",
     stock({"lamp": 9, "tray": 4}, event("reserve", "a", "lamp", 5), event("reserve", "b", "wire", 1),
           event("reserve", "c", "tray", 4), event("ship", "c"), event("reserve", "d", "lamp", 6),
           event("restock", sku="lamp", qty=3), event("reserve", "d", "lamp", 6), event("cancel", "a"),
           event("reserve", "a", "lamp", 1), event("ship", "d")),
     report({"lamp": 6, "tray": 0}, {"lamp": 6, "tray": 0}, rejected=[1, 4, 8])),
    ("missing amount", stock({"lamp": 4}, event("reserve", "a", "lamp")), ValueError),
    ("boolean amount", stock({"lamp": 4}, event("reserve", "a", "lamp", True)), ValueError),
)


def observe(function, payload):
    argument = deepcopy(payload)
    try:
        result = {"value": function(argument)}
    except ValueError:
        result = {"error": "ValueError"}
    if argument != payload:
        raise AssertionError("Candidate modified its input")
    return result


def evaluate(function, cases):
    checks = []
    for name, payload, expected in cases:
        actual = observe(function, payload)
        target = {"error": "ValueError"} if expected is ValueError else {"value": expected}
        checks.append({"name": name, "passed": actual == target, "expected": target, "actual": actual})
    return checks
