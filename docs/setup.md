# Setup - TranscreveAi (Windows 11)

## 1. Pre-requisitos

### Python 3.11 ou 3.12

A stack (`faster-whisper` -> `ctranslate2`, `PyTorch`) **nao tem wheels** para Python 3.13+
no momento. **Nao use Python 3.14**, mesmo que esteja no PATH.

Instale Python 3.12 oficial:
- https://www.python.org/downloads/release/python-3127/
- Marque "Add to PATH" no instalador.

Verifique:
```powershell
py -3.12 --version
```

### FFmpeg + ffprobe

Ja detectado no seu ambiente (instalado via `yt-dlp.FFmpeg` no WinGet). Se nao tiver:
```powershell
winget install Gyan.FFmpeg
```

Verifique:
```powershell
ffmpeg -version
ffprobe -version
```

### NVIDIA + CUDA (opcional, mas recomendado)

Seu hardware: **RTX 4050 Laptop**. Driver CUDA 13.2 detectado (compatibilidade backward
com runtime 12.x). Use **PyTorch cu121** (suportado oficialmente):

> O driver 595+ aceita CUDA runtime <= 12.x. `ctranslate2 4.x` espera cuDNN 8/9 + CUDA 12.

## 2. Setup do projeto

```powershell
cd D:\Projetos\AWS\TranscreveAi

# Criar venv com 3.12 (NAO 3.14)
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1

# Pip atualizado
python -m pip install --upgrade pip wheel setuptools

# PyTorch com CUDA 12.1 (RTX 4050)
pip install torch --index-url https://download.pytorch.org/whl/cu121

# Para CPU-only, pule o passo acima e instale o torch normal:
# pip install torch

# Projeto
pip install -e ".[dev]"

# Extras opcionais
pip install -e ".[loopback]"      # audio do sistema (Windows)
pip install -e ".[whisperx,diarization]"  # alinhamento + diarizacao
pip install -e ".[ai]"            # FAISS (busca semantica futura)
```

## 3. Configuracao

```powershell
Copy-Item .env.example .env
notepad .env
```

Edite o `.env` se precisar (todos os campos sao opcionais).

Para diarizacao:
1. Crie conta em https://huggingface.co.
2. Aceite os termos do modelo `pyannote/speaker-diarization-3.1`.
3. Gere um token em https://huggingface.co/settings/tokens.
4. Cole em `HUGGINGFACE_TOKEN=` no `.env`.

## 4. Executar

```powershell
# UI desktop
python -m app.main

# Smoke test (sem GPU/modelo - so exporta dados sinteticos):
pytest -q
```

## 5. Troubleshooting

### "ctranslate2 nao encontrado" ou erro de wheel
Voce esta em Python 3.13+. Volte para 3.12.

### "Could not load library cudnn..."
Instale o `cudnn` compativel ou rode em CPU:
```powershell
$env:TRANSCREVEAI_DEVICE = "cpu"
$env:TRANSCREVEAI_COMPUTE_TYPE = "int8"
```

### "FFmpeg ausente" na UI
Reinicie o terminal apos instalar FFmpeg para o PATH atualizar.

### Smart App Control bloqueando DLLs (Windows 11)
Sintoma: `dotnet`/Python travam em "loading model" sem erro visivel.
Workaround documentado em [`whisper-desktop`/troubleshooting](architecture.md). 
Como ultimo recurso, rode dentro de container.

### "DiarizationUnavailableError: token nao configurado"
Defina `HUGGINGFACE_TOKEN` no `.env` ou desmarque diarizacao na UI.

### Memoria GPU insuficiente
Troque `compute_type` para `int8_float16` ou use o modelo `distil-large-v3`.
