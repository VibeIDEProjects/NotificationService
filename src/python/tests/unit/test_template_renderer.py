"""Smoke-tests for IT-5 template_renderer."""

from __future__ import annotations

import pytest

from app.services.template_renderer import render_payload


def test_single_template_renders_to_text() -> None:
    result = render_payload(
        {"_template": "Hello {{name}}", "_context": {"name": "World"}}
    )
    assert result == {"text": "Hello World"}


def test_multi_template_renders_to_fields() -> None:
    result = render_payload(
        {
            "_templates": {
                "subject": "Hi {{n}}",
                "text": "Body {{n}}",
            },
            "_context": {"n": "X"},
        }
    )
    assert result == {"subject": "Hi X", "text": "Body X"}


def test_passthrough_when_no_template() -> None:
    payload = {"text": "plain", "extra": 1}
    assert render_payload(payload) == payload


def test_existing_text_is_replaced() -> None:
    # Если в payload уже есть ``text`` и задан _template, ``text``
    # заменяется на отрендеренный шаблон.
    result = render_payload(
        {
            "_template": "{{code}}",
            "_context": {"code": "1234"},
            "text": "old",
        }
    )
    assert result == {"text": "1234"}


def test_forbidden_dunder_raises() -> None:
    with pytest.raises(ValueError, match="forbidden constructs"):
        render_payload(
            {"_template": "{{x.__class__}}", "_context": {}}
        )


def test_forbidden_import_raises() -> None:
    with pytest.raises(ValueError, match="forbidden constructs"):
        render_payload(
            {"_template": "{{__import__('os').system('rm -rf /')}}", "_context": {}}
        )


def test_strict_undefined_raises_on_missing_key() -> None:
    # StrictUndefined: неопределённая переменная -> UndefinedError
    from jinja2 import UndefinedError
    with pytest.raises(UndefinedError):
        render_payload(
            {"_template": "Hello {{missing}}", "_context": {}}
        )


def test_invalid_template_type_raises() -> None:
    with pytest.raises(ValueError, match="_template must be a string"):
        render_payload({"_template": 123, "_context": {}})


def test_invalid_context_type_raises() -> None:
    with pytest.raises(ValueError, match="_context must be a dict"):
        render_payload({"_template": "x", "_context": "not-a-dict"})
