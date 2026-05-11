"""Orquestrador: monta o contexto, chama o Claude, renderiza o .docx."""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Iterable

from .calendario import (
    DIAS_SEMANA_PT, Periodo, dia_extenso, numero_semana_letiva, semana_label,
)
from .claude_client import gerar_aulas
from .config import ARQUIVOS_DIR, CONTEXTO, CRONOGRAMA_PATH, MODELO_PATH
from .ingest.cronograma import Aula, Cronograma, parse_cronograma
from .ingest.divisao import Divisao, parse_divisao
from .ingest.livro import LivroIndice, carregar_indices
from .render.docx_writer import AulaRender, renderizar


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _strip_accents(s: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", s)
        if unicodedata.category(c) != "Mn"
    ).lower()


def _disciplina_match(da_cronograma: str, alvo: str) -> bool:
    return _strip_accents(alvo) in _strip_accents(da_cronograma)


def _aulas_no_dia_da_disciplina(c: Cronograma, dia: date, disciplina: str) -> list[Aula]:
    nome_dia = DIAS_SEMANA_PT[dia.weekday()]
    return [
        a for a in c.aulas_no_dia(nome_dia)
        if _disciplina_match(a.disciplina, disciplina)
    ]


def _contexto_de_livros(livros: list[LivroIndice], divisao_descricao: str) -> str:
    """Monta o trecho 'CONTEÚDO DO LIVRO' que vai para o Claude.

    Estratégia: extrai páginas explicitamente citadas na descrição da
    divisão (ex: 'pág. 21 a 25'); caso não haja, faz busca por keywords.
    """
    import re

    # Captura intervalos "pág. 21 a 25" e "p. 11 a 17"
    paginas_explicit: set[int] = set()
    for m in re.finditer(
        r"(?:p[áa]g(?:\.|ina)?|p\.)\s*(\d+)\s*(?:a|e|–|-|至)\s*(\d+)",
        divisao_descricao,
        flags=re.IGNORECASE,
    ):
        a, b = int(m.group(1)), int(m.group(2))
        paginas_explicit.update(range(min(a, b), max(a, b) + 1))
    for m in re.finditer(
        r"(?:p[áa]g(?:\.|ina)?|p\.)\s*(\d+)(?!\s*(?:a|e|–|-))",
        divisao_descricao,
        flags=re.IGNORECASE,
    ):
        paginas_explicit.add(int(m.group(1)))

    blocos: list[str] = []
    for livro in livros:
        if paginas_explicit:
            pgs = [p for p in livro.paginas if p.n in paginas_explicit]
        else:
            # Busca semântica grosseira por keywords da descrição
            termos = [t for t in re.findall(r"[A-Za-zÀ-ÿ]{5,}", divisao_descricao)]
            pgs = livro.busca(termos, max_paginas=4)
        if not pgs:
            continue
        cab = f"--- {livro.fonte_de_pesquisa()} ---"
        corpo = "\n\n".join(
            f"[p. {p.n}]\n{p.texto.strip()[:1500]}" for p in pgs
        )
        blocos.append(f"{cab}\n{corpo}")
    return "\n\n".join(blocos)


# ---------------------------------------------------------------------------
# API principal
# ---------------------------------------------------------------------------

@dataclass
class ContextoGeracao:
    periodo: Periodo
    disciplinas: list[str]      # disciplinas-alvo
    cronograma: Cronograma
    divisao: Divisao | None
    livros_por_disciplina: dict[str, list[LivroIndice]]


def montar_contexto_para_dia(
    ctx: ContextoGeracao,
    dia: date,
    disciplina: str,
) -> tuple[list[Aula], str]:
    """Para um dia/disciplina, devolve (aulas naquele dia, prompt-usuário pro Claude)."""
    aulas = _aulas_no_dia_da_disciplina(ctx.cronograma, dia, disciplina)
    if not aulas:
        return [], ""

    livros = ctx.livros_por_disciplina.get(_strip_accents(disciplina), [])
    entradas_divisao = (
        ctx.divisao.por_disciplina_e_data(disciplina, dia) if ctx.divisao else []
    )
    divisao_txt = "\n".join(e.descricao for e in entradas_divisao) or "(sem entrada específica)"

    contexto_livros = _contexto_de_livros(livros, divisao_txt) if livros else ""

    horarios = "; ".join(a.horario_fmt for a in aulas)
    fonte_default = livros[0].fonte_de_pesquisa() if livros else ""

    # Aula(s) anterior(es) da mesma disciplina — para o aquecimento
    entradas_anteriores = (
        [e for e in ctx.divisao.por_disciplina(disciplina) if e.data < dia][-3:]
        if ctx.divisao else []
    )
    anteriores_txt = (
        "\n".join(f"- {e.data.isoformat()}: {e.descricao}" for e in entradas_anteriores)
        or "(sem registro anterior — primeira aula do período)"
    )

    prompt = f"""DADOS DESTE PLANO

DATA: {dia.isoformat()} ({dia_extenso(dia)})
DISCIPLINA: {disciplina}
HORÁRIO(S) NO CRONOGRAMA: {horarios}
FONTE DE PESQUISA padrão: {fonte_default or '(consulte o livro indicado pela escola)'}

CONTEÚDO PREVISTO NA DIVISÃO PROGRAMÁTICA para esta data:
{divisao_txt}

CONTEÚDO DAS AULAS ANTERIORES (use no AQUECIMENTO):
{anteriores_txt}

TRECHOS RELEVANTES DO LIVRO/CADERNO (use como base — NÃO invente além disto):
{contexto_livros or '(sem trechos extraídos; consulte páginas explícitas na divisão)'}

INSTRUÇÕES PARA ESTE PLANO
- Gere {len(aulas)} entrada(s) no array "aulas", uma para cada bloco horário acima.
- Use exatamente o horário lido do cronograma.
- Para cada aula, observe a regra: aquecimento revisa a aula ANTERIOR.
- Se você não tem informação suficiente nos trechos, registre uma entrada
  específica em "pontos_a_validar" em vez de inventar conteúdo.
"""
    return aulas, prompt


def gerar_planos(ctx: ContextoGeracao, log=print) -> tuple[list[AulaRender], list[str]]:
    """Itera por dias × disciplinas, chama o Claude e devolve a lista de
    AulaRender + a lista consolidada de 'pontos a validar'.
    """
    saidas: list[AulaRender] = []
    pontos: list[str] = []

    for dia in ctx.periodo.dias_uteis():
        for disciplina in ctx.disciplinas:
            aulas_do_dia, prompt = montar_contexto_para_dia(ctx, dia, disciplina)
            if not aulas_do_dia:
                continue
            log(f"  · {dia.isoformat()} {disciplina}: gerando {len(aulas_do_dia)} aula(s)...")
            try:
                resp = gerar_aulas(prompt)
            except Exception as e:
                log(f"    [erro] {e}")
                pontos.append(f"{dia.isoformat()} {disciplina}: falha ao chamar Claude — {e}")
                continue

            for ponto in resp.get("pontos_a_validar", []) or []:
                pontos.append(f"{dia.isoformat()} {disciplina}: {ponto}")

            # Para cada aula retornada, monta AulaRender
            for i, aula_dict in enumerate(resp.get("aulas", [])):
                # Tenta casar com o horário do cronograma na ordem
                horario = aula_dict.get("horario") or (
                    aulas_do_dia[i].horario_fmt if i < len(aulas_do_dia) else ""
                )
                material = aula_dict.get("material") or (
                    ctx.livros_por_disciplina.get(_strip_accents(disciplina), [None])[0].fonte_de_pesquisa()
                    if ctx.livros_por_disciplina.get(_strip_accents(disciplina)) else ""
                )

                atividade = _formatar_atividade(aula_dict, horario)
                avaliacao = _formatar_avaliacao(aula_dict)

                saidas.append(
                    AulaRender(
                        semana_label=semana_label(dia),
                        disciplina=disciplina,
                        material=material,
                        semana_numero=f"{numero_semana_letiva(dia)}ª SEMANA",
                        dia_extenso=aula_dict.get("dia_semana_extenso") or dia_extenso(dia),
                        objetivo=f"Objetivo: {aula_dict.get('objetivo', '').strip()}",
                        atividade=atividade,
                        avaliacao=avaliacao,
                        dever_de_casa=aula_dict.get("dever_de_casa", "").strip(),
                    )
                )

    return saidas, pontos


def _formatar_atividade(aula: dict, horario: str) -> str:
    linhas: list[str] = []
    if horario:
        linhas.append(horario)
    fonte = aula.get("fonte_de_pesquisa", "").strip()
    if fonte:
        linhas.append(f"Fonte de pesquisa: {fonte}")
    aquecimento = aula.get("aquecimento", "").strip()
    if aquecimento:
        linhas.append("")
        linhas.append(f"Aquecimento (≈10 min): {aquecimento}")
    explicativa = aula.get("aula_explicativa") or []
    if explicativa:
        linhas.append("")
        linhas.append("Aula explicativa (≈15 min):")
        for tópico in explicativa:
            linhas.append(f"  — {tópico}")
    atividades = aula.get("atividades_dirigidas", "").strip()
    if atividades:
        linhas.append("")
        linhas.append(f"Atividades dirigidas (≈15 min): {atividades}")
    sintese = aula.get("sintese", "").strip()
    if sintese:
        linhas.append("")
        linhas.append(f"Síntese (≈5 min): {sintese}")
    return "\n".join(linhas)


def gerar_planos_dry_run(ctx: ContextoGeracao, log=print) -> tuple[list[AulaRender], list[str]]:
    """Versão dry-run: NÃO chama o Claude. Usa o conteúdo da divisão como
    placeholder no campo OBJETIVO/ATIVIDADE para conferir formatação.
    """
    saidas: list[AulaRender] = []
    pontos: list[str] = []
    for dia in ctx.periodo.dias_uteis():
        for disciplina in ctx.disciplinas:
            aulas_do_dia, _prompt = montar_contexto_para_dia(ctx, dia, disciplina)
            if not aulas_do_dia:
                continue
            log(f"  · {dia.isoformat()} {disciplina}: {len(aulas_do_dia)} bloco(s) (dry-run)")
            livros = ctx.livros_por_disciplina.get(_strip_accents(disciplina), [])
            material = livros[0].fonte_de_pesquisa() if livros else "(material a definir)"
            entradas = ctx.divisao.por_disciplina_e_data(disciplina, dia) if ctx.divisao else []
            descricao = "; ".join(e.descricao for e in entradas) or "(sem entrada na divisão)"
            for a in aulas_do_dia:
                saidas.append(
                    AulaRender(
                        semana_label=semana_label(dia),
                        disciplina=disciplina,
                        material=material,
                        semana_numero=f"{numero_semana_letiva(dia)}ª SEMANA",
                        dia_extenso=dia_extenso(dia),
                        objetivo=f"Objetivo: [DRY-RUN] {descricao}",
                        atividade=(
                            f"{a.horario_fmt}\n"
                            f"Fonte de pesquisa: {material}\n\n"
                            f"[DRY-RUN] Conteúdo a ser gerado pelo Claude.\n"
                            f"Divisão para esta data: {descricao}"
                        ),
                        avaliacao="Objetivos sequenciais:\n  — [a preencher pelo Claude]",
                        dever_de_casa="[a preencher pelo Claude]",
                    )
                )
    return saidas, pontos


def _formatar_avaliacao(aula: dict) -> str:
    objetivos = aula.get("objetivos_sequenciais") or []
    if not objetivos:
        return ""
    linhas = ["Objetivos sequenciais:"]
    for o in objetivos:
        linhas.append(f"  — {o}")
    return "\n".join(linhas)


# ---------------------------------------------------------------------------
# Bootstrap de contexto a partir de arquivos
# ---------------------------------------------------------------------------

def carregar_contexto(
    periodo: Periodo,
    disciplinas: list[str],
    divisao_path: Path | None,
) -> ContextoGeracao:
    if not MODELO_PATH.exists():
        raise FileNotFoundError(f"Modelo não encontrado em {MODELO_PATH}")
    if not CRONOGRAMA_PATH.exists():
        raise FileNotFoundError(f"Cronograma não encontrado em {CRONOGRAMA_PATH}")

    cronograma = parse_cronograma(CRONOGRAMA_PATH)
    divisao = parse_divisao(divisao_path, periodo.inicio.year) if divisao_path else None

    livros_map: dict[str, list[LivroIndice]] = {}
    for disc in disciplinas:
        livros_map[_strip_accents(disc)] = carregar_indices(disc)

    return ContextoGeracao(
        periodo=periodo,
        disciplinas=disciplinas,
        cronograma=cronograma,
        divisao=divisao,
        livros_por_disciplina=livros_map,
    )
