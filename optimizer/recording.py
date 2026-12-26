"""Decode only literal SavedVariables tables. No Lua interpreter or code execution."""

from __future__ import annotations

import math
import re
from pathlib import Path

# WoW writes numerically indexed table fields, bare array entries and trailing commas.
# Comments refer to original numeric indices. Match exactly at the current cursor.
TOKEN = re.compile(
    r"""\s+|--[^\n]*|"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|-?\d+(?:\.\d*)?(?:[eE][-+]?\d+)?|[A-Za-z_]\w*|[][{}=,;]""",
    re.DOTALL,
)
ESCAPE = re.compile(r"\\(\d{1,3}|x[0-9a-fA-F]{2}|\r?\n|.)", re.DOTALL)
CHARS = {
    "n": "\n",
    "t": "\t",
    "r": "\r",
    "a": "\a",
    "b": "\b",
    "v": "\v",
    "f": "\f",
    "\\": "\\",
    '"': '"',
    "'": "'",
    "\n": "\n",
    "\r\n": "\n",
}


def unquote(s):
    if "\\" not in s:
        return s[1:-1]

    def replace(m):
        v = m[1]
        if v.isdigit() or v.startswith("x"):
            code = int(v[1:], 16) if v.startswith("x") else int(v)
            if not 0 <= code <= 255:
                raise ValueError("Invalid byte escape")
            return chr(code)
        if v not in CHARS:
            raise ValueError("Invalid Lua escape")
        return CHARS[v]

    return ESCAPE.sub(replace, s[1:-1])


def literal(text):
    """Subset used by the client and synthetic fixtures, with bounded recursion."""
    offset = 0

    def take():
        nonlocal offset
        while offset < len(text):
            token = TOKEN.match(text, offset)
            if not token:
                raise ValueError(f"Unsupported token at character {offset}")
            s = token[0]
            offset = token.end()
            if not s.isspace() and not s.startswith("--"):
                return s
        return ""

    def value(token, depth=0):
        if depth > 64:
            raise ValueError("Excessively nested table")
        if token == "{":
            data = {}
            index = 0
            t = take()
            while t != "}":
                if t == "[":
                    k = value(take(), depth + 1)
                    if type(k) not in (str, int) or take() != "]" or take() != "=":
                        raise ValueError("Invalid table key")
                    t = take()
                elif t and (t[0].isalpha() or t[0] == "_") and t not in ("true", "false", "nil"):
                    if take() != "=":
                        raise ValueError("Expected key assignment")
                    k = t
                    t = take()
                else:
                    index += 1
                    k = index
                if str(k) in data:
                    raise ValueError(f"Duplicate table key {k}")
                data[str(k)] = value(t, depth + 1)
                t = take()
                if t in (",", ";"):
                    t = take()
                elif t != "}":
                    raise ValueError("Missing delimiter or truncated table")
            # A bare nil advances the implicit index but leaves no Lua key.
            # Keep it until the table closes so duplicates are still rejected.
            return {key: item for key, item in data.items() if item is not None}
        if token in ("true", "false", "nil"):
            return {"true": True, "false": False, "nil": None}[token]
        if token and token[0] in ("'", '"'):
            return unquote(token)
        if not token or token[0] not in "0123456789-":
            raise ValueError("Expected a literal")
        number = float(token) if "." in token or "e" in token.lower() else int(token)
        if not math.isfinite(number):
            raise ValueError("Non-finite number")
        return number

    if take() != "QuestTempoDB" or take() != "=":
        raise ValueError("Expected QuestTempoDB")
    data = value(take())
    tail = take()
    if tail == ";":
        tail = take()
    if tail or not isinstance(data, dict):
        raise ValueError("Unexpected SavedVariables content")
    return data


FIELDS = [
    "session",
    "at",
    "route",
    "step",
    "decision",
    "group",
    "map",
    "x",
    "y",
    "wx",
    "wy",
    "wz",
    "instance",
    "speed",
    "facing",
    "mode",
    "combat",
    "dead",
    "afk",
    "indoor",
    "swim",
    "fall",
    "mounted",
    "taxi",
    "hp",
    "rage",
    "encounter",
]
BOOL = {"combat", "dead", "afk", "indoor", "swim", "fall", "mounted", "taxi"}
INT = {"session", "decision", "group", "map", "instance", "hp", "rage", "encounter"}
TEXT = {"route", "step", "mode"}


def movement(row, index):
    fields = row.split("|")
    if len(fields) != len(FIELDS) + 1 or fields[0] != "M":
        raise ValueError("Unknown position encoding")
    d = {"kind": "position", "seq": int(index)}
    for key, v in zip(FIELDS, fields[1:], strict=True):
        if v == "":
            continue
        if key in BOOL:
            if v not in ("1", "0"):
                raise ValueError("Invalid boolean")
            d[key] = v == "1"
        elif key in INT:
            d[key] = int(v)
        elif key in TEXT:
            d[key] = v
        else:
            d[key] = float(v)
            if not math.isfinite(d[key]):
                raise ValueError("Non-finite position field")
    return d


def finite(x):
    return type(x) in (float, int) and math.isfinite(x)


def validate_goals(goals):
    if not isinstance(goals, dict):
        raise TypeError("Invalid quest goals")
    for i, goal in goals.items():
        if not i.isdigit() or not isinstance(goal, dict):
            raise ValueError("Invalid quest goal")
        for key in ("required", "count"):
            if key in goal and not finite(goal[key]):
                raise ValueError(f"Invalid goal {key}")
        if "finished" in goal and type(goal["finished"]) is not bool:
            raise ValueError("Invalid goal completion")


def validate_fields(row):
    """A damaged component cannot silently become an empty snapshot."""
    for name in (
        "inventory",
        "completed",
        "equipped",
        "abilities",
        "condition",
        "flights",
        "goals",
        "eligible",
        "items",
        "results",
        "details",
        "destination",
    ):
        if name in row and not isinstance(row[name], dict):
            raise ValueError(f"Invalid {name} table")
    for name in (
        "unit",
        "mob",
        "mobLevel",
        "encounter",
        "start",
        "quest",
        "level",
        "stepIndex",
        "kill",
        "item",
        "weapon",
    ):
        if name in row and type(row[name]) is not int:
            raise ValueError(f"Invalid numeric identifier {name}")
    for field in (
        "speed",
        "health",
        "maxHealth",
        "rage",
        "wx",
        "wy",
        "wz",
        "weaponDps",
        "swing",
        "minDamage",
        "maxDamage",
        "durability",
        "hearth",
    ):
        if field in row and not finite(row[field]):
            raise ValueError(f"Invalid {field} measurement")
    for name in ("inventory", "equipped", "items"):
        if not all(k.isdigit() and type(v) is int and v >= 0 for k, v in row.get(name, {}).items()):
            raise ValueError(f"Invalid {name} entry")
    for name in ("completed", "abilities"):
        if not all(type(i) is int and i > 0 for i in row.get(name, {}).values()):
            raise ValueError(f"Invalid {name} entry")
    for name in ("eligible", "goals", "condition"):
        if not all(isinstance(r, dict) for r in row.get(name, {}).values()):
            raise ValueError(f"Invalid {name} entry")
    for item in row.get("condition", {}).values():
        if not all(finite(item.get(k)) for k in ("current", "max")) or not (
            0 <= item["current"] <= item["max"] and item["max"] > 0
        ):
            raise ValueError("Invalid durability")
    if "goals" in row:
        validate_goals(row["goals"])
    if not all(isinstance(v, str) for v in row.get("flights", {}).values()):
        raise ValueError("Invalid taxi list")
    if row["kind"] == "state":
        for q, r in row.get("active", {}).items():
            if not q.isdigit() or not isinstance(r, dict):
                raise ValueError("Invalid quest record")
            if "deadline" in r and not finite(r["deadline"]):
                raise ValueError("Invalid quest deadline")
            validate_goals(r.get("goals", {}))


def position(d):
    m, x, y = (d.get(k) for k in ("map", "x", "y"))
    if type(m) is int and m > 0 and all(finite(t) and 0 <= t <= 1 for t in (x, y)) and (x or y):
        return [m, x * 100, y * 100]
    return None


def event(row, index, run):
    compact = isinstance(row, str)
    if compact:
        row = movement(row, index)
    if not isinstance(row, dict):
        raise TypeError("Expected event table")
    seq, session, kind, at = (row.get(k) for k in ("seq", "session", "kind", "at"))
    if any(type(v) is not int or v < 1 for v in (session, seq)):
        raise ValueError("Invalid session or sequence")
    if not isinstance(kind, str) or not kind or not finite(at) or at < 0:
        raise ValueError("Missing event type or clock")
    if not isinstance(row.get("route"), str):
        raise TypeError("Missing route version")
    if "step" in row and not isinstance(row["step"], str):
        raise TypeError("Invalid instruction id")
    if kind == "state":
        for name in ("level", "xp", "money", "weapon", "maxXP", "cumulative"):
            v = row.get(name)
            if v is not None and (type(v) is not int or v < 0):
                raise ValueError(f"Invalid state.{name}")
        for name in (
            "inventory",
            "active",
            "completed",
            "equipped",
            "abilities",
            "condition",
            "flights",
        ):
            if name in row and not isinstance(row[name], dict):
                raise ValueError(f"Invalid state.{name}")
    if not compact:
        validate_fields(row)
    return {
        "id": f"{run}:{session}:{seq}",
        "seq": seq,
        "session": session,
        "at": at,
        "kind": kind,
        "step": row.get("step"),
        "route": row["route"],
        "decision": row.get("decision"),
        "group": row.get("group"),
        "pos": None if kind == "step" else position(row),
        "data": {
            k: v
            for k, v in row.items()
            if k not in ("session", "seq", "at", "kind", "route", "step", "decision", "group")
        },
    }


def read_recording(path, experiment=None):
    db = literal(Path(path).read_text(encoding="utf-8-sig"))
    p = db.get("playtest")
    if not isinstance(p, dict) or p.get("schema") != 3:
        raise ValueError("Playtest schema 3 required")
    if not all(isinstance(p.get(k), str) and p[k] for k in ("id", "run", "route")):
        raise ValueError("Missing recording identity")
    if experiment is not None and p["id"] != experiment:
        raise ValueError("Wrong experiment")
    if type(p.get("seq")) is not int or p["seq"] < 1 or not isinstance(p.get("events"), dict):
        raise ValueError("Missing sequence or event table")
    events = []
    warnings = []
    errors = []
    previous = 0
    for k, r in p["events"].items():
        try:
            e = event(r, k, p["run"])
        except (ValueError, TypeError, OverflowError) as ex:
            errors.append(f"Rejected event {k}: {ex}")
            continue
        if e["seq"] < previous:
            warnings.append(f"Out of order event {e['id']}. Sorted by sequence.")
        previous = e["seq"]
        if e["seq"] > p["seq"]:
            errors.append(f"Event {e['id']} exceeds saved high-water mark")
        if e["kind"] == "position" and e["pos"] is None:
            warnings.append(f"Unavailable or invalid position at {e['id']}")
        events.append(e)
    if not events:
        raise ValueError("No usable playtest events")
    if max(e["seq"] for e in events) != p["seq"]:
        errors.append("Missing tail at recording high-water mark")
    return merge_recordings(
        [
            dict(
                experiment=p["id"],
                events=events,
                warnings=warnings,
                errors=errors,
                **{
                    k: p.get(k)
                    for k in (
                        "schema",
                        "run",
                        "seq",
                        "session",
                        "route",
                        "key",
                        "status",
                        "checkpoints",
                        "synthetic",
                        "archivedThrough",
                        "archives",
                        "samples",
                        "missingPosition",
                        "clockErrors",
                        "clockResets",
                        "faults",
                        "lastFault",
                        "peakKiB",
                        "finish",
                    )
                },
            )
        ]
    )


def merge_recordings(recordings):
    """Union globally sequenced events. A divergent rollback is not another trial."""
    rows = list(recordings)
    if not rows or len({(r["experiment"], r["run"], r["schema"]) for r in rows}) != 1:
        raise ValueError("Expected a single experiment, run and schema")
    newest = max(rows, key=lambda r: (r["seq"], len(r["events"])))
    by_seq = {}
    warnings = []
    errors = []
    for r in rows:
        warnings.extend(
            x for x in r.get("warnings", []) if not x.startswith(("Clock:", "Sequence:"))
        )
        errors.extend(r.get("errors", []))
        for raw in r["events"]:
            e = {
                k: v for k, v in raw.items() if k not in ("active", "t", "break", "paused", "wall")
            }
            if e["seq"] in by_seq:
                if e != by_seq[e["seq"]]:
                    raise ValueError(f"Conflicting observations at sequence {e['seq']}")
                if len(rows) == 1:
                    warnings.append(f"Duplicate event {e['id']} ignored")
            else:
                by_seq[e["seq"]] = e
    events = [by_seq[k] for k in sorted(by_seq)]
    if not events:
        raise ValueError("No usable events")
    real = active = 0.0
    last = None
    anchor = None
    paused = False
    high = None
    for e in events:
        gap = e["seq"] != (last["seq"] + 1 if last else 1)
        if gap:
            warnings.append(f"Sequence: missing observations before {e['id']}")
        changed = last and e["session"] != last["session"]
        if changed:
            anchor = None
        if e["kind"] == "session" and finite(e["data"].get("server")):
            anchor = e["data"]["server"] - e["at"]
        wall = e["at"] + anchor if anchor is not None else None
        dt = 0.0
        if last:
            dt = e["at"] - high
            if changed:
                if e["session"] < last["session"]:
                    errors.append(f"Session reversed at {e['id']}")
                if wall is not None and last["wall"] is not None:
                    approx = wall - last["wall"]
                    # Honor the precise monotonic clock across reloads only
                    # when the wall anchors agree within their resolution.
                    if abs(approx - dt) > 1.5 or dt < 0:
                        dt = approx
                else:
                    warnings.append(f"Clock: missing wall anchor at {e['id']}")
                    dt = 0.0
            if dt < 0:
                warnings.append(f"Clock: reversed timestamp at {e['id']}, interval censored")
                dt = 0.0
                gap = True
            real += dt
            if not paused:
                active += dt
        high = e["at"] if changed or high is None else max(e["at"], high)
        e.update(t=real, active=active, wall=wall, paused=paused)
        e["break"] = bool(gap or changed)
        if e["kind"] == "pause":
            paused = True
        if e["kind"] == "resume":
            paused = False
        last = e
    return newest | {
        "events": events,
        "warnings": list(dict.fromkeys(warnings)),
        "errors": list(dict.fromkeys(errors)),
        "elapsed": real,
        "seconds": active,
    }
