"""Indexação de livros didáticos.

Cada livro é um PDF. Pode ter texto extraível ou ser uma digitalização
(imagem). Indexamos página a página em JSON:

    cache/livros/<disciplina>/<slug-do-arquivo>.json
    {
      "arquivo": "livro.pdf",
      "disciplina": "ciencias",
      "tipo": "livro" | "caderno",
      "titulo": "Buriti Plus Ciências 4",
      "cidade": "São Paulo",
      "ano": "2018",
      "editora": "Moderna",
      "paginas": [{"n": 1, "texto": "..."}, ...]
    }

Para PDFs escaneados, usamos Tesseract com idioma português.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, asdict, field
from pathlib import Path

import fitz
from PIL import Image
import pytesseract

from ..config import CACHE_DIR


@dataclass
class Pagina:
    n: int
    texto: str


@dataclass
class LivroIndice:
    arquivo: str
    disciplina: str
    tipo: str = "livro"   # "livro" ou "caderno"
    titulo: str = ""
    cidade: str = ""
    ano: str = ""
    editora: str = ""
    paginas: list[Pagina] = field(default_factory=list)

    def fonte_de_pesquisa(self) -> str:
        # Formato: "Livro: [Título]. [Cidade]: [Ano]. Editora [Nome]."
        prefixo = "Caderno de Atividades" if self.tipo == "caderno" else "Livro"
        return f"{prefixo}: {self.titulo}. {self.cidade}: {self.ano}. Editora {self.editora}."

    def busca(self, termos: list[str], max_paginas: int = 8) -> list[Pagina]:
        """Retorna páginas ordenadas por nº de termos encontrados (case-insensitive)."""
        termos_norm = [_normalizar(t) for t in termos if t.strip()]
        scored: list[tuple[int, Pagina]] = []
        for p in self.paginas:
            t_norm = _normalizar(p.texto)
            score = sum(t_norm.count(t) for t in termos_norm)
            if score > 0:
                scored.append((score, p))
        scored.sort(key=lambda x: (-x[0], x[1].n))
        return [p for _, p in scored[:max_paginas]]

    def paginas_em(self, ini: int, fim: int) -> list[Pagina]:
        return [p for p in self.paginas if ini <= p.n <= fim]


def _normalizar(s: str) -> str:
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return s.lower()


def _slug(s: str) -> str:
    s = _normalizar(s)
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s or "arquivo"


def cache_path(disciplina: str, arquivo: Path) -> Path:
    return CACHE_DIR / "livros" / disciplina.lower() / f"{_slug(arquivo.stem)}.json"


def indexar(
    pdf_path: Path,
    disciplina: str,
    tipo: str = "livro",
    titulo: str = "",
    cidade: str = "",
    ano: str = "",
    editora: str = "",
    forcar: bool = False,
    progress=None,
) -> LivroIndice:
    """Indexa um PDF: extrai texto direto se houver; caso contrário, OCR.

    Cacheia o resultado em JSON; reusa se já existe (a menos de `forcar`).
    """
    out = cache_path(disciplina, pdf_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    if out.exists() and not forcar:
        data = json.loads(out.read_text(encoding="utf-8"))
        return LivroIndice(
            arquivo=data["arquivo"],
            disciplina=data["disciplina"],
            tipo=data.get("tipo", "livro"),
            titulo=data.get("titulo", ""),
            cidade=data.get("cidade", ""),
            ano=data.get("ano", ""),
            editora=data.get("editora", ""),
            paginas=[Pagina(**p) for p in data["paginas"]],
        )

    doc = fitz.open(pdf_path)
    paginas: list[Pagina] = []
    for i, page in enumerate(doc, start=1):
        if progress:
            progress(i, len(doc))
        texto = page.get_text().strip()
        if not texto:
            # OCR: renderiza em 200dpi e roda Tesseract português
            pix = page.get_pixmap(dpi=200)
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            try:
                texto = pytesseract.image_to_string(img, lang="por")
            except pytesseract.TesseractError:
                texto = pytesseract.image_to_string(img)
        paginas.append(Pagina(n=i, texto=texto))
    doc.close()

    indice = LivroIndice(
        arquivo=str(pdf_path.name),
        disciplina=disciplina.lower(),
        tipo=tipo,
        titulo=titulo,
        cidade=cidade,
        ano=ano,
        editora=editora,
        paginas=paginas,
    )
    out.write_text(
        json.dumps(
            {
                "arquivo": indice.arquivo,
                "disciplina": indice.disciplina,
                "tipo": indice.tipo,
                "titulo": indice.titulo,
                "cidade": indice.cidade,
                "ano": indice.ano,
                "editora": indice.editora,
                "paginas": [asdict(p) for p in indice.paginas],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return indice


def carregar_indices(disciplina: str) -> list[LivroIndice]:
    pasta = CACHE_DIR / "livros" / disciplina.lower()
    if not pasta.exists():
        return []
    indices: list[LivroIndice] = []
    for fp in sorted(pasta.glob("*.json")):
        data = json.loads(fp.read_text(encoding="utf-8"))
        indices.append(
            LivroIndice(
                arquivo=data["arquivo"],
                disciplina=data["disciplina"],
                tipo=data.get("tipo", "livro"),
                titulo=data.get("titulo", ""),
                cidade=data.get("cidade", ""),
                ano=data.get("ano", ""),
                editora=data.get("editora", ""),
                paginas=[Pagina(**p) for p in data["paginas"]],
            )
        )
    return indices
