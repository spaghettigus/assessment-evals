"""Records model calls once and replays them in tests at no cost.

A replay fails when the pipeline would now send a different request, which is how a prompt
change that nobody intended is caught. See `spec/harness.md`, section `replay`.
"""

from __future__ import annotations

import copy
import difflib
import json
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from enum import StrEnum

type Json = bool | int | float | str | list[Json] | dict[str, Json] | None
type JsonObject = dict[str, Json]
# A model takes a request and returns a response. A call also carries the label of the turn.
type Model = Callable[[JsonObject], JsonObject]
type Call = Callable[[str, JsonObject], JsonObject]

_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}(:?\d{2})?)?")
_PLACEHOLDER = re.compile(r"<(uuid|time|seed|epoch_ms|bytes):(\d+)>")
_EPOCH_MS = 10**12


def normalise(payload: Json) -> Json:
    """A copy with volatile values replaced by `<kind:N>`, numbered per kind in depth-first order.

    The list of kinds is short on purpose: every value forgiven here is a value whose change
    the replay can no longer see.
    """
    # A placeholder already in the payload keeps its number, and no other value is given it.
    taken = {(m[1], int(m[2])) for m in map(_PLACEHOLDER.fullmatch, _strings(payload)) if m}
    next_number: dict[str, int] = {}
    names: dict[tuple[str, str | int], str] = {}

    def placeholder(kind: str, value: str | int) -> str:
        if (kind, value) not in names:
            number = next_number.get(kind, 0)
            while (kind, number) in taken:
                number += 1
            names[kind, value] = f"<{kind}:{number}>"
            next_number[kind] = number + 1
        return names[kind, value]

    def walk(value: Json, key: str | None, has_mime_type: bool) -> Json:
        if isinstance(value, bool) or value is None or isinstance(value, float):
            return value
        if isinstance(value, int):
            if key == "seed":
                return placeholder("seed", value)
            return placeholder("epoch_ms", value) if value >= _EPOCH_MS else value
        if isinstance(value, str):
            # A placeholder is left as it is, so that normalising twice gives the same text as
            # normalising once.
            if _PLACEHOLDER.fullmatch(value):
                return value
            if _UUID.fullmatch(value):
                return placeholder("uuid", value)
            if _TIME.fullmatch(value):
                return placeholder("time", value)
            if key == "data" and has_mime_type:
                return placeholder("bytes", value)
            return value
        if isinstance(value, list):
            return [walk(item, None, False) for item in value]
        if isinstance(value, dict):
            mime = "mime_type" in value
            return {k: walk(v, k, mime) for k, v in value.items()}
        raise TypeError(f"{type(value).__name__} is not a JSON value")

    return walk(payload, None, False)


def _strings(value: Json) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)


def _placeholder_kind(text: str) -> str | None:
    found = _PLACEHOLDER.fullmatch(text)
    return found[1] if found else None


@dataclass(frozen=True, slots=True)
class Turn:
    label: str
    request: JsonObject
    response: JsonObject


@dataclass(frozen=True, slots=True)
class Fixture:
    turns: tuple[Turn, ...]

    def to_json(self) -> JsonObject:
        return {
            "turns": [
                {"label": t.label, "request": t.request, "response": t.response} for t in self.turns
            ]
        }

    @staticmethod
    def from_json(data: JsonObject) -> Fixture:
        turns = data.get("turns")
        if not isinstance(turns, list):
            raise ValueError("a fixture needs a list under 'turns'")
        parsed: list[Turn] = []
        for turn in turns:
            if not isinstance(turn, dict):
                raise ValueError("a turn must be an object")
            label, request, response = turn.get("label"), turn.get("request"), turn.get("response")
            if not (
                isinstance(label, str) and isinstance(request, dict) and isinstance(response, dict)
            ):
                raise ValueError("a turn needs a label, a request object and a response object")
            parsed.append(Turn(label, request, response))
        return Fixture(tuple(parsed))


class Recorder:
    """Wraps a model, takes a label with each call and collects the turns."""

    def __init__(self, model: Model) -> None:
        self._model = model
        self._turns: list[Turn] = []

    def __call__(self, label: str, request: JsonObject) -> JsonObject:
        sent = copy.deepcopy(request)
        response = self._model(request)
        self._turns.append(Turn(label, sent, copy.deepcopy(response)))
        return response

    @property
    def fixture(self) -> Fixture:
        return Fixture(tuple(self._turns))


class Mode(StrEnum):
    EXACT = "exact"
    STRUCTURAL = "structural"


class FixtureMismatch(Exception):
    def __init__(self, label: str, diff: str) -> None:
        super().__init__(f"the request for {label!r} differs from the recorded one:\n{diff}")
        self.label = label
        self.diff = diff


class UnknownLabel(Exception):
    def __init__(self, label: str, known: list[str]) -> None:
        super().__init__(f"no turn is labelled {label!r}; the labels are {known}")
        self.label = label
        self.known = known


class FixtureExhausted(Exception):
    def __init__(self, label: str, turns: int) -> None:
        super().__init__(f"all {turns} turns labelled {label!r} have been served")
        self.label = label


class Replayer:
    """Serves recorded responses. `mode` has no default, so a test states its strictness."""

    def __init__(self, fixture: Fixture, mode: Mode) -> None:
        self._mode = Mode(mode)
        self._queues: dict[str, list[Turn]] = {}
        for turn in fixture.turns:
            self._queues.setdefault(turn.label, []).append(turn)
        self._served: dict[str, int] = {}

    def __call__(self, label: str, request: JsonObject) -> JsonObject:
        queue = self._queues.get(label)
        if queue is None:
            raise UnknownLabel(label, list(self._queues))
        index = self._served.get(label, 0)
        if index >= len(queue):
            raise FixtureExhausted(label, len(queue))
        turn = queue[index]
        recorded, actual = normalise(turn.request), normalise(request)
        if not _matches(recorded, actual, self._mode):
            raise FixtureMismatch(label, _diff(recorded, actual))
        # A mismatch does not use up the turn, so a test can try again after fixing the request.
        self._served[label] = index + 1
        return copy.deepcopy(turn.response)


def _matches(recorded: Json, actual: Json, mode: Mode) -> bool:
    if mode is Mode.EXACT:
        # Canonical text, because `1 == 1.0 == True` in Python and an exact replay tells them apart.
        return _canonical(recorded) == _canonical(actual)
    return _same_shape(recorded, actual)


def _same_shape(recorded: Json, actual: Json) -> bool:
    if _kind(recorded) != _kind(actual):
        return False
    if isinstance(recorded, dict) and isinstance(actual, dict):
        return recorded.keys() == actual.keys() and all(
            _same_shape(v, actual[k]) for k, v in recorded.items()
        )
    if isinstance(recorded, list) and isinstance(actual, list):
        return len(recorded) == len(actual) and all(
            _same_shape(r, a) for r, a in zip(recorded, actual, strict=True)
        )
    if isinstance(recorded, str) and isinstance(actual, str):
        # Strings may differ, but a placeholder stands for a value of one kind and matches only
        # a placeholder of that kind. Otherwise a seed replaced by words would pass.
        return _placeholder_kind(recorded) == _placeholder_kind(actual)
    # Numbers, booleans and nulls may not differ.
    return recorded == actual


def _kind(value: Json) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    return {int: "number", float: "number", str: "string", list: "array", dict: "object"}[
        type(value)
    ]


def _canonical(value: Json) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def _diff(recorded: Json, actual: Json) -> str:
    def pretty(value: Json) -> list[str]:
        return json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False).splitlines()

    return "\n".join(
        difflib.unified_diff(pretty(recorded), pretty(actual), "recorded", "actual", lineterm="")
    )
