# Arquitetura Hibrida Realtime (Local/Cloud)

Documento de referencia da evolucao do TranscreveAi para uma arquitetura
**hibrida** de transcricao em tempo real, com providers plugaveis e perfis
operacionais. Mantida em portugues seguindo o padrao do repositorio.

## Objetivos

1. Baixa latencia (target P50 < 1.5 s no perfil Balanced em RTX 4050).
2. Privacidade por padrao: cloud **opt-in** explicito.
3. Providers plugaveis (Local | Deepgram | Groq) atras de uma interface comum.
4. UI nao bloqueante (Qt threads / asyncio em thread dedicada).
5. Persistencia incremental dos segmentos parciais e finais.

## Visao geral

```
+-----------+   PCM float32   +-----------------+   TranscriptEvent   +-------------+
|  Captura  |---------------->|   Provider RT   |-------------------->| Stabilizer  |
| (sound...)|                 | (local|deepgram)|                     |  (dedupe)   |
+-----------+                 +-----------------+                     +------+------+
                                                                             |
                                                                  SegmentEvent v
                                                              +--------------+--------------+
                                                              |                             |
                                                              v                             v
                                                         UI (Qt slot)              RealtimeRepository
                                                                                   (SQLite v2)
```

Pos-processamento (qualidade premium ou diarizacao) pode rodar via
`BatchProvider` (ex.: Groq Whisper Turbo) sobre o WAV gravado da sessao,
de forma assincrona, sem bloquear a captura.

## Providers

| Provider          | Tipo      | Latencia    | Rede | Diarizacao | Modelo                           |
|-------------------|-----------|-------------|------|------------|----------------------------------|
| `local`           | Realtime  | ~1-3 s      | Nao  | Nao        | faster-whisper (distil-large-v3) |
| `deepgram`        | Realtime  | ~200-500 ms | Sim  | Sim*       | nova-2 (Listen v1, pt-BR)        |
| `groq`            | Batch     | n/a         | Sim  | Nao        | whisper-large-v3-turbo           |

\* requer parametros adicionais ao habilitar diarizacao.

Todos os providers implementam:

- `RealtimeProvider`: `start()`, `feed_audio(np.ndarray float32 mono 16 kHz)`, `stop()`.
- `BatchProvider`: `transcribe_file(path) -> list[TranscriptEvent]`.

A interface comum esta em `app/providers/base.py`. Eventos emitidos sao
`TranscriptEvent(session_id, provider, index, start, end, text, is_partial,
is_final, revision, confidence, speaker, metadata)`.

### Deepgram (Listen v1)

Escolhemos a **v1** porque cobre `pt-BR` com `interim_results=True`,
`smart_format=True` e `punctuate=True`. A v2/Flux atende general-en somente.
Conexao via `AsyncDeepgramClient.listen.v1.connect()`; rodamos o loop
`asyncio` em uma thread dedicada para nao bloquear a UI Qt.

### Groq (pos-processamento)

Usado em modo batch via `client.audio.transcriptions.create(model="whisper-large-v3-turbo",
response_format="verbose_json", timestamp_granularities=["segment"])`.

## Estabilizador

`TranscriptStabilizer` mapeia eventos do provider para `SegmentEvent` da UI:

- Se o `index` ainda nao existe -> aloca novo `global_index`, `revision=0`.
- Se existe e o texto mudou -> incrementa `revision` (UI atualiza o bloco in-place).
- Se ja foi finalizado -> ignora reemissoes (defesa contra ruido do provider).

## Perfis operacionais

Definidos em `app/settings/profiles.py`:

| Perfil               | Provider | Modelo               | Device | chunk | overlap | cloud |
|----------------------|----------|----------------------|--------|-------|---------|-------|
| `economy`            | local    | small                | cpu    | 2.0   | 0.3     | nao   |
| `balanced` (default) | local    | distil-large-v3      | cuda   | 1.5   | 0.3     | nao   |
| `ultra_realtime`     | deepgram | nova-2               | -      | 0.5   | 0.0     | sim   |
| `premium_accuracy`   | local    | large-v3             | cuda   | 3.0   | 0.5     | nao   |
| `offline_safe`       | local    | distil-large-v3      | cuda   | 1.5   | 0.3     | NUNCA |

`offline_safe` impoe `allow_cloud=False` mesmo se o usuario configurou chave.

## Persistencia

Schema **v2** adiciona tres tabelas (migracao idempotente):

- `realtime_sessions(id, profile, provider, model, language, source, started_at, finished_at, status)`
- `realtime_events(id, session_id, seg_index, revision, start_sec, end_sec, text, is_final, confidence, provider, created_at)`
- `provider_runs(id, kind, provider, started_at, finished_at, duration_sec, success, error, metadata_json)`

`RealtimeRepository.session_finals(session_id)` retorna o transcript canonico
(ultima `revision` de cada `seg_index` com `is_final=1`).

## Configuracao

Variaveis novas em `.env`:

```
TRANSCREVEAI_DEFAULT_PROFILE=balanced
TRANSCREVEAI_ALLOW_CLOUD=false
DEEPGRAM_API_KEY=
GROQ_API_KEY=
```

Instalacao com extras cloud:

```powershell
pip install -e ".[cloud]"
```

## Trade-offs conhecidos

- **Local**: sem revisoes (cada chunk vira final). Mais simples, mais lento.
- **Deepgram**: latencia minima, mas exige rede estavel e custo por minuto.
- **Stabilizer**: nao reordena segmentos; assume que o provider entrega em
  ordem temporal (verdade para nova-2 e faster-whisper).
- **SAC (Windows)**: DLLs novas podem ser bloqueadas pelo Smart App Control;
  documentado no MANUAL.

## Como rodar

```powershell
# Local Balanced (default)
python -m app.ui

# Em codigo, escolhendo perfil explicito:
from app.realtime.realtime_pipeline import RealtimePipeline
from app.settings.profiles import Profile

pipeline = RealtimePipeline(
    params=params,
    on_segment=callback,
    source="mic",
    profile=Profile.ULTRA_REALTIME,   # exige DEEPGRAM_API_KEY
    repository=RealtimeRepository(get_connection()),
)
pipeline.start()
```

## Testes

`pytest tests -q` -> 47 testes passando, incluindo:

- providers/local com engine fake (sem GPU)
- providers/deepgram com `_FakeConnection` async
- providers/groq com `_FakeClient`
- stabilizer (dedupe, revisoes, ignora pos-final)
- profile manager (ProviderError ao violar `allow_cloud`)
- realtime repository (start/append/finals)
- migracao de schema v1 -> v2 idempotente
