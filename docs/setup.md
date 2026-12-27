# Instalação e configuração

Use Python 3.11 ou 3.12 com SQLite FTS5 e uma sessão gráfica para abrir a janela. O programa chama `ffmpeg` e `ffprobe` pelo PATH. Para a transcrição de arquivos, uma CPU basta.

## Windows

No PowerShell, instale os componentes que faltarem e reabra o terminal.

```powershell
winget install --id Python.Python.3.12 -e
winget install --id Gyan.FFmpeg -e
winget install --id Git.Git -e
```

## Linux

Em Debian ou Ubuntu com Python 3.11 ou 3.12 disponível, instale as bibliotecas do sistema.

```bash
sudo apt-get update
sudo apt-get install git ffmpeg libportaudio2 libegl1 libgl1 libxkbcommon0 libxcb-cursor0 python3-venv
```

Se a versão padrão do Python for diferente, o uv pode instalar o interpretador compatível. Em outras distribuições, procure os pacotes equivalentes de FFmpeg, PortAudio e Qt.

## Ambiente do projeto

Siga os [comandos do README](../README.md#como-executar). Com o ambiente virtual ativo, verifique as dependências antes de abrir o aplicativo.

```sh
python scripts/verify_env.py
python -m app.main
```

O diagnóstico distingue falhas no ambiente básico de avisos sobre microfone e componentes opcionais. Não é necessário configurar chaves para transcrever localmente.

Para ajustar os padrões, copie `.env.example` para `.env` na raiz do clone. No PowerShell use `Copy-Item .env.example .env`. No Bash use `cp .env.example .env`. Preserve o arquivo se ele já existir. Execute o programa nessa pasta e reinicie após alterações manuais.

| Campo | Efeito |
| --- | --- |
| `TRANSCREVEAI_MODEL` | Modelo de arquivos, inicialmente `turbo` |
| `TRANSCREVEAI_DEVICE` | `auto`, `cpu` ou `cuda` |
| `TRANSCREVEAI_LANGUAGE` | Código como `pt` ou vazio para detectar |
| `TRANSCREVEAI_MODELS_DIR` | Diretório de download do Whisper. Vazio usa o cache padrão do Hugging Face |
| `TRANSCREVEAI_DATA_DIR` | Diretório do histórico, temporários, logs e exportações. Vazio usa `~/.transcreveai` |
| `TRANSCREVEAI_ALLOW_CLOUD` | Permissão global de nuvem. O padrão é `false` |
| `TRANSCREVEAI_AUTO_INSIGHTS` | Inicia insights após transcrever um arquivo. O padrão é `false` |

## Recursos opcionais

Com uv, mantenha os complementos desejados na execução, por exemplo `uv run --locked --extra ai --extra loopback transcreve-ai`. Com pip, instale no ambiente do projeto com `python -m pip install -e ".[ai,loopback]"` e execute `python -m app.main`.

| Complemento | Configuração |
| --- | --- |
| `loopback` | Usa SoundCard e o dispositivo de saída padrão. O suporte depende do driver e do sistema de áudio |
| `diarization` | Usa pyannote.audio com PyTorch. Aceite as condições do [Community-1](https://huggingface.co/pyannote/speaker-diarization-community-1) e configure `HUGGINGFACE_TOKEN` com acesso de leitura |
| `ai` | Instala o cliente Gemini. Defina `TRANSCREVEAI_ALLOW_CLOUD=true`, `GEMINI_API_KEY`, `TRANSCREVEAI_LLM_PROVIDER=gemini` e um modelo disponível para sua conta |
| `cloud` | Instala os clientes Deepgram e Groq. Para Ultra Realtime, habilite a nuvem e configure `DEEPGRAM_API_KEY`. Groq é um adaptador Python para arquivos, sem controle na interface |

**Ollama local** usa HTTP e dispensa complementos Python. Com o servidor em execução, baixe o modelo configurado, por exemplo `ollama pull qwen3:14b`. Para usar o modelo menor, rode `ollama pull qwen3:8b` e selecione-o em Configurações. A escolha do modelo de insights é gravada no `.env` da pasta de execução. Um servidor Ollama remoto requer HTTPS e autorização de nuvem.

**GPU NVIDIA** requer um ambiente com PyTorch capaz de detectar a GPU e bibliotecas CUDA e cuDNN compatíveis com o CTranslate2 instalado. Consulte as instruções de [PyTorch](https://pytorch.org/get-started/locally/) e [faster-whisper](https://github.com/SYSTRAN/faster-whisper#gpu) para sua plataforma. A ausência de GPU detectável direciona a interface para CPU.

## Dados e diagnóstico

- Mantenha o `.env`, o banco e arquivos de mídia fora do controle de versão.
- Para fazer backup, feche o aplicativo e copie o diretório de dados. Preserve uma cópia antes de atualizar versões antigas.
- Os logs podem conter nomes e caminhos de arquivos. Revise-os antes de abrir uma issue.
- O complemento de diarização traz Pillow via Matplotlib. A versão 13.0.0 no arquivo de dependências tem o [alerta GHSA-rr9w-vmjp-9cg9](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) em ImageMath. O TranscreveAI não chama essa operação. Instale o complemento apenas se precisar da identificação de falantes.
