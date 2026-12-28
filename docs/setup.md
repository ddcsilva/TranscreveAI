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

Siga os [comandos do README](../README.pt-BR.md#como-começar). Com o ambiente virtual ativo, verifique as dependências antes de abrir o aplicativo.

```sh
python scripts/verify_env.py
python -m app.main
```

O diagnóstico distingue falhas no ambiente básico de avisos sobre microfone e componentes opcionais. Não é necessário configurar chaves para transcrever localmente.

Para ajustar os padrões, copie `.env.example` para `.env` na raiz do clone. No PowerShell use `Copy-Item .env.example .env`. No Bash use `cp .env.example .env`. Preserve o arquivo se ele já existir. Execute o programa nessa pasta e reinicie após alterações manuais. Um campo alterado em **Ajustes** passa a valer sobre o `.env` até você usar **Restaurar padrões**.

| Campo | Efeito |
| --- | --- |
| `TRANSCREVEAI_MODEL` | Modelo de arquivos, inicialmente `turbo` |
| `TRANSCREVEAI_DEVICE` | `auto`, `cpu` ou `cuda` |
| `TRANSCREVEAI_LANGUAGE` | Código como `pt` ou vazio para detectar |
| `TRANSCREVEAI_MODELS_DIR` | Pasta dos modelos Whisper e da subpasta `diarization`. Vazio usa os caches padrão |
| `TRANSCREVEAI_DATA_DIR` | Diretório do histórico, temporários, logs e exportações. Vazio usa `~/.transcreveai` |
| `TRANSCREVEAI_ALLOW_CLOUD` | Permissão global de nuvem. O padrão é `false` |
| `TRANSCREVEAI_AUTO_INSIGHTS` | Inicia insights após transcrever um arquivo. O padrão é `false` |

## Recursos opcionais

Com uv, mantenha os complementos desejados na execução, por exemplo `uv run --locked --extra ai --extra loopback transcreve-ai`. Com pip, instale no ambiente do projeto com `python -m pip install -e ".[ai,loopback]"` e execute `python -m app.main`.

| Complemento | Configuração |
| --- | --- |
| `loopback` | Usa SoundCard e o dispositivo de saída padrão. O suporte depende do driver e do sistema de áudio |
| `diarization` | Executa o sherpa-onnx em CPU. Ative **Separar as vozes** em Ajustes |
| `gpu` | Instala cuBLAS 12 no Linux x86-64 para o reconhecimento de fala com NVIDIA |
| `ai` | Instala o cliente Gemini. Defina `TRANSCREVEAI_ALLOW_CLOUD=true`, `GEMINI_API_KEY`, `TRANSCREVEAI_LLM_PROVIDER=gemini` e um modelo disponível para sua conta |
| `cloud` | Instala os clientes Deepgram e Groq. Para o perfil **Deepgram, na nuvem**, habilite a nuvem e configure `DEEPGRAM_API_KEY`. Groq é um adaptador Python para arquivos, sem controle na interface |

**Ollama local** usa HTTP e dispensa complementos Python. Com o servidor em execução, baixe o modelo configurado, por exemplo `ollama pull qwen3:14b`. Para usar menos memória, rode `ollama pull qwen3:1.7b` ou `ollama pull qwen3:8b` e selecione-o em Ajustes. A escolha do modelo de insights é gravada no `.env` da pasta de execução. Um servidor Ollama remoto requer HTTPS e autorização de nuvem.

**GPU NVIDIA** requer um driver compatível com CUDA 12. A detecção usa o CTranslate2 e verifica se o cuBLAS está disponível. No Windows, disponibilize o cuBLAS 12 no sistema. O modo automático usa CPU se a GPU estiver indisponível. Para conferir o dispositivo no Linux x86-64, execute `uv run --locked --extra gpu python scripts/verify_env.py`.

**Diarização local** usa dois modelos públicos distribuídos pelo [sherpa-onnx](https://k2-fsa.github.io/sherpa/onnx/speaker-diarization/index.html). No primeiro uso, o aplicativo baixa cerca de 47 MB e confere os hashes SHA-256. O cache padrão é `~/.cache/transcreveai/diarization`. O áudio permanece no computador. Para preparar o cache antes de trabalhar sem internet, execute os comandos abaixo.

```sh
uv run --locked --extra diarization python -m app.diarization.models
uv run --locked --extra diarization transcreve-ai
```

Se você usava a versão anterior com pyannote.audio, sincronize o ambiente com `uv sync --locked --extra diarization`, incluindo os demais extras que deseja manter. O aplicativo deixou de usar `HUGGINGFACE_TOKEN`. A troca de biblioteca removeu a dependência indireta do Pillow associada ao [alerta GHSA-rr9w-vmjp-9cg9](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9).

## Dados e diagnóstico

- Mantenha o `.env`, o banco e arquivos de mídia fora do controle de versão.
- Para fazer backup, feche o aplicativo e copie o diretório de dados. Preserve uma cópia antes de atualizar versões antigas.
- Os logs podem conter nomes e caminhos de arquivos. Revise-os antes de abrir uma issue.

## Atualização e recuperação

1. Feche o aplicativo. Copie o diretório de dados, incluindo eventuais arquivos WAL, e as pastas de gravação que estiverem em outros discos.
2. Atualize a instalação e mantenha os extras desejados. Para gravar duas fontes, rode `uv run --locked --extra loopback transcreve-ai`. O sistema precisa oferecer o monitor da saída de áudio padrão.
3. A primeira abertura de um histórico anterior cria uma cópia `transcreveai.sqlite3.vN-*.bak` ao lado do banco. Reserve espaço para essa cópia e para o áudio. Se a atualização falhar, preserve os arquivos e confira o espaço livre e as permissões.
4. Para restaurar, feche o programa, preserve o diretório atual em separado e use uma pasta de dados vazia. Coloque nela uma cópia do backup com o nome `transcreveai.sqlite3`. Aponte `TRANSCREVEAI_DATA_DIR` para essa pasta. Não misture arquivos WAL de bancos diferentes nem abra o banco migrado com versões antigas.

A cópia do SQLite contém texto e referências a mídias. Ela não contém as gravações. Preserve a estrutura e os caminhos das bibliotecas. Arquivos restaurados em outro disco podem precisar de verificação manual. Para dados confidenciais, use um local privado e protegido pelo sistema operacional.
