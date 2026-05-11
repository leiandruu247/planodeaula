"""CLI principal — comando `plano`."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer
from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table

from . import config
from .calendario import parse_periodo
from .ingest.cronograma import descrever_cronograma, parse_cronograma
from .ingest.divisao import parse_divisao
from .ingest.livro import indexar
from .pipeline import carregar_contexto, gerar_planos
from .render.docx_writer import renderizar

load_dotenv(config.PROJECT_ROOT / ".env")

app = typer.Typer(help="Gerador local de planos de aula em .docx.", no_args_is_help=True)
console = Console()


# ---------------------------------------------------------------------------
# init
# ---------------------------------------------------------------------------
@app.command()
def init():
    """Cria as pastas padrão (arquivos/, cache/, saida/, ...)."""
    config.ensure_dirs()
    console.print(f"[green]Estrutura criada em[/] {config.PROJECT_ROOT}")
    console.print("Coloque em [bold]arquivos/[/]:")
    console.print("  · modelo.docx       (modelo de plano de aula da escola)")
    console.print("  · cronograma.pdf    (grade horária semanal)")
    console.print("  · logo/             (PNG/JPG da logo — opcional, se o modelo já tem)")
    console.print("  · divisoes/         (DOCX com a divisão programática por bimestre)")
    console.print("  · livros/<disc>/    (PDFs dos livros didáticos, por disciplina)")


# ---------------------------------------------------------------------------
# inspecionar
# ---------------------------------------------------------------------------
@app.command()
def inspecionar(arquivo: Path):
    """Mostra o que foi extraído de um arquivo de entrada."""
    if not arquivo.exists():
        console.print(f"[red]Arquivo não encontrado:[/] {arquivo}")
        raise typer.Exit(1)

    sufixo = arquivo.suffix.lower()
    nome = arquivo.name.lower()

    if "cronograma" in nome or (sufixo == ".pdf" and "cronograma" in str(arquivo)):
        c = parse_cronograma(arquivo)
        console.print(f"[bold]Cronograma[/] — {len(c.aulas)} blocos:")
        console.print(descrever_cronograma(c))
        return

    if sufixo == ".docx":
        d = parse_divisao(arquivo, 2026)
        if d.entradas:
            console.print(f"[bold]Divisão[/] — {len(d.entradas)} entradas:")
            t = Table("Disciplina", "Data", "Descrição")
            for e in d.entradas[:60]:
                t.add_row(e.disciplina, e.data.isoformat(), e.descricao[:80])
            console.print(t)
            if len(d.entradas) > 60:
                console.print(f"...e mais {len(d.entradas) - 60} entradas.")
            return

    console.print("[yellow]Tipo de arquivo não reconhecido automaticamente.[/]")


# ---------------------------------------------------------------------------
# indexar
# ---------------------------------------------------------------------------
@app.command(name="indexar")
def indexar_livro(
    pdf: Path = typer.Argument(..., help="PDF do livro didático ou caderno"),
    disciplina: str = typer.Option(..., "--disciplina", "-d"),
    tipo: str = typer.Option("livro", "--tipo", help="livro | caderno"),
    titulo: str = typer.Option("", "--titulo"),
    cidade: str = typer.Option("", "--cidade"),
    ano: str = typer.Option("", "--ano"),
    editora: str = typer.Option("", "--editora"),
    forcar: bool = typer.Option(False, "--forcar", help="Reindexar mesmo se cacheado"),
):
    """Indexa um livro: extrai texto (com OCR se necessário) e cacheia."""
    if not pdf.exists():
        console.print(f"[red]PDF não encontrado:[/] {pdf}")
        raise typer.Exit(1)

    console.print(f"Indexando [bold]{pdf.name}[/] (disciplina: {disciplina}, tipo: {tipo})...")

    last = [0]

    def _progress(i: int, total: int) -> None:
        if i - last[0] >= 5 or i == total:
            console.print(f"  · página {i}/{total}")
            last[0] = i

    indice = indexar(
        pdf, disciplina=disciplina, tipo=tipo,
        titulo=titulo, cidade=cidade, ano=ano, editora=editora,
        forcar=forcar, progress=_progress,
    )
    paginas_com_texto = sum(1 for p in indice.paginas if p.texto.strip())
    console.print(
        f"[green]Indexado[/] — {len(indice.paginas)} páginas "
        f"({paginas_com_texto} com texto extraível)."
    )


# ---------------------------------------------------------------------------
# gerar
# ---------------------------------------------------------------------------
@app.command()
def gerar(
    disciplina: Optional[list[str]] = typer.Option(
        None, "--disciplina", "-d", help="Disciplina alvo. Pode repetir."
    ),
    todas_disciplinas: bool = typer.Option(False, "--todas-disciplinas"),
    semana: Optional[str] = typer.Option(None, "--semana", help="'atual' ou data dd/mm/aaaa"),
    de: Optional[str] = typer.Option(None, "--de"),
    ate: Optional[str] = typer.Option(None, "--ate"),
    mes: Optional[str] = typer.Option(None, "--mes", help="aaaa-mm"),
    bimestre: Optional[int] = typer.Option(None, "--bimestre"),
    semestre: Optional[int] = typer.Option(None, "--semestre"),
    ano: Optional[int] = typer.Option(None, "--ano"),
    divisao: Optional[Path] = typer.Option(
        None, "--divisao",
        help="Arquivo DOCX com divisão programática. Default: arquivos/divisoes/*.docx",
    ),
    saida: Optional[Path] = typer.Option(None, "--saida", help="Caminho do .docx de saída"),
    dry_run: bool = typer.Option(
        False, "--dry-run",
        help="Não chama o Claude — gera planos com placeholders para conferir formatação.",
    ),
):
    """Gera os planos de aula em .docx."""
    periodo = parse_periodo(
        semana=semana, de=de, ate=ate, mes=mes,
        bimestre=bimestre, semestre=semestre, ano=ano,
    )

    if todas_disciplinas:
        disciplinas = ["Português", "Matemática", "Ciências", "História",
                       "Geografia", "Formação Cristã", "Inglês", "Artes", "Música"]
    else:
        disciplinas = list(disciplina or [])
    if not disciplinas:
        console.print("[red]Informe pelo menos uma --disciplina (ou use --todas-disciplinas).[/]")
        raise typer.Exit(1)

    divisao_path = divisao
    if not divisao_path:
        cand = sorted(config.DIVISOES_DIR.glob("*.docx"))
        divisao_path = cand[0] if cand else None
    if divisao_path:
        console.print(f"[dim]Usando divisão: {divisao_path}[/]")

    ctx = carregar_contexto(periodo, disciplinas, divisao_path)

    console.print(
        f"\n[bold]Período:[/] {periodo.inicio} a {periodo.fim}"
        f"  |  [bold]Disciplinas:[/] {', '.join(disciplinas)}"
    )
    if dry_run:
        from .pipeline import gerar_planos_dry_run
        aulas, pontos = gerar_planos_dry_run(ctx, log=console.print)
    else:
        aulas, pontos = gerar_planos(ctx, log=console.print)

    if not aulas:
        console.print("[yellow]Nenhuma aula gerada para o período/disciplinas.[/]")
        raise typer.Exit(1)

    if not saida:
        saida = config.SAIDA_DIR / f"planos_{periodo.descricao}.docx"
    renderizar(config.MODELO_PATH, aulas, saida)

    console.print(f"\n[green]✔ {len(aulas)} aulas geradas →[/] {saida}")
    if pontos:
        console.print("\n[bold yellow]Pontos a validar:[/]")
        for p in pontos:
            console.print(f"  · {p}")


# ---------------------------------------------------------------------------
# diag
# ---------------------------------------------------------------------------
@app.command()
def diag():
    """Mostra um diagnóstico do estado dos arquivos de entrada."""
    config.ensure_dirs()
    t = Table("Recurso", "Caminho", "Estado")
    for nome, p in [
        ("modelo.docx", config.MODELO_PATH),
        ("cronograma.pdf", config.CRONOGRAMA_PATH),
    ]:
        t.add_row(nome, str(p), "✓" if p.exists() else "✗ ausente")
    divisoes = list(config.DIVISOES_DIR.glob("*.docx"))
    t.add_row(
        "divisoes/*.docx", str(config.DIVISOES_DIR),
        f"{len(divisoes)} arquivo(s)" if divisoes else "✗ vazio",
    )
    livros_disc = [p for p in config.LIVROS_DIR.iterdir() if p.is_dir()] if config.LIVROS_DIR.exists() else []
    t.add_row(
        "livros/<disc>/", str(config.LIVROS_DIR),
        f"{len(livros_disc)} disciplina(s)" if livros_disc else "✗ vazio",
    )
    console.print(t)
