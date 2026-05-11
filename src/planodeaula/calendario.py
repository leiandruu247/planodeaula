"""Resolução de períodos: semana / mês / bimestre / semestre / ano / intervalo."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from dateutil import parser as dtparser

from .config import CONTEXTO


DIAS_SEMANA_PT = {
    0: "segunda",
    1: "terça",
    2: "quarta",
    3: "quinta",
    4: "sexta",
}

MESES_PT = [
    "janeiro", "fevereiro", "março", "abril", "maio", "junho",
    "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
]

DIAS_PT_LONGO = {
    0: "Segunda",
    1: "Terça",
    2: "Quarta",
    3: "Quinta",
    4: "Sexta",
}

DIAS_PT_MAIUSCULO = {
    0: "SEGUNDA-FEIRA",
    1: "TERÇA-FEIRA",
    2: "QUARTA-FEIRA",
    3: "QUINTA-FEIRA",
    4: "SEXTA-FEIRA",
}


@dataclass(frozen=True)
class Periodo:
    inicio: date
    fim: date
    descricao: str  # para nome do arquivo e log

    def dias_uteis(self) -> list[date]:
        d = self.inicio
        out = []
        while d <= self.fim:
            if d.weekday() < 5:
                out.append(d)
            d += timedelta(days=1)
        return out


def semana_de(d: date) -> tuple[date, date]:
    seg = d - timedelta(days=d.weekday())
    sex = seg + timedelta(days=4)
    return seg, sex


def dia_extenso(d: date) -> str:
    """'Segunda, 04 de maio'"""
    return f"{DIAS_PT_LONGO[d.weekday()]}, {d.day:02d} de {MESES_PT[d.month - 1]}"


def semana_label(d: date) -> str:
    """'SEGUNDA-FEIRA (04 DE MAIO) A SEXTA-FEIRA (08 DE MAIO DE 2026).'"""
    seg, sex = semana_de(d)
    return (
        f"{DIAS_PT_MAIUSCULO[0]} ({seg.day:02d} DE {MESES_PT[seg.month - 1].upper()}) A "
        f"{DIAS_PT_MAIUSCULO[4]} ({sex.day:02d} DE {MESES_PT[sex.month - 1].upper()} DE {sex.year})."
    )


def numero_semana_letiva(d: date, ancora: date | None = None) -> int:
    """Calcula o nº da semana letiva (segunda a sexta) desde a âncora.
    Se sem âncora, usa o início do 1º bimestre.
    """
    if ancora is None:
        ancora = dtparser.parse(CONTEXTO.bimestres[1][0]).date()
    seg_atual, _ = semana_de(d)
    seg_ancora, _ = semana_de(ancora)
    delta_dias = (seg_atual - seg_ancora).days
    return delta_dias // 7 + 1


def parse_periodo(
    semana: str | None = None,
    de: str | None = None,
    ate: str | None = None,
    mes: str | None = None,
    bimestre: int | None = None,
    semestre: int | None = None,
    ano: int | None = None,
    hoje: date | None = None,
) -> Periodo:
    hoje = hoje or date.today()

    if semana:
        if semana == "atual":
            seg, sex = semana_de(hoje)
        else:
            d = dtparser.parse(semana, dayfirst=True).date()
            seg, sex = semana_de(d)
        return Periodo(seg, sex, f"semana_{seg.isoformat()}")

    if de and ate:
        d1 = dtparser.parse(de).date()
        d2 = dtparser.parse(ate).date()
        return Periodo(d1, d2, f"{d1.isoformat()}_a_{d2.isoformat()}")

    if mes:
        ano_m, m = mes.split("-")
        ano_i, m_i = int(ano_m), int(m)
        ini = date(ano_i, m_i, 1)
        if m_i == 12:
            fim = date(ano_i + 1, 1, 1) - timedelta(days=1)
        else:
            fim = date(ano_i, m_i + 1, 1) - timedelta(days=1)
        return Periodo(ini, fim, f"mes_{mes}")

    if bimestre:
        ini_s, fim_s = CONTEXTO.bimestres[bimestre]
        return Periodo(
            dtparser.parse(ini_s).date(),
            dtparser.parse(fim_s).date(),
            f"bimestre_{bimestre}",
        )

    if semestre:
        if semestre == 1:
            ini = dtparser.parse(CONTEXTO.bimestres[1][0]).date()
            fim = dtparser.parse(CONTEXTO.bimestres[2][1]).date()
        else:
            ini = dtparser.parse(CONTEXTO.bimestres[3][0]).date()
            fim = dtparser.parse(CONTEXTO.bimestres[4][1]).date()
        return Periodo(ini, fim, f"semestre_{semestre}")

    if ano:
        ini = dtparser.parse(CONTEXTO.bimestres[1][0]).date().replace(year=ano)
        fim = dtparser.parse(CONTEXTO.bimestres[4][1]).date().replace(year=ano)
        return Periodo(ini, fim, f"ano_{ano}")

    raise ValueError("Informe um período: --semana, --de/--ate, --mes, --bimestre, --semestre ou --ano.")
