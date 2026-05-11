"""Caminhos padrão e contexto fixo da escola."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
ARQUIVOS_DIR = PROJECT_ROOT / "arquivos"
CACHE_DIR = PROJECT_ROOT / "cache"
SAIDA_DIR = PROJECT_ROOT / "saida"

MODELO_PATH = ARQUIVOS_DIR / "modelo.docx"
CRONOGRAMA_PATH = ARQUIVOS_DIR / "cronograma.pdf"
LOGO_DIR = ARQUIVOS_DIR / "logo"
DIVISOES_DIR = ARQUIVOS_DIR / "divisoes"
LIVROS_DIR = ARQUIVOS_DIR / "livros"


@dataclass(frozen=True)
class ContextoEscola:
    """Contexto fixo da escola — não inventar campos sem consultar a usuária."""

    professora: str = "Roberta Lorenzon Gonçalves Fortuna"
    ano_escolar: str = "4º ANO"
    nivel: str = "Fundamental I"
    duracao_aula_min: int = 45
    inicio_dia: str = "07:45"
    bloco_inicial: str = "Acolhimento e Oração (07:45 às 08:00)"
    # Datas-âncora para os "bimestres" — ajuste se necessário
    bimestres: dict[int, tuple[str, str]] = field(
        default_factory=lambda: {
            1: ("2026-02-02", "2026-04-17"),
            2: ("2026-05-04", "2026-07-03"),
            3: ("2026-07-27", "2026-10-02"),
            4: ("2026-10-13", "2026-12-18"),
        }
    )


CONTEXTO = ContextoEscola()


def ensure_dirs() -> None:
    for d in (ARQUIVOS_DIR, CACHE_DIR, SAIDA_DIR, LOGO_DIR, DIVISOES_DIR, LIVROS_DIR):
        d.mkdir(parents=True, exist_ok=True)
