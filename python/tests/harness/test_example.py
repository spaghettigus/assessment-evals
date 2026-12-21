"""The end-to-end example: its checked-in report, and the replay of its recorded calls."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

from ed_eval.harness import (
    Fixture,
    FixtureMismatch,
    JsonObject,
    Mode,
    Replayer,
    Run,
    Status,
    verdict,
)

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


def load_example() -> ModuleType:
    spec = importlib.util.spec_from_file_location("quiz_pipeline", EXAMPLES / "quiz_pipeline.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # A dataclass looks its own module up by name, so the module is registered before it runs.
    sys.modules["quiz_pipeline"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def example() -> ModuleType:
    return load_example()


@pytest.fixture(scope="module")
def recorded(example: ModuleType) -> tuple[Run, Fixture]:
    run, fixture = example.record_candidate()
    return run, fixture


def test_running_the_example_prints_exactly_the_checked_in_report() -> None:
    result = subprocess.run(
        [sys.executable, str(EXAMPLES / "quiz_pipeline.py")],
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout == (EXAMPLES / "report.md").read_text()
    assert result.stderr == ""


def test_the_report_is_the_same_on_every_run(example: ModuleType) -> None:
    assert example.build_report() == example.build_report()


def test_the_passage_is_about_120_words(example: ModuleType) -> None:
    assert 100 <= len(example.PASSAGE.split()) <= 140


def test_the_candidate_run_is_not_a_gate_because_a_repeat_was_inconclusive(
    recorded: tuple[Run, Fixture],
) -> None:
    run, _ = recorded
    result = verdict(run.scenarios, run.attempts)
    assert result.status is Status.NOT_A_GATE
    assert any("inconclusive" in reason for reason in result.reasons)


def test_one_scenario_failed_as_environment_and_passed_on_the_retry(
    recorded: tuple[Run, Fixture],
) -> None:
    run, _ = recorded
    first = next(
        a for a in run.attempts if a.scenario == "fraction_sum" and a.repeat == 7 and a.number == 1
    )
    second = next(
        a for a in run.attempts if a.scenario == "fraction_sum" and a.repeat == 7 and a.number == 2
    )
    assert first.failure is not None
    assert first.failure.value == "environment"
    assert second.failure is None


def test_the_report_has_every_section_the_brief_names() -> None:
    text = (EXAMPLES / "report.md").read_text()
    for heading in (
        "## Verdict",
        "## Scenarios",
        "## Soft checks",
        "## Failures by class",
        "## Elapsed time",
        "## Pairwise comparison",
        "## Grader agreement",
        "## Final grades",
    ):
        assert heading in text
    assert "Against baseline" in text
    assert "skipped" in text.split("## Soft checks")[1].split("##")[0].lower()


def test_the_recorded_calls_replay_in_exact_mode_and_give_the_same_report(
    example: ModuleType, recorded: tuple[Run, Fixture]
) -> None:
    run, fixture = recorded
    replayed = example.run_arm(example.CANDIDATE, Replayer(fixture, Mode.EXACT))
    assert replayed == run


def test_the_recording_survives_a_round_trip_through_json(
    example: ModuleType, recorded: tuple[Run, Fixture]
) -> None:
    run, fixture = recorded
    reloaded = Fixture.from_json(fixture.to_json())
    assert example.run_arm(example.CANDIDATE, Replayer(reloaded, Mode.EXACT)) == run


def test_changing_one_word_of_a_request_is_a_mismatch(recorded: tuple[Run, Fixture]) -> None:
    _, fixture = recorded
    turn = fixture.turns[0]
    changed: JsonObject = {**turn.request}
    instruction = changed["instruction"]
    assert isinstance(instruction, str)
    changed["instruction"] = instruction.replace("Write", "Compose", 1)
    assert changed != turn.request
    with pytest.raises(FixtureMismatch) as caught:
        Replayer(fixture, Mode.EXACT)(turn.label, changed)
    assert "Compose" in caught.value.diff
    assert "Write" in caught.value.diff


def test_a_new_request_id_and_seed_are_forgiven(recorded: tuple[Run, Fixture]) -> None:
    _, fixture = recorded
    turn = fixture.turns[0]
    changed: JsonObject = {
        **turn.request,
        "request_id": "00000000-0000-4000-8000-000000000000",
        "seed": 7,
    }
    assert Replayer(fixture, Mode.EXACT)(turn.label, changed) == turn.response


def test_the_pipeline_changing_its_prompt_is_caught_when_the_whole_run_is_replayed(
    example: ModuleType, recorded: tuple[Run, Fixture]
) -> None:
    _, fixture = recorded
    edited = Fixture(
        tuple(
            type(t)(
                t.label,
                {**t.request, "instruction": str(t.request["instruction"]) + " Be brief."},
                t.response,
            )
            if i == 0
            else t
            for i, t in enumerate(fixture.turns)
        )
    )
    run = example.run_arm(example.CANDIDATE, Replayer(edited, Mode.EXACT))
    # The mismatch is raised inside a scenario, so it is a failed repeat and not a crash.
    assert any(a.failure is not None and "FixtureMismatch" in a.detail for a in run.attempts)
