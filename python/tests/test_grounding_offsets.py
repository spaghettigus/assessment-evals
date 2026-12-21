"""Ordinary tests for grounding behaviour the vectors cannot express well."""

from __future__ import annotations

import pytest

from ed_eval import grounding


def test_resolved_slice_is_the_original_text_at_the_offsets() -> None:
    source = "\U0001f9ea Note \u2014 \u201cheat rises\u201d in air."
    resolution = grounding.resolve(source, [grounding.Target('"heat rises"')])
    (anchor,) = resolution.anchors
    assert source[anchor.start : anchor.end] == anchor.text
    assert anchor.matched_folded


def test_deleted_character_does_not_split_a_whitespace_run() -> None:
    found = grounding.verify("one \u200b two", "one two")
    assert found is not None
    assert (found.first.start, found.first.end) == (0, 9)


def test_source_with_an_unpaired_surrogate_is_a_caller_error() -> None:
    with pytest.raises(ValueError):
        grounding.resolve("a\ud800", [])


def test_hash_changes_with_the_source() -> None:
    first = grounding.resolve("abc", [])
    second = grounding.resolve("abd", [])
    assert first.content_hash != second.content_hash


def test_unpaired_surrogate_in_source_or_quote_is_a_caller_error_in_verify() -> None:
    with pytest.raises(ValueError):
        grounding.verify("x\udc00 word", "word")
    with pytest.raises(ValueError):
        grounding.verify("word", "wo\ud800rd")
