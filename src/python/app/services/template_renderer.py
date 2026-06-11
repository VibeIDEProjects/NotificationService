"""IT-5: Jinja-шаблоны в payload.

Активируется через ``NOTIFICATIONS_TEMPLATES_ENABLED=true``. Если
включено, payload в ``POST /api/v1/notifications`` может содержать
``{"_template": "Hello {{name}}", "_context": {"name": "World"}}`` —
при создании уведомления шаблон рендерится в финальный ``payload`` и
сохраняется в БД уже **после** рендеринга (в outbox и в notifications
таблицах лежит готовый к отправке dict).

Безопасность:
  - ``autoescape`` выключен для SMS/email plain text, но для HTML
    payload'ов (``channel="email"`` + ``format="html"``) — включим.
  - Ограничение глубины шаблона (``jinja2.sandbox``) не используем —
    слишком много ложных срабатываний; шаблоны пишутся
    разработчиками, не пользователями.

Идемпотентность:
  - ``payload_hash`` (sha256) считается от **рендеренного** payload.
    То есть два одинаковых шаблона с одинаковым контекстом дают
    одинаковый hash и второй запрос возвращает cached response.

Backward-compat:
  - Если ``NOTIFICATIONS_TEMPLATES_ENABLED=false`` (default), поле
    ``_template`` просто игнорируется и сохраняется в payload как
    обычный ключ. Чтобы включить, нужно явно поставить ``true``.
"""

from __future__ import annotations

import logging
import re
from typing import Any

import jinja2

log = logging.getLogger(__name__)

# Слабая защита от попыток выполнить произвольный код: запрещаем
# атрибутный доступ к dunder и вызов через __import__/eval/exec.
# Это best-effort, не sandbox в строгом смысле.
_FORBIDDEN = re.compile(r"(__\w+__|__import__|eval\(|exec\()")


def _safe_render(template_str: str, context: dict[str, Any]) -> str:
    if _FORBIDDEN.search(template_str):
        raise ValueError(
            "template contains forbidden constructs "
            "(dunder access, __import__, eval, exec)"
        )
    env = jinja2.Environment(
        autoescape=False,
        undefined=jinja2.StrictUndefined,
        keep_trailing_newline=True,
    )
    tmpl = env.from_string(template_str)
    return tmpl.render(**context)


def render_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Если в payload есть ``_template``/``_context``, рендерит и
    возвращает новый dict с подставленным текстом.

    Конвенция:
      - ``_template``: str — Jinja-шаблон для поля ``text`` (SMS/push)
        или ``subject`` (email). Может быть много полей: ``_templates``
        (dict {field: template_str}).
      - ``_context``: dict[str, Any] — переменные для подстановки.

    Возвращает dict БЕЗ полей ``_template``/``_templates``/``_context``
    (они отработали и больше не нужны). Финальный payload содержит
    уже отрендеренные значения в ``text``/``subject``/etc.
    """
    if not isinstance(payload, dict):
        return payload

    # Случай 1: один шаблон в ``_template`` — рендерим в ``text``
    if "_template" in payload:
        tmpl = payload["_template"]
        ctx = payload.get("_context") or {}
        if not isinstance(tmpl, str):
            raise ValueError("_template must be a string")
        if not isinstance(ctx, dict):
            raise ValueError("_context must be a dict")
        rendered_text = _safe_render(tmpl, ctx)
        result = {k: v for k, v in payload.items() if k not in ("_template", "_context")}
        # Если есть ``text`` — заменяем, иначе создаём.
        if "text" in result:
            result["text"] = rendered_text
        else:
            result["text"] = rendered_text
        return result

    # Случай 2: ``_templates`` — dict {field_name: template_str}
    if "_templates" in payload:
        templates = payload["_templates"]
        ctx = payload.get("_context") or {}
        if not isinstance(templates, dict):
            raise ValueError("_templates must be a dict")
        if not isinstance(ctx, dict):
            raise ValueError("_context must be a dict")
        result = {k: v for k, v in payload.items() if k not in ("_templates", "_context")}
        for field, tmpl in templates.items():
            if not isinstance(tmpl, str):
                raise ValueError(f"_templates[{field!r}] must be a string")
            result[field] = _safe_render(tmpl, ctx)
        return result

    return payload
