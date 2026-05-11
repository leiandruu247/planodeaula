"""Leitor da divisão programática (DOCX).

A divisão lista, por disciplina, os tópicos a serem cobertos a cada data.
Formato livre: este parser captura blocos por disciplina e, dentro de cada,
linhas com datas no padrão DD/MM (com ou sem ano).

Resultado: lista de Entrada com (disciplina, data, descricao).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import docx


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return s.lower().strip()


DATA_RE = re.compile(
    r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b"
)
# Disciplinas conhecidas — usadas como cabeçalhos de seção
DISCIPLINAS_CANONICAS = {
    "português": "Português",
    "portugues": "Português",
    "matemática": "Matemática",
    "matematica": "Matemática",
    "ciências": "Ciências",
    "ciencias": "Ciências",
    "história": "História",
    "historia": "História",
    "geografia": "Geografia",
    "formação cristã": "Formação Cristã",
    "formacao crista": "Formação Cristã",
    "ed. física": "Ed. Física",
    "ed fisica": "Ed. Física",
    "educação física": "Ed. Física",
    "música": "Música",
    "musica": "Música",
    "artes": "Artes",
    "inglês": "Inglês",
    "ingles": "Inglês",
    "biblioteca": "Biblioteca",
    "gramática 1": "Português",
    "gramatica 1": "Português",
    "gramática 2": "Português",
    "gramatica 2": "Português",
}


@dataclass(frozen=True)
class Entrada:
    disciplina: str       # canônico
    data: date
    descricao: str        # texto completo da linha


@dataclass
class Divisao:
    entradas: list[Entrada]
    ano_default: int

    def por_disciplina_e_data(self, disciplina: str, dia: date) -> list[Entrada]:
        d = _norm(disciplina)
        return [
            e for e in self.entradas
            if d in _norm(e.disciplina) and e.data == dia
        ]

    def por_disciplina(self, disciplina: str) -> list[Entrada]:
        d = _norm(disciplina)
        return [e for e in self.entradas if d in _norm(e.disciplina)]


def _canon_disciplina(linha: str) -> str | None:
    s = _norm(linha.rstrip(":"))
    if not s:
        return None
    candidatos_norm = {_norm(k): v for k, v in DISCIPLINAS_CANONICAS.items()}
    if s in candidatos_norm:
        return candidatos_norm[s]
    # Caso comece com "Gramática 1 — ..." etc., e linha curta o suficiente.
    if len(s) < 60:
        for key, canon in candidatos_norm.items():
            if s.startswith(key):
                return canon
    return None


def parse_divisao(path: Path, ano_default: int) -> Divisao:
    d = docx.Document(path)
    disciplina_atual: str | None = None
    entradas: list[Entrada] = []

    paragrafos = [p.text for p in d.paragraphs if p.text.strip()]
    # Inclui também o texto das células de tabela, se houver
    for t in d.tables:
        for row in t.rows:
            for cell in row.cells:
                for p in cell.paragraphs:
                    if p.text.strip():
                        paragrafos.append(p.text)

    for raw in paragrafos:
        linha = raw.strip()
        canon = _canon_disciplina(linha)
        if canon and not DATA_RE.search(linha):
            disciplina_atual = canon
            continue

        if not disciplina_atual:
            continue

        datas: list[date] = []
        for m in DATA_RE.finditer(linha):
            dia, mes, ano = m.group(1), m.group(2), m.group(3)
            try:
                ano_i = int(ano) if ano else ano_default
                if ano_i < 100:
                    ano_i += 2000
                d_obj = date(ano_i, int(mes), int(dia))
            except ValueError:
                continue
            datas.append(d_obj)
        for d_obj in datas:
            entradas.append(
                Entrada(disciplina=disciplina_atual, data=d_obj, descricao=linha)
            )

    return Divisao(entradas=entradas, ano_default=ano_default)
