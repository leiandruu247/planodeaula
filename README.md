# planodeaula

Gerador local de **planos de aula em .docx** para o 4º ano do Ensino Fundamental
(escola católica). A partir de:

- um **cronograma semanal** (PDF/imagem) com a grade horária;
- uma **divisão programática** por bimestre (DOCX);
- **livros didáticos** digitalizados (PDF — escaneado ou com texto);
- um **modelo** de plano de aula (DOCX) já formatado pela escola;
- a **logomarca** da escola (PNG/JPG);

produz um único arquivo `.docx` com todos os planos do período solicitado
(semana, mês, bimestre, semestre, ano ou intervalo personalizado), respeitando a
formatação do modelo (orientação paisagem, fonte Spectral, linha de cabeçalho
da tabela em #B4C7E7, logo centralizada no cabeçalho da seção).

## Como funciona

```
arquivos/        cache/                            saida/
  modelo.docx ──────┐                              planos_<período>.docx
  logo.png ────────┐│
  cronograma.pdf ──┼┼──► [OCR + indexação] ──► [Claude API] ──► [render DOCX]
  divisoes/*.docx ─┘│           │                     ▲
  livros/*/*.pdf ──┘ └──► cache/livros/*.json         │
                                                      │
                                              system prompt (fixo)
```

Os livros são OCR-eados uma única vez (com Tesseract pt-BR) e o texto fica
em `cache/livros/<disciplina>.json`. Para cada aula, o orquestrador junta:

- contexto fixo (professora, escola, horários);
- horário da disciplina naquele dia, lido do cronograma;
- tópico previsto na divisão programática para aquela data;
- páginas relevantes do livro (busca no índice OCR);

e envia para o Claude (Sonnet 4.6) seguindo o **system prompt** da escola
(em `src/planodeaula/prompt.py`).

## Instalação

Requer Python 3.10+, Tesseract (com pacote `por`) e Poppler.

```bash
sudo apt-get install -y tesseract-ocr tesseract-ocr-por poppler-utils
pip install -r requirements.txt
cp .env.example .env  # e cole sua ANTHROPIC_API_KEY
```

## Uso

### 1. Indexar os livros didáticos (faz OCR — roda uma vez por livro)

```bash
plano indexar --disciplina ciencias arquivos/livros/ciencias/livro.pdf
plano indexar --disciplina ciencias arquivos/livros/ciencias/caderno.pdf --tipo caderno
```

### 2. Gerar planos

```bash
# Semana atual (segunda a sexta da semana de hoje)
plano gerar --disciplina ciencias --semana atual

# Intervalo custom
plano gerar --disciplina ciencias --de 2026-05-11 --ate 2026-05-15

# Mês, bimestre, semestre, ano
plano gerar --disciplina ciencias --bimestre 2
plano gerar --disciplina ciencias --mes 2026-05
plano gerar --todas-disciplinas --semana atual
```

Saída em `saida/planos_<descricao>.docx`.

### 3. Inspecionar arquivos

```bash
plano inspecionar arquivos/modelo.docx
plano inspecionar arquivos/cronograma.pdf
plano inspecionar arquivos/divisoes/2_bimestre.docx
```

## Estrutura

- `src/planodeaula/prompt.py` — system prompt fixo da escola
- `src/planodeaula/config.py` — contexto fixo (professora, horários)
- `src/planodeaula/ingest/` — leitores de cronograma, divisão e livros
- `src/planodeaula/render/` — geração do .docx preservando o modelo
- `src/planodeaula/pipeline.py` — orquestrador
- `src/planodeaula/cli.py` — CLI (Typer)

## DOCX vs PDF

A saída é **DOCX** por design: a professora frequentemente precisa ajustar
detalhes antes de imprimir, e o cabeçalho com a logo (ferramenta de cabeçalho
do Word) só existe nesse formato. Para exportar PDF, abra o .docx no Word /
LibreOffice e salve como PDF.
