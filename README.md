# TranscreveAI

Plataforma desktop **local-first** de transcrição automática com Whisper. Interface gráfica em **PySide6**, motor de IA em **faster-whisper** (CTranslate2), pré-processamento de áudio com **Silero VAD** e **FFmpeg**. Diarização e alinhamento por palavra disponíveis via **WhisperX** (extras opcionais).

Foco: máxima performance local em GPU NVIDIA (CUDA + float16), com fallback seguro para CPU (int8). **Nenhum áudio sai da máquina por padrão.**

---

## Funcionalidades

- **Transcrição offline** de arquivos de áudio e vídeo (mp4, mkv, avi, mp3, wav, m4a, flac…)
- **Fila de jobs** com progresso em tempo real, cancelamento e histórico persistente
- **Diarização opcional** (identifica "quem está falando") via WhisperX / pyannote
- **Exportação em múltiplos formatos:** TXT, Markdown, JSON, SRT e VTT
- **Tempo real híbrido (local/cloud)** com providers plugáveis e 5 perfis operacionais (Economy → Ultra Realtime). Veja [docs/hybrid-realtime.md](docs/hybrid-realtime.md).
- **Histórico** completo em SQLite (WAL mode)
- **UI responsiva:** a interface nunca trava — processamento em QThread dedicado
- **Drag & drop** de arquivos direto na tabela de jobs

---

## Pré-requisitos

| Componente | Versão mínima |
|---|---|
| Python | **3.11 ou 3.12** (3.13+ sem suporte stable no ctranslate2) |
| FFmpeg + ffprobe | qualquer versão recente no `PATH` |
| GPU NVIDIA (opcional) | drivers CUDA 12.x — muito recomendado para velocidade |
| Token Hugging Face | apenas para diarização pyannote |

> **Instalação do FFmpeg no Windows:**
> ```powershell
> winget install yt-dlp.FFmpeg
> ```

---

## Instalação (Windows / PowerShell)

```powershell
# 1. Clone o repositório
git clone https://github.com/SEU_USUARIO/TranscreveAI.git
cd TranscreveAI

# 2. Crie o ambiente virtual (use Python 3.11 ou 3.12)
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1

# 3. Atualize o pip
python -m pip install --upgrade pip

# 4. Instale o PyTorch com CUDA (para GPU NVIDIA). Pule se for CPU-only.
pip install torch --index-url https://download.pytorch.org/whl/cu121

# 5. Instale o projeto
pip install -e .

# 6. (Opcional) Extras: diarização, WhisperX, captura de áudio do sistema
pip install -e ".[whisperx,diarization,loopback]"

# 7. Configure o ambiente
Copy-Item .env.example .env
# Edite .env para ajustar caminhos, token HF, etc.
```

---

## Executar

**Opção A — lançador visual (duplo clique):**  
`TranscreveAI.bat`

**Opção B — PowerShell:**
```powershell
.\.venv\Scripts\python.exe -m app.main
```

O primeiro uso baixa automaticamente o modelo Whisper selecionado (large-v3 ~3 GB). Os modelos ficam em `~/.cache/huggingface/hub/`.

---

## Estrutura do projeto

```
TranscreveAI/
├── app/
│   ├── core/          # Eventos, configurações, runtime detection
│   ├── database/      # SQLite + migrações
│   ├── exports/       # TXT, MD, JSON, SRT, VTT
│   ├── transcription/ # Pipeline Whisper, VAD, schemas
│   ├── ui/            # PySide6: main_window, estilos
│   └── workers/       # QThread, JobQueue
├── docs/              # Documentação técnica
├── scripts/           # Utilitários de desenvolvimento
├── tests/             # Testes unitários (pytest)
├── MANUAL.md          # Manual do usuário em pt-BR
├── pyproject.toml
└── TranscreveAI.bat   # Lançador Windows
```

---

## Testes

```powershell
pytest
```

---

## Documentação adicional

| Documento | Conteúdo |
|---|---|
| [MANUAL.md](MANUAL.md) | Manual completo do usuário em pt-BR |
| [docs/architecture.md](docs/architecture.md) | Arquitetura, tecnologias e fluxos de dados |
| [docs/setup.md](docs/setup.md) | Instalação detalhada (CUDA, FFmpeg, tokens HF) |

---

## Limitações conhecidas (MVP)

- **Python 3.14:** não suportado (ctranslate2 sem wheels). Use Python 3.11 ou 3.12.
- **Captura loopback (áudio do sistema):** requer o extra `loopback` e pode variar conforme driver de áudio.
- **Diarização:** requer token do Hugging Face e aceite dos termos dos modelos pyannote.
- **Tempo real:** usa chunking com VAD; latência varia conforme modelo. `distil-large-v3` recomendado.

---

## Licença

MIT — veja [LICENSE](LICENSE).
