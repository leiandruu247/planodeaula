"""Leitor do cronograma semanal.

Aceita PDF (texto ou escaneado) e extrai uma grade {dia_semana: [(hora_ini,
hora_fim, disciplina)]}. Disciplina "Acolhimento e Oração", "Intervalo" e
"ORAÇÃO FINAL" são preservadas como blocos especiais.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import fitz

DIAS = ["SEGUNDA", "TERÇA", "QUARTA", "QUINTA", "SEXTA"]
DIAS_LOWER = ["segunda", "terça", "quarta", "quinta", "sexta"]
HORARIO_RE = re.compile(r"^(\d{2}):(\d{2})\s*[-–]\s*(\d{2}):(\d{2})$")


@dataclass(frozen=True)
class Aula:
    dia_semana: str  # "segunda"..."sexta"
    hora_ini: str    # "08:00"
    hora_fim: str    # "08:45"
    disciplina: str  # "Ciências"

    @property
    def horario_fmt(self) -> str:
        return f"{self.hora_ini}h às {self.hora_fim}h"


@dataclass
class Cronograma:
    aulas: list[Aula]

    def aulas_no_dia(self, dia_semana: str) -> list[Aula]:
        return [a for a in self.aulas if a.dia_semana == dia_semana.lower()]

    def aulas_da_disciplina(self, disciplina: str) -> list[Aula]:
        d = disciplina.lower().strip()
        return [a for a in self.aulas if d in a.disciplina.lower()]


def _extract_text(path: Path) -> str:
    doc = fitz.open(path)
    parts = [p.get_text() for p in doc]
    doc.close()
    return "\n".join(parts)


SPECIAL_KEYWORDS = ("ACOLHIMENTO", "INTERVALO", "ORAÇÃO FINAL", "ORACAO FINAL")
HEADER_TOKENS = {"HORÁRIO", "HORARIO"}
DAY_HEADER_TOKENS = {"SEGUNDA", "TERÇA", "TERCA", "QUARTA", "QUINTA", "SEXTA"}
FOOTER_TOKENS = ("FUNDAMENTAL", "ANO")  # ignora rodapés tipo "FUNDAMENTAL I - 4º ANO"


def _is_horario(ln: str) -> tuple[str, str] | None:
    m = HORARIO_RE.match(ln.replace(" ", ""))
    if not m:
        return None
    return f"{m.group(1)}:{m.group(2)}", f"{m.group(3)}:{m.group(4)}"


def _is_special(ln: str) -> bool:
    u = ln.upper()
    return any(kw in u for kw in SPECIAL_KEYWORDS)


def parse_cronograma(path: Path) -> Cronograma:
    """Parse de cronograma em formato tabela.

    Cabeçalho: "HORÁRIO" + dias da semana.
    Para cada linha: <horário> seguido por OU 1 célula especial (acolhimento,
    intervalo, oração final) OU 5 disciplinas (uma por dia).
    """
    text = _extract_text(path)
    raw_lines = [ln.strip() for ln in text.splitlines() if ln.strip()]

    # Filtra cabeçalho/rodapé do cronograma — mantemos só conteúdo de células.
    tokens: list[str] = []
    for ln in raw_lines:
        if ln.upper() in HEADER_TOKENS or ln.upper() in DAY_HEADER_TOKENS:
            continue
        # ignora rodapés do tipo "FUNDAMENTAL I - 4º ANO"
        if all(t in ln.upper() for t in FOOTER_TOKENS):
            continue
        tokens.append(ln)

    aulas: list[Aula] = []
    i = 0
    while i < len(tokens):
        h = _is_horario(tokens[i])
        if not h:
            i += 1
            continue
        h_ini, h_fim = h
        i += 1
        # Próximo token: ou especial (1 célula), ou primeira de 5 colunas-dia.
        if i < len(tokens) and _is_special(tokens[i]):
            label = tokens[i].strip()
            for d in DIAS_LOWER:
                aulas.append(Aula(d, h_ini, h_fim, label))
            i += 1
            continue
        # Lê até 5 disciplinas, parando antes do próximo horário/especial.
        for d in DIAS_LOWER:
            if i >= len(tokens):
                break
            if _is_horario(tokens[i]) or _is_special(tokens[i]):
                break
            disc = tokens[i].strip()
            i += 1
            if disc:
                aulas.append(Aula(d, h_ini, h_fim, disc))

    if not aulas:
        raise ValueError(f"Nenhuma aula extraída do cronograma {path}.")
    return Cronograma(aulas=aulas)


def descrever_cronograma(c: Cronograma) -> str:
    out: list[str] = []
    for d in DIAS_LOWER:
        out.append(f"\n[{d.capitalize()}]")
        for a in c.aulas_no_dia(d):
            out.append(f"  {a.hora_ini}–{a.hora_fim}  {a.disciplina}")
    return "\n".join(out)
