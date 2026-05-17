# Arquitetura — TranscreveAI

## O que é

**TranscreveAI** é uma aplicação desktop local-first para transcrição automática de áudio e vídeo usando modelos Whisper. Toda a computação ocorre localmente — nenhum dado é enviado para servidores externos.

---

## Visão Geral

A aplicação é organizada em camadas desacopladas. Cada camada se comunica apenas com a camada adjacente via interfaces bem definidas, facilitando trocas e testes unitários.

```
┌────────────────────────────────────┐
│         UI Layer (PySide6)         │  QMainWindow + QThread
│  main_window.py  ←  Qt Signals     │
└──────────────┬─────────────────────┘
               │ Qt signals / slots
               ▼
┌────────────────────────────────────┐
│       Worker Layer                 │  JobQueue + JobWorker (QThread)
│  qt_worker.py   job_queue.py       │  Ponte entre UI e pipeline Python
└──────────────┬─────────────────────┘
               │ chamadas diretas
               ▼
┌────────────────────────────────────┐
│       Transcription Pipeline       │  OfflinePipeline + RealtimePipeline
│  pipeline.py  realtime_pipeline.py │
└──┬───────┬──────────┬──────────────┘
   │       │          │
   ▼       ▼          ▼
Engine   VAD      Diarizer
(faster- (Silero) (WhisperX /
 whisper)          pyannote)
   │
   ├──▶ Exports (TXT, MD, JSON, SRT, VTT)
   └──▶ Repositories (SQLite via WAL mode)
```

---

## Camadas em detalhe

### UI Layer — `app/ui/`

- **`main_window.py`**: janela principal com tabela de jobs (drag & drop), painel de log, controles de configuração, aba de tempo real e aba de histórico. Toda atualização de UI acontece via `@Slot(object)` conectados a sinais Qt — nunca diretamente do worker thread.
- **`styles/dark.qss`**: tema escuro Catppuccin Mocha via Qt Style Sheets.

**Sinais recebidos da worker:**

| Sinal | Payload | Descrição |
|---|---|---|
| `progress` | `ProgressEvent` | Atualiza barra + etapa |
| `status_changed` | `JobStatusEvent` | Atualiza cor e texto do status |
| `segment` | `SegmentEvent` | Exibe trecho transcrito em tempo real |
| `finished` | — | Worker terminou todos os jobs |

### Worker Layer — `app/workers/`

- **`job_queue.py`**: fila FIFO thread-safe usando `threading.Condition`. Suporta `pop(timeout)`, `cancel(id)` e `close()` (com `notify_all()` para desbloquear threads em espera).
- **`qt_worker.py`**: `JobWorker(QObject)` roda em `QThread`. Loop principal: aguarda job na fila, chama a pipeline e emite sinais Qt ao final de cada etapa.

### Core — `app/core/`

- **`events.py`**: dataclasses tipadas para comunicação worker↔UI (`ProgressEvent`, `JobStatusEvent`, `SegmentEvent`). `JobStatus` e `PipelineStage` são os únicos tipos de status no sistema.
- **`config.py`**: `AppSettings` lê `.env` via `pydantic-settings`. Centraliza diretórios de saída, modelo padrão, device, etc.
- **`runtime.py`**: detecta GPU NVIDIA (PyTorch CUDA), FFmpeg e versão do Python na inicialização.

### Transcription Pipeline — `app/transcription/`

- **`pipeline.py`** (`OfflinePipeline`): fluxo completo para arquivo:
  1. `ffprobe` — lê metadados (duração, codec, canais)
  2. `ffmpeg` — extrai áudio mono 16 kHz WAV temporário
  3. `faster-whisper` — transcrição com VAD Silero integrado
  4. WhisperX alignment (opcional) — alinhamento por palavra
  5. WhisperX diarization (opcional) — "quem fala quando"
  6. Exportação dos formatos selecionados
  7. Persistência no SQLite
- **`realtime_pipeline.py`**: captura microfone em chunks, aplica VAD e transcreve incrementalmente.
- **`schemas.py`**: `TranscriptionResult`, `Segment`, `MediaInfo`, `TranscriptionParams` — tipos compartilhados entre pipeline e exportadores.

### Exports — `app/exports/`

Cada formato tem seu próprio módulo:

| Módulo | Formato | Descrição |
|---|---|---|
| `txt_exporter.py` | TXT | Texto corrido |
| `md_exporter.py` | MD | Markdown com timestamps `[HH:MM:SS]` |
| `json_exporter.py` | JSON | Estrutura completa com metadados e segmentos |
| `srt_exporter.py` | SRT | Legendas para VLC, DaVinci Resolve, etc. |
| `vtt_exporter.py` | VTT | Legendas para `<video>` HTML5 |

A função `export(result, fmt, output_path)` em `__init__.py` despacha para o módulo correto.

### Database — `app/database/`

- SQLite com WAL mode para acesso concorrente seguro.
- Tabelas: `media_files`, `transcription_jobs`, `segments`.
- `connection.py`: singleton de conexão com `row_factory = sqlite3.Row`.
- `migrations.py`: DDL aplicado na inicialização (`CREATE TABLE IF NOT EXISTS`).

---

## Tecnologias

| Tecnologia | Função | Versão testada |
|---|---|---|
| **Python** | Linguagem principal | 3.12.x |
| **PySide6** | UI Qt6 bindings | 6.7+ |
| **faster-whisper** | Motor ASR (CTranslate2) | 1.0.3+ |
| **CTranslate2** | Backend de inferência (float16 / int8) | — |
| **PyTorch** | CUDA runtime para GPU | 2.5.1+cu121 |
| **Silero VAD** | Detecção de atividade de voz | integrado ao faster-whisper |
| **FFmpeg** | Probe e extração de áudio | qualquer versão recente |
| **SQLite** | Banco de dados local (WAL) | built-in Python |
| **WhisperX** | Alinhamento por palavra + diarização | opcional |
| **pyannote.audio** | Diarização (speaker separation) | opcional |
| **pydantic-settings** | Configuração via .env | 2.x |

---

## Fluxo de transcrição de arquivo

```
Usuário adiciona arquivo (drag & drop ou Ctrl+O)
          │
          ▼
TranscriptionJob criado (UUID, status=PENDING)
          │
          ▼
JobQueue.push(job)
          │
          ▼
JobWorker.pop() — thread separada
          │
          ▼
OfflinePipeline.run(job, is_cancelled)
    ├─ ffprobe → MediaInfo
    ├─ ffmpeg → WAV temp 16kHz mono
    ├─ faster-whisper.transcribe() ←── emite ProgressEvent por chunk
    ├─ [WhisperX align]   (se solicitado)
    ├─ [WhisperX diarize] (se solicitado)
    ├─ export(resultado, formatos) → arquivos em subpasta
    └─ DB.insert(segments, job)
          │
          ▼
JobWorker emite status_changed(COMPLETED)
          │
          ▼
MainWindow._ao_status() atualiza tabela (UI thread)
```

---

## Fluxo de fechamento (closeEvent)

Para evitar travamento ao fechar:

1. Cancela todos os jobs ativos → pipeline para no próximo checkpoint `is_cancelled()`
2. Chama `worker.stop()` → seta `_stop = True`
3. Chama `queue.close()` → `notify_all()` desbloqueia qualquer `pop()` em espera
4. Chama `thread.quit()` → pede encerramento do loop Qt da thread
5. `thread.wait(5000)` — aguarda até 5 segundos
6. Se ainda rodando: `thread.terminate()` + `thread.wait(2000)`

---

## Capacidades

| Capacidade | Status |
|---|---|
| Transcrição offline GPU (CUDA float16) | ✅ |
| Transcrição offline CPU (int8) | ✅ |
| Modelos: tiny, base, small, medium, large-v2, large-v3, distil-large-v3 | ✅ |
| Detecção automática de idioma | ✅ |
| Exportação TXT, MD, JSON, SRT, VTT | ✅ |
| Histórico persistente SQLite | ✅ |
| Fila de jobs com cancelamento | ✅ |
| Tempo real via microfone | ✅ |
| Diarização (quem está falando) | ⚡ Opcional (WhisperX + pyannote) |
| Alinhamento por palavra | ⚡ Opcional (WhisperX) |
| Captura loopback (áudio do sistema) | ⚡ Opcional (soundcard) |

---

## Decisões de design (ADR resumido)

**Por que faster-whisper e não openai-whisper?**
4–5× mais rápido, suporte nativo a CUDA float16 e CPU int8, VAD Silero integrado. O `openai-whisper` usa PyTorch diretamente sem otimizações de inferência.

**Por que QThread e não asyncio?**
PySide6 e Qt têm seu próprio sistema de event loop. Misturar `asyncio` com Qt exige adaptadores complexos. QThread + sinais/slots é a solução idiomática e bem testada.

**Por que SQLite?**
Aplicação desktop local-first sem servidor. SQLite WAL mode suporta leitura/escrita concorrente sem bloqueios perceptíveis para o volume de dados de transcrição.

**Por que exportação em subpasta?**
Cada job gera múltiplos arquivos (até 5 formatos). Agrupar em `<nome>_<job_id[:8]>/` evita poluição de diretórios e facilita localizar todos os arquivos de uma transcrição.

```text
+-------------------+
|       UI          |  PySide6 (QMainWindow, signals/slots)
|   MainWindow      |
+----------+--------+
           |
           |  emits/consumes events
           v
+----------+--------+
|     Workers       |  JobQueue + QThread + JobWorker
|  Qt <-> pipeline  |
+----------+--------+
           |
           v
+----------+--------+
|    Pipeline       |  OfflinePipeline -> ffprobe -> ffmpeg -> engine -> diarizer
+----------+--------+
           |
           +--> Engine (faster-whisper / CTranslate2)
           +--> VAD (Silero via faster-whisper)
           +--> Diarizer (WhisperX/pyannote, opcional)
           +--> Exports (TXT, MD, JSON, SRT, VTT)
           +--> Repositories (SQLite)
```

## Decisoes (ADR resumido)

### 1. Engine ASR: faster-whisper como canonico
- 4x-5x mais rapido que `openai-whisper`.
- CUDA `float16` (NVIDIA) e CPU `int8` (fallback) sao first-class.
- VAD Silero integrado via `vad_filter=True`.
- WhisperX entra **apenas** como pos-processamento (alinhamento por palavra mais preciso
  e diarizacao). Nao reexecutamos ASR para evitar duplicacao.

### 2. UI nunca bloqueia
- `JobWorker(QObject)` vive numa `QThread` dedicada (`moveToThread`).
- Comunicacao por signals tipados que carregam `dataclass`/`Pydantic` (eventos).
- Cancelamento por `threading.Event` consultado entre estagios do pipeline.

### 3. Audio canonico = WAV PCM s16le mono 16 kHz
- Garante compatibilidade Whisper + Silero VAD.
- Extracao isolada em `app.ffmpeg.extract` (testavel via fakes).

### 4. SQLite com schema idempotente
- `CREATE TABLE IF NOT EXISTS ...`; sem migracoes ainda (`SCHEMA_VERSION = 1`).
- Transacoes explicitas em `SegmentRepository.save_result`.
- WAL ativado para evitar contencao entre worker e UI.

### 5. Configuracoes
- `pydantic-settings` carrega `.env` + envvars com prefixo `TRANSCREVEAI_`.
- Sem caminhos absolutos hardcoded; data dir default = `~/.transcreveai`.

### 6. Tempo real
- MVP: janela fixa (`window_seconds`) com VAD do faster-whisper, sem retencao de contexto
  entre janelas (trade-off de simplicidade vs precisao).
- Microfone via `sounddevice` (PortAudio). Loopback Windows via `soundcard` (extra opcional).
- Para producao: trocar por VAD Silero standalone + reaproveitamento de contexto + emissao
  de "parcial -> final" quando estabilizado.

### 7. Diarizacao opcional
- Requer `huggingface_token` + aceite dos modelos pyannote.
- Falha de diarizacao **nao quebra o job** - apenas loga e prossegue.

### 8. Compatibilidade Python
- Suporte oficial: **3.11 e 3.12**.
- Python 3.13/3.14: `ctranslate2` ainda nao publica wheels => incompativel.

## Dependencias de runtime

| Componente | Min | Notas |
|---|---|---|
| Python | 3.11 | 3.12 ok; 3.13+ nao |
| FFmpeg | recente | precisa de `ffmpeg` e `ffprobe` no PATH |
| PyTorch | 2.2+ | instalar com indice CUDA para GPU |
| ctranslate2 | 4.x | dep transitiva de faster-whisper |
| CUDA Toolkit | 12.x | drivers >= 525 |

## Riscos conhecidos

- **Memoria GPU**: `large-v3` em float16 consome ~6 GB. RTX 4050 com 6 GB pode estourar
  com diarizacao + alinhamento simultaneamente. Use `int8_float16` ou caia para CPU.
- **WASAPI loopback**: `soundcard` pode falhar em drivers exoticos. Sem fallback portavel.
- **Smart App Control no Windows**: pode bloquear DLLs novas de PyTorch/ctranslate2 ate ganharem reputacao.

## Proximos ADRs

- Persistencia incremental de segmentos durante o job (atualmente: bulk no fim).
- Estrategia de retencao de contexto no realtime.
- Multi-worker concorrente (max_concurrent_jobs > 1) + locking de GPU.
- Sumarizacao via LLM local.
