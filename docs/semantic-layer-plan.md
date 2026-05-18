# Semantic Intelligence Layer — Plano de Implementação

> **Fase 0 — Exploração completa do codebase**
> Gerado em 17/05/2026 · SCHEMA_VERSION = 3

---

## 1. Mapa de Módulos Existentes Relevantes

### `app/ai/` — Stubs prontos para implementação

| Arquivo | Estado | O que já existe |
|---|---|---|
| `summarization.py` | Stub | `Summarizer` Protocol + `NoopSummarizer` |
| `semantic_search.py` | Stub | `SemanticIndex` Protocol + `NoopSemanticIndex` + `SearchHit` dataclass |
| `__init__.py` | Funcional | Exporta os 4 símbolos acima |

**Observação crítica:** o `Summarizer` Protocol atual é síncrono (`def summarize(...) -> str`).
A implementação real precisa ser `async`. Precisamos substituir o Protocol (não é breaking porque
`NoopSummarizer` será aposentado junto).

---

### `app/workers/` — Infraestrutura reutilizável

| Arquivo | Estado | Notas para a camada semântica |
|---|---|---|
| `job_queue.py` | Funcional | `Job` está acoplado a `TranscriptionParams + Path`. **Não estender diretamente.** Criar `SemanticJob` em paralelo com mesma interface de cancelamento. |
| `qt_worker.py` | Funcional | `JobWorker` é específico de `OfflinePipeline`. Seguir o mesmo padrão `QObject + moveToThread` para `SemanticWorker`. |
| `async_runner.py` | Funcional | Loop asyncio em thread daemon. **Usar diretamente** para submeter coroutines do `OllamaClient`. |

---

### `app/database/` — Schema e migrations

| Arquivo | Notas |
|---|---|
| `schema.py` | `SCHEMA_VERSION = 3`. Tabelas em `CREATE TABLE IF NOT EXISTS` — idempotentes. Já contém `session_summaries` (stub com campo `embedding BLOB`). |
| `connection.py` | `_ensure_schema()` aplica o script inteiro + aplica migração incremental por versão no bloco `if existing < 3`. Adicionar bloco `if existing < 4` para a nova versão. |
| `repositories.py` | Padrão `class XRepository: def __init__(conn)`. Seguir ao criar `AIRepository`. |
| `session_service.py` | Consulta unificada batch + realtime com FTS5. Ponto de extensão para retornar insights junto com sessão. |

---

### `app/core/events.py` — Eventos tipados

Existentes relevantes: `JobStatus`, `JobStatusEvent`, `ProgressEvent`.

**Gap:** Nenhum evento específico para pipeline semântico. Criar:
- `InsightProgressEvent` (stage, progress, session_id)
- `InsightsReadyEvent` (session_id, source_type)

---

### `app/transcription/schemas.py` — Modelos de domínio

- `TranscriptionResult.segments: list[Segment]` — input do chunker
- `Segment`: index, start, end, text, speaker, words
- `TranscriptionResult.full_text` — property útil para validação

---

### `app/core/config.py` — Settings

Usa `pydantic-settings` com prefixo `TRANSCREVEAI_`.

**Gap:** Sem configurações de Ollama. Adicionar:
```python
ollama_base_url: str = "http://localhost:11434"
ollama_model: str = "qwen3:14b"
ollama_fallback_model: str = "qwen3:8b"
ollama_timeout_sec: float = 120.0
ollama_max_concurrent: int = 2
auto_insights: bool = False  # geração automática pós-sessão
```

---

## 2. Gaps a Preencher

| Gap | Prioridade | Fase |
|---|---|---|
| Cliente HTTP para Ollama | Alta | 1 |
| Semantic Chunker (respeita timestamps) | Alta | 1 |
| Migration SQLite v4 (3 novas tabelas) | Alta | 1 |
| `LLMProvider` Protocol (future-ready) | Média | 1 |
| Campos Ollama em `Settings` | Alta | 1 |
| Semantic Job Queue (compõe sem duplicar) | Alta | 2 |
| Substituição de `NoopSummarizer` | Alta | 2 |
| Prompt templates estruturados | Alta | 2 |
| Novos eventos Qt (InsightProgressEvent) | Média | 2 |
| Topic Extractor com JSON parser robusto | Alta | 3 |
| Highlight Extractor por chunk | Alta | 3 |
| `AIRepository` (save/get insights) | Alta | 3 |
| `insights_ready()` e `get_insights()` | Alta | 3 |
| `InsightsPanel` widget PySide6 | Alta | 4 |
| Integração automática pós-sessão batch | Média | 4 |

---

## 3. Estrutura de Diretórios Proposta

```
app/
├── ai/                           # ← EXISTENTE (manter)
│   ├── __init__.py               # atualizar exports na Fase 2
│   ├── summarization.py          # substituir NoopSummarizer na Fase 2
│   └── semantic_search.py        # manter stub, evoluir futuramente
│
├── llm/                          # ← NOVO — Fase 1
│   ├── __init__.py
│   ├── base.py                   # Protocol LLMProvider (future-ready)
│   └── ollama_client.py          # httpx async, health check, streaming
│
├── chunking/                     # ← NOVO — Fase 1
│   ├── __init__.py
│   └── chunker.py                # SemanticChunk + SemanticChunker
│
├── ai_pipeline/                  # ← NOVO — Fase 2
│   ├── __init__.py
│   └── semantic_queue.py         # SemanticJob + SemanticJobQueue
│
├── prompts/                      # ← NOVO — Fase 2
│   ├── __init__.py
│   ├── chunk_summarizer.py
│   ├── merge_summarizer.py
│   └── final_summarizer.py
│
├── semantic/                     # ← NOVO — Fase 3
│   ├── __init__.py
│   ├── topic_extractor.py
│   └── highlight_extractor.py
│
├── repositories/                 # ← NOVO — Fase 3
│   ├── __init__.py
│   └── ai_repository.py
│
├── ui/
│   ├── insights_panel.py         # ← NOVO — Fase 4
│   └── ...                       # existentes inalterados
│
├── core/
│   ├── config.py                 # adicionar campos Ollama — Fase 1
│   └── events.py                 # adicionar InsightProgressEvent — Fase 2
│
└── database/
    ├── schema.py                 # SCHEMA_VERSION 3→4 — Fase 1
    └── connection.py             # bloco migração v4 — Fase 1

tests/
├── test_chunking.py              # ← NOVO — Fase 1
├── test_ollama_client.py         # ← NOVO — Fase 1
├── test_summarization.py         # ← NOVO — Fase 2
├── test_semantic/                # ← NOVO — Fase 3
│   ├── __init__.py
│   ├── test_topic_extractor.py
│   └── test_highlight_extractor.py
└── test_ui/                      # ← NOVO — Fase 4
    └── test_insights_panel.py
```

---

## 4. Schema SQLite — Migration v4

O sistema já está em v3. A migration segue o padrão de `connection.py`:
adicionar um bloco `if existing < 4:` e incrementar `SCHEMA_VERSION = 4`.

> **Nota:** `session_summaries` já existe (criada em v3 como stub). As novas tabelas são
> complementares — **não** substituem `session_summaries`. Mantê-la para compatibilidade.

```sql
-- ─── AI Semantic Layer (schema v4) ──────────────────────────────────────────

CREATE TABLE IF NOT EXISTS ai_summaries (
    id           TEXT PRIMARY KEY,
    session_id   TEXT NOT NULL,
    source_type  TEXT NOT NULL CHECK(source_type IN ('batch', 'realtime')),
    chunk_id     TEXT,                    -- NULL = summary final ou intermediário da sessão
    summary_type TEXT NOT NULL            -- 'chunk' | 'intermediate' | 'final'
                 CHECK(summary_type IN ('chunk', 'intermediate', 'final')),
    content      TEXT NOT NULL,
    model_used   TEXT NOT NULL,
    embedding    BLOB,                    -- reservado para embeddings vetoriais futuros
    created_at   TEXT NOT NULL DEFAULT (datetime('now'))
    -- SEM FK para sessions: suporta tanto batch (transcription_jobs) quanto realtime
    -- validação de integridade feita na camada de aplicação
);
CREATE INDEX IF NOT EXISTS idx_ai_summaries_session
    ON ai_summaries(session_id, summary_type);

CREATE TABLE IF NOT EXISTS ai_topics (
    id          TEXT PRIMARY KEY,
    session_id  TEXT NOT NULL,
    source_type TEXT NOT NULL CHECK(source_type IN ('batch', 'realtime')),
    topic       TEXT NOT NULL,
    relevance   REAL NOT NULL CHECK(relevance BETWEEN 0.0 AND 1.0),
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_ai_topics_session
    ON ai_topics(session_id);

CREATE TABLE IF NOT EXISTS ai_highlights (
    id            TEXT PRIMARY KEY,
    session_id    TEXT NOT NULL,
    source_type   TEXT NOT NULL CHECK(source_type IN ('batch', 'realtime')),
    start_seconds REAL NOT NULL CHECK(start_seconds >= 0),
    end_seconds   REAL NOT NULL CHECK(end_seconds > start_seconds),
    content       TEXT NOT NULL,
    importance    REAL NOT NULL CHECK(importance BETWEEN 0.0 AND 1.0),
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_ai_highlights_session
    ON ai_highlights(session_id);
```

**Razão para ausência de FK explícita:** sessões batch (`transcription_jobs.id` é TEXT)
e realtime (`realtime_sessions.id` é TEXT) compartilham o mesmo campo `session_id`.
SQLite não suporta FK polimórfica. A integridade é garantida pela camada de aplicação
com validação no `AIRepository`.

---

## 5. Diagrama de Fluxo do Pipeline

```
┌─────────────────────────────────────────────────────────────────────┐
│                        FASE 1 — Infraestrutura                      │
│                                                                     │
│  TranscriptionResult                                                │
│   └── segments: list[Segment]                                       │
│           │                                                         │
│           ▼                                                         │
│  SemanticChunker.chunk()                                            │
│   └── list[SemanticChunk]                                           │
│         chunk_id, session_id, start_sec, end_sec, text, tokens      │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────────┐
│                        FASE 2 — AI Pipeline                         │
│                                                                     │
│  SemanticJobQueue.submit(session_id, chunks)                        │
│   └── SemanticJob (PENDING)                                         │
│           │                                                         │
│           ▼ AsyncRunner (thread separada)                           │
│  SummarizationPipeline.run()                                        │
│   ├── asyncio.gather(*[summarize_chunk(c) for c in chunks],         │
│   │                   limit=2)  ← max_concurrent                    │
│   │       │                                                         │
│   │       ▼ OllamaClient.chat(chunk_prompt)                        │
│   │   chunk_summary → persist ai_summaries(type='chunk')            │
│   │                                                                 │
│   ├── merge_summaries(chunk_summaries)                              │
│   │       │                                                         │
│   │       ▼ OllamaClient.chat(merge_prompt)                        │
│   │   intermediate_summary → persist ai_summaries(type='intermediate')│
│   │                                                                 │
│   └── final_summary(intermediate_summaries)                         │
│           │                                                         │
│           ▼ OllamaClient.chat(final_prompt)                        │
│       final_summary → persist ai_summaries(type='final')            │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────────┐
│                        FASE 3 — Topics + Highlights                 │
│                                                                     │
│  TopicExtractor.extract(session_id, final_summary)                  │
│   └── list[Topic] → persist ai_topics                               │
│                                                                     │
│  HighlightExtractor.extract(session_id, chunks)                     │
│   └── list[Highlight] → persist ai_highlights                       │
│                                                                     │
│  AIRepository.insights_ready(session_id) → True                     │
│  Qt signal: InsightsReadyEvent(session_id)                          │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────────┐
│                        FASE 4 — Insights UI                         │
│                                                                     │
│  InsightsPanel (QWidget)                                            │
│   ├── Estado: "Não processado" / "Processando X%" / "Pronto"        │
│   ├── Resumo (QTextEdit renderizando markdown)                       │
│   ├── Tópicos (chips com relevância visual)                         │
│   └── Highlights (lista com timestamp clicável)                     │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘
```

---

## 6. Interfaces Principais (Fase 1 — para referência)

### `app/llm/base.py` — Protocol future-ready

```python
from typing import AsyncIterator, Protocol, runtime_checkable

@runtime_checkable
class LLMProvider(Protocol):
    async def chat(self, prompt: str, *, model: str | None = None) -> str: ...
    async def chat_stream(self, prompt: str) -> AsyncIterator[str]: ...
    async def is_available(self) -> bool: ...
```

### `app/llm/ollama_client.py`

```python
class OllamaClient:
    def __init__(self, base_url: str, model: str, timeout: float = 120.0) -> None: ...
    async def chat(self, prompt: str, *, model: str | None = None) -> str: ...
    async def chat_stream(self, prompt: str) -> AsyncIterator[str]: ...
    async def is_available(self) -> bool: ...
```

### `app/chunking/chunker.py`

```python
@dataclass
class SemanticChunk:
    chunk_id: str        # f"chunk_{session_id}_{index:03d}"
    session_id: str
    start_seconds: float
    end_seconds: float
    text: str
    token_count: int
    segment_indices: list[int]

class SemanticChunker:
    def __init__(
        self,
        target_tokens: int = 1500,
        max_tokens: int = 2000,
        overlap_tokens: int = 150,
    ) -> None: ...

    def chunk(self, result: TranscriptionResult) -> list[SemanticChunk]: ...
```

### `app/ai_pipeline/semantic_queue.py` (Fase 2)

```python
@dataclass
class SemanticJob:
    id: str
    session_id: str
    source_type: Literal["batch", "realtime"]
    chunks: list[SemanticChunk]
    status: JobStatus = JobStatus.PENDING
    cancel_event: threading.Event = field(default_factory=threading.Event)
    error: str | None = None
    progress: float = 0.0

class SemanticJobQueue:
    """Fila FIFO composta sobre threading.Condition — NÃO herda JobQueue."""
    def submit(self, session_id: str, source_type: str, chunks: list[SemanticChunk]) -> SemanticJob: ...
    def pop(self, timeout: float | None = None) -> SemanticJob | None: ...
    def cancel(self, session_id: str) -> bool: ...
```

---

## 7. Observações de Integração por Fase

### Fase 1 — Sem mudanças comportamentais na UI
- Adicionar campos Ollama em `Settings` (todos com defaults — sem quebra)
- Schema v4: apenas `CREATE TABLE IF NOT EXISTS` + índices → idempotente
- `connection.py`: bloco `if existing < 4:` não faz transformação de dados (tabelas novas)

### Fase 2 — Worker paralelo, não substitui o existente
- `SemanticWorker` segue padrão `QObject + moveToThread` do `JobWorker`
- Usa `AsyncRunner` existente para submeter coroutines ao Ollama
- `NoopSummarizer` pode coexistir temporariamente durante transição

### Fase 3 — Apenas novos repositórios
- `AIRepository` segue padrão `__init__(conn: sqlite3.Connection)`
- Importar `get_connection()` do `app.database.connection` existente

### Fase 4 — UI extensível
- `InsightsPanel` é adicionado à sessão de visualização — não modifica `main_window.py` estruturalmente
- Novos signals Qt emitidos pelo `SemanticWorker` são conectados ao `InsightsPanel`

---

## 8. Riscos e Mitigações

| Risco | Mitigação |
|---|---|
| Ollama não disponível localmente | `is_available()` retorna False; UI exibe estado "Ollama offline" sem crashar |
| LLM retorna JSON malformado | Parser com `json.loads` + fallback regex; nunca levanta exceção não tratada para a UI |
| OOM com qwen3:14b em chunks grandes | `max_tokens = 2000` no chunker; `max_concurrent = 2` no pipeline |
| Migration v4 em DB com dados legados | Tabelas novas — zero risco de perda de dados. `CREATE TABLE IF NOT EXISTS` é idempotente |
| `session_summaries` (v3 stub) vs novas tabelas | Manter `session_summaries` intacta; novas tabelas são aditivas |
| UI travada durante processamento | Todo I/O LLM roda em `AsyncRunner` thread; signals Qt para atualizar UI |

---

## 9. Próximos Passos

- [ ] **Aprovação deste plano**
- [ ] Fase 1: `app/llm/`, `app/chunking/`, migration v4, campos Settings
- [ ] `/verify` Fase 1: `pytest tests/test_chunking.py tests/test_ollama_client.py -v`
- [ ] Fase 2: `app/ai_pipeline/`, `app/prompts/`, substituir `NoopSummarizer`
- [ ] `/verify` Fase 2: `pytest tests/test_summarization.py -v`
- [ ] Fase 3: `app/semantic/`, `app/repositories/ai_repository.py`
- [ ] `/verify` Fase 3: `pytest tests/test_semantic/ -v`
- [ ] Fase 4: `app/ui/insights_panel.py` + integração
- [ ] `/verify` Fase 4: teste manual + `pytest tests/test_ui/test_insights_panel.py`
