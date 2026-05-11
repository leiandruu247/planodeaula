"""Renderiza o .docx de saída a partir do modelo da escola.

Estratégia: usamos o `modelo.docx` como contêiner (preserva orientação,
margens, cabeçalho com logo, estilos da tabela e fonte Spectral). Identificamos
o PRIMEIRO bloco-plano do corpo (uma sequência de parágrafos seguidos de uma
tabela 2×5) e o usamos como template. Limpamos o corpo e clonamos esse bloco
uma vez para cada aula gerada, preenchendo os campos.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from docx.oxml import OxmlElement
from docx.shared import RGBColor


@dataclass
class AulaRender:
    """Dados de uma aula prontos para renderização."""

    semana_label: str          # "SEGUNDA-FEIRA (04 DE MAIO) A SEXTA-FEIRA (08 DE MAIO DE 2026)."
    disciplina: str            # "Ciências"
    material: str              # "Livro: ..."
    semana_numero: str         # "15a SEMANA"
    dia_extenso: str           # "Segunda, 04 de maio"
    objetivo: str
    atividade: str             # bloco já formatado (horário, fonte, aquecimento, etc.)
    avaliacao: str
    dever_de_casa: str


# ---------------------------------------------------------------------------
# Helpers de XML
# ---------------------------------------------------------------------------

def _body_blocks(doc) -> list:
    """Devolve os elementos filhos diretos do body (parágrafos e tabelas),
    excluindo o sectPr final.
    """
    body = doc.element.body
    children = []
    for ch in body.iterchildren():
        if ch.tag == qn("w:sectPr"):
            continue
        children.append(ch)
    return children


def _extract_template_block(doc) -> list:
    """Procura no body o primeiro bloco que termina em uma tabela.
    Retorna a lista de elementos (parágrafos + tabela) desse bloco.
    """
    blocks = _body_blocks(doc)
    # Acumula parágrafos até encontrar uma tabela; primeiro grupo válido = template.
    acc: list = []
    for el in blocks:
        acc.append(el)
        if el.tag == qn("w:tbl"):
            # Validação: a tabela deve ter pelo menos 2 linhas × 5 colunas
            rows = el.findall(qn("w:tr"))
            if len(rows) >= 2:
                cols = rows[0].findall(qn("w:tc"))
                if len(cols) == 5:
                    return [copy.deepcopy(e) for e in acc]
            acc = []
    raise RuntimeError("Não foi possível localizar o bloco-modelo no modelo.docx")


def _clear_body(doc) -> None:
    """Remove todos os parágrafos e tabelas, preservando sectPr."""
    body = doc.element.body
    for ch in list(body.iterchildren()):
        if ch.tag == qn("w:sectPr"):
            continue
        body.remove(ch)


def _append_block(doc, elements: list) -> None:
    body = doc.element.body
    # Inserir antes do sectPr final, se existir
    sectPr = body.find(qn("w:sectPr"))
    for el in elements:
        if sectPr is not None:
            sectPr.addprevious(el)
        else:
            body.append(el)


def _all_paragraphs_in(element) -> list:
    return element.findall(".//" + qn("w:p"))


def _set_paragraph_text_preserving_run(paragraph_el, text: str) -> None:
    """Substitui o texto de um parágrafo, preservando as `rPr` do 1º run."""
    runs = paragraph_el.findall(qn("w:r"))
    rpr_template = None
    if runs:
        rpr = runs[0].find(qn("w:rPr"))
        if rpr is not None:
            rpr_template = copy.deepcopy(rpr)
    # Remove todos os runs e hyperlinks de texto
    for r in list(paragraph_el):
        if r.tag in (qn("w:r"), qn("w:hyperlink")):
            paragraph_el.remove(r)
    # Cria run novo com o texto, preservando rPr
    new_run = OxmlElement("w:r")
    if rpr_template is not None:
        new_run.append(rpr_template)
    # Suporta múltiplas linhas via <w:br/>
    linhas = text.split("\n")
    for i, linha in enumerate(linhas):
        if i > 0:
            br = OxmlElement("w:br")
            new_run.append(br)
        t = OxmlElement("w:t")
        t.set(qn("xml:space"), "preserve")
        t.text = linha
        new_run.append(t)
    paragraph_el.append(new_run)


def _cell_set_text(tc_el, text: str) -> None:
    """Substitui o conteúdo textual de uma <w:tc>, mantendo tcPr e
    preservando as rPr do primeiro run encontrado.
    """
    rpr_template = None
    ppr_template = None
    for p in tc_el.findall(qn("w:p")):
        for r in p.findall(qn("w:r")):
            rpr = r.find(qn("w:rPr"))
            if rpr is not None:
                rpr_template = copy.deepcopy(rpr)
                break
        ppr = p.find(qn("w:pPr"))
        if ppr is not None and ppr_template is None:
            ppr_template = copy.deepcopy(ppr)
        if rpr_template is not None:
            break
    # Remove todos os parágrafos da célula
    for p in list(tc_el.findall(qn("w:p"))):
        tc_el.remove(p)
    # Cria um parágrafo por linha
    linhas = text.split("\n") if text else [""]
    for linha in linhas:
        p = OxmlElement("w:p")
        if ppr_template is not None:
            p.append(copy.deepcopy(ppr_template))
        r = OxmlElement("w:r")
        if rpr_template is not None:
            r.append(copy.deepcopy(rpr_template))
        t = OxmlElement("w:t")
        t.set(qn("xml:space"), "preserve")
        t.text = linha
        r.append(t)
        p.append(r)
        tc_el.append(p)


# ---------------------------------------------------------------------------
# Render
# ---------------------------------------------------------------------------

def renderizar(
    modelo_path: Path,
    aulas: list[AulaRender],
    saida_path: Path,
) -> Path:
    """Gera o arquivo .docx final no caminho `saida_path`."""
    if not aulas:
        raise ValueError("Sem aulas para renderizar.")

    doc = Document(modelo_path)
    template = _extract_template_block(doc)
    _clear_body(doc)

    for aula in aulas:
        bloco = [copy.deepcopy(el) for el in template]
        # Identifica parágrafos e tabela
        paragrafos = [el for el in bloco if el.tag == qn("w:p")]
        tabelas = [el for el in bloco if el.tag == qn("w:tbl")]
        if len(paragrafos) < 4 or not tabelas:
            raise RuntimeError("Bloco-modelo com estrutura inesperada.")
        tabela = tabelas[0]

        # Cabeçalho do plano (parágrafos): label da semana, ano-disciplina,
        # professor, material, número da semana. Se o modelo tiver mais
        # parágrafos, mantemos os extras intactos.
        valores_cabecalho = [
            aula.semana_label,
            f"4º ANO - {aula.disciplina}",
            "Professor: Roberta Lorenzon Gonçalves Fortuna",
            f"Material: {aula.material}",
            aula.semana_numero,
        ]
        for i, p in enumerate(paragrafos[: len(valores_cabecalho)]):
            _set_paragraph_text_preserving_run(p, valores_cabecalho[i])

        # Linha de cabeçalho da tabela: já está OK no template (DIA|OBJETIVO|...)
        # Linha de conteúdo: índice 1
        linhas = tabela.findall(qn("w:tr"))
        if len(linhas) < 2:
            raise RuntimeError("Tabela do modelo sem linha de conteúdo.")
        linha_conteudo = linhas[1]
        celulas = linha_conteudo.findall(qn("w:tc"))
        if len(celulas) != 5:
            raise RuntimeError("Tabela do modelo deveria ter 5 colunas.")

        _cell_set_text(celulas[0], aula.dia_extenso)
        _cell_set_text(celulas[1], aula.objetivo)
        _cell_set_text(celulas[2], aula.atividade)
        _cell_set_text(celulas[3], aula.avaliacao)
        _cell_set_text(celulas[4], aula.dever_de_casa)

        _append_block(doc, bloco)

    saida_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(saida_path)
    return saida_path
