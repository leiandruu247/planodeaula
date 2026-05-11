"""Wrapper fino sobre a Anthropic SDK com prompt caching no system prompt."""
from __future__ import annotations

import json
import os
import re
from typing import Any

from anthropic import Anthropic

from .prompt import SYSTEM_PROMPT


DEFAULT_MODEL = os.environ.get("PLANO_MODEL", "claude-sonnet-4-6")


def _client() -> Anthropic:
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise RuntimeError(
            "ANTHROPIC_API_KEY não definido. Cole sua chave em .env "
            "ou exporte a variável de ambiente."
        )
    return Anthropic(api_key=key)


def gerar_aulas(user_prompt: str, model: str | None = None) -> dict[str, Any]:
    """Envia o prompt-usuário e devolve o JSON parseado.

    O `system` prompt é marcado para prompt caching — ele é idêntico em
    todas as chamadas dentro da mesma sessão, o que reduz custo e latência.
    """
    client = _client()
    resp = client.messages.create(
        model=model or DEFAULT_MODEL,
        max_tokens=8192,
        system=[
            {
                "type": "text",
                "text": SYSTEM_PROMPT,
                "cache_control": {"type": "ephemeral"},
            }
        ],
        messages=[{"role": "user", "content": user_prompt}],
    )
    text = "".join(block.text for block in resp.content if block.type == "text").strip()
    return _parse_json_strict(text)


def _parse_json_strict(text: str) -> dict[str, Any]:
    """Aceita JSON puro ou JSON embrulhado em ```json ... ```."""
    s = text.strip()
    # Remove fences eventuais
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", s, re.DOTALL)
    if m:
        s = m.group(1)
    # Última tentativa: pega de '{' até o último '}'
    if not s.startswith("{"):
        a = s.find("{")
        b = s.rfind("}")
        if a >= 0 and b > a:
            s = s[a : b + 1]
    return json.loads(s)
