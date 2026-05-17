# Roadmap - TranscreveAi

## v0.1 - MVP profissional (atual)

- [x] Pipeline offline com faster-whisper + VAD
- [x] CUDA/CPU autoresolucao com fallback seguro
- [x] FFmpeg probe/extract isolados
- [x] Diarizacao opcional via WhisperX (failsafe)
- [x] Exportadores TXT/MD/JSON/SRT/VTT
- [x] SQLite com schema idempotente
- [x] UI PySide6 com fila, progresso, cancelamento, logs e exportacao
- [x] MVP de tempo real (microfone + loopback opcional)
- [x] Testes unitarios para exportadores, schema e buffer
- [x] Documentacao de instalacao e arquitetura

## v0.2 - Confiabilidade e UX

- [ ] Persistencia incremental de segmentos durante o job
- [ ] Retomada de jobs interrompidos (status `RUNNING` no startup -> reprocessar)
- [ ] Watch folders ativos (auto-enfileirar novos arquivos)
- [ ] Multi-worker com lock de GPU
- [ ] Histograma de progresso por estagio
- [ ] Tema claro/escuro alternavel
- [ ] Drag-and-drop de arquivos na UI

## v0.3 - Realtime de producao

- [ ] Silero VAD standalone com janela deslizante
- [ ] Buffer de contexto entre janelas
- [ ] Emissao "parcial -> final" com estabilizacao
- [ ] Indicador visual de nivel de audio
- [ ] Reconhecimento de hotwords para iniciar/parar

## v0.4 - IA assistiva

- [ ] Sumarizacao por LLM local (llama.cpp + GGUF)
- [ ] Indice FAISS com sentence-transformers locais
- [ ] Tag automatica de topicos por segmento
- [ ] Q&A sobre transcricoes (RAG local)

## v0.5 - Conteudo expandido

- [ ] OCR de slides em videos (PaddleOCR / Tesseract)
- [ ] Alinhamento de slides com timestamps de fala
- [ ] Exportacao para Notion / Markdown sync

## v1.0 - Empacotamento

- [ ] Instalador Windows (PyInstaller + Inno Setup)
- [ ] Auto-update via GitHub Releases
- [ ] Assinatura de codigo (mitiga Smart App Control)
- [ ] Pacote portable (zip) com Python embeded

## Backlog tecnico

- [ ] Plugin system para engines/exporters/VADs alternativos
- [ ] CI com matriz Win/Linux + Python 3.11/3.12
- [ ] Cobertura > 80% nos modulos sem IO de modelo
- [ ] Telemetria opt-in (anonima, local-first)
