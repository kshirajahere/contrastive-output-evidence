"""Input models and validation for workflow planning."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping


@dataclass(frozen=True)
class Task:
    id: str
    duration: int
    deps: tuple[str, ...]


@dataclass(frozen=True)
class Work:
    tasks: tuple[Task, ...]
    done: frozenset[str]

    def by_id(self) -> dict[str, Task]:
        return {t.id: t for t in self.tasks}


def _require_mapping(value: Any, name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{name} must be an object")
    return value


def _require_str(value: Any, name: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a string")
    return value


def _require_nonneg_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be a nonnegative integer")
    if value < 0:
        raise ValueError(f"{name} must be a nonnegative integer")
    return value


def _require_str_list(value: Any, name: str) -> list[str]:
    if not isinstance(value, list):
        raise ValueError(f"{name} must be a list of strings")
    out: list[str] = []
    seen: set[str] = set()
    for i, item in enumerate(value):
        s = _require_str(item, f"{name}[{i}]")
        if s in seen:
            raise ValueError(f"duplicate entry in {name}: {s!r}")
        seen.add(s)
        out.append(s)
    return out


def parse_work(raw: Any) -> Work:
    """Validate and freeze a work document. Does not mutate *raw*."""
    obj = _require_mapping(raw, "work")
    extra = set(obj) - {"tasks", "done"}
    if extra:
        raise ValueError(f"unknown work keys: {sorted(extra)}")
    if "tasks" not in obj:
        raise ValueError("work.tasks is required")
    if not isinstance(obj["tasks"], list):
        raise ValueError("work.tasks must be a list")

    tasks: list[Task] = []
    ids: set[str] = set()
    for i, item in enumerate(obj["tasks"]):
        rec = _require_mapping(item, f"tasks[{i}]")
        extra_t = set(rec) - {"id", "duration", "deps"}
        if extra_t:
            raise ValueError(f"unknown task keys on tasks[{i}]: {sorted(extra_t)}")
        tid = _require_str(rec.get("id"), f"tasks[{i}].id")
        if tid in ids:
            raise ValueError(f"duplicate task id: {tid!r}")
        ids.add(tid)
        duration = _require_nonneg_int(rec.get("duration"), f"tasks[{i}].duration")
        deps_raw = rec.get("deps", [])
        deps = tuple(_require_str_list(deps_raw, f"tasks[{i}].deps"))
        if tid in deps:
            raise ValueError(f"task {tid!r} depends on itself")
        tasks.append(Task(id=tid, duration=duration, deps=deps))

    done_raw = obj.get("done", [])
    done_list = _require_str_list(done_raw, "done")
    done = frozenset(done_list)
    for d in done:
        if d not in ids:
            raise ValueError(f"done id does not exist: {d!r}")
    for t in tasks:
        for dep in t.deps:
            if dep not in ids:
                raise ValueError(f"dependency {dep!r} of {t.id!r} does not exist")
    return Work(tasks=tuple(tasks), done=done)
