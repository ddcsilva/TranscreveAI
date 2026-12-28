# TranscreveAI

![TranscreveAI. From speech to text on your computer, with the tagline in Portuguese](docs/images/capa.png)

[![CI](https://github.com/ddcsilva/transcreve-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/ddcsilva/transcreve-ai/actions/workflows/ci.yml)
[![Python 3.11 and 3.12](https://img.shields.io/badge/Python-3.11%20%7C%203.12-57606A?style=flat)](pyproject.toml)
[![License MIT](https://img.shields.io/badge/License-MIT-57606A?style=flat)](LICENSE)

Transcribe a recording or a live meeting on your computer. Click a timestamp to hear what was said, correct the speaker or wording, then export searchable text or subtitles. TranscreveAI is a desktop app with a Brazilian Portuguese interface. It runs **faster-whisper** locally without an API key.

[Download v0.2.0](https://github.com/ddcsilva/transcreve-ai/releases/tag/v0.2.0) · [Getting started](#getting-started) · [Record a meeting](#record-a-meeting) · [User manual in Portuguese](MANUAL.md) · [Português](README.pt-BR.md)

![Library with sessions on the left and the open transcript on the right, showing timestamps, speakers, the highlighted turn being played and audio controls](docs/images/revisao.png)

## Features

- Drop audio or video files on the window, track progress and cancel at any time. Choose a language, normalize volume and enable word timestamps.
- Separate speakers with anonymous labels, even when Whisper groups several voices into one segment. Rename a speaker in one turn or across the session.
- Record the microphone and system output separately, then mute either track or adjust its playback volume. Protect selected recordings from automatic deletion.
- Find files and recordings in a single library. Search matches partial words and file names. Compare saved versions and restore the original. Export again without running recognition a second time.
- Generate summaries, topics and highlights with Ollama or Google Gemini. After an edit, the app flags the previous analysis and waits for you to request an update.

| Export | What you get |
| --- | --- |
| TXT | Plain text for reading and copying |
| Markdown | Meeting notes with timestamps and speakers |
| JSON | Segments, metadata and optional word timestamps |
| SRT and WebVTT | Timed subtitles for media players and websites |

## Tech stack

| Component | Technology | Role |
| --- | --- | --- |
| Desktop | Python, PySide6 | A Qt worker processes files in queue order while the interface stays responsive |
| Audio | FFmpeg, sounddevice, SoundCard | Media decoding, microphone input and optional system audio capture |
| Speech | faster-whisper, CTranslate2, Silero VAD | Local recognition and voice activity detection on CPU or NVIDIA GPU |
| Speaker labels | sherpa-onnx | Optional local diarization using two models verified with SHA-256 |
| History | SQLite FTS5 | Sessions, revisions and full-text search |
| Analysis | asyncio, Ollama, Gemini | Optional language model requests on a separate event loop |

<a id="como-executar"></a>

## Getting started

**Upgrading an existing installation?** Close the app and [back up the database and recording folders](docs/setup.md#atualização-e-recuperação) first. The app creates a database backup before migrating an older history to schema 6. That backup does not include audio.

Install **Python 3.11 or 3.12** with SQLite FTS5, and **FFmpeg** with `ffprobe` on your `PATH`. Linux also needs PortAudio. See the [Windows and Linux setup guide](docs/setup.md) for system packages. Use a graphical desktop session. Choose the wheel or the source installation below.

### Install the stable release

Download the [v0.2.0 Python wheel](https://github.com/ddcsilva/transcreve-ai/releases/download/v0.2.0/transcreve_ai-0.2.0-py3-none-any.whl). Activate a virtual environment and run these commands from the download folder.

```sh
python -m pip install ./transcreve_ai-0.2.0-py3-none-any.whl
transcreve-ai
```

For system audio capture, install the wheel with `python -m pip install "./transcreve_ai-0.2.0-py3-none-any.whl[loopback]"`. The [release page](https://github.com/ddcsilva/transcreve-ai/releases/tag/v0.2.0) includes checksums and a [validation report in Portuguese](https://github.com/ddcsilva/transcreve-ai/releases/download/v0.2.0/VALIDACAO.md).

### Run from source

With Git installed, clone the repository and open its directory.

```sh
git clone https://github.com/ddcsilva/transcreve-ai.git
cd transcreve-ai
```

**Quick launch with [uv](https://docs.astral.sh/uv/)**

- **Linux** — run `bash TranscreveAI.sh`. To add the app to your applications menu, run `bash TranscreveAI.sh --atalho` once.
- **Windows** — double-click `TranscreveAI.bat`.
- **Diagnostics** — run `bash TranscreveAI.sh --check` or `.\TranscreveAI.bat --check` in PowerShell.

The launchers use uv to prepare the environment with system audio support. The first run may download dependencies. Without uv, they use an existing configured `.venv`.

Use [uv](https://docs.astral.sh/uv/) to install the locked dependencies and open the app.

```sh
uv sync --locked --python 3.12
uv run --locked python scripts/verify_env.py
uv run --locked transcreve-ai
```

<details>
<summary>Install with venv and pip</summary>

**Windows · PowerShell**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m app.main
```

**Linux · Bash**

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m app.main
```

</details>

## Usage

### Transcribe and review a file

1. Open **Ajustes** (settings). The default model is **Turbo**. For a CPU trial, choose **Small** and the recording language. Each model needs a first download from Hugging Face. You can then transcribe files offline.
2. Press **Ctrl+O** or drop a short recording on the window. The text appears in **Biblioteca** (library) as recognition advances.
3. Click a timestamp to listen. Double-click a name or sentence to correct it. Edits are saved automatically.
4. Press **Ctrl+E** and pick the formats. Search and exports already reflect your edits.

<details>
<summary>See a transcription in progress and a search</summary>

![File being transcribed, with progress drawn as a yellow marker stroke under its name and speech appearing on the right](docs/images/transcricao.png)

![Dark theme with a search for “protótipo” and the word highlighted in the text](docs/images/sessoes.png)

</details>

The screenshots were taken on Linux with demo data. Names and speech are fictional. The app follows the system’s light or dark theme.

### Record a meeting

If you installed the wheel with `loopback`, open `transcreve-ai`. From a source checkout, run the following command.

```sh
uv run --locked --extra loopback transcreve-ai
```

Get permission from participants first. Under **Gravar** (record), choose **Os dois** to capture the microphone and the computer’s sound. The level check is under **Mais opções**. To keep the audio, select **Guardar também o áudio** and confirm when starting. The session opens in the library when you stop.

Recording and automatic deletion are off by default. The two WAV tracks use about 230 MB per hour. System audio includes other apps and notifications. All remote participants share that track. See [retention, recovery and deletion](MANUAL.md#biblioteca-de-gravações).

### Privacy and optional services

The base installation works without a `.env` file. History and logs default to `~/.transcreveai/`. **The app does not encrypt the database, backups or recordings.** JSON exports can include the original file path. Check names, numbers and decisions before sharing transcripts or summaries.

Cloud access is off by default. Ollama uses the configured server, initially localhost. Gemini sends transcript text to Google. The **Deepgram, na nuvem** profile streams one audio source to Deepgram. Review [optional dependencies, credentials and permissions](docs/setup.md#recursos-opcionais) before enabling these services.

For CUDA on Linux x86-64, speaker labels and system audio capture, keep all three extras in the launch command.

```sh
uv run --locked --extra gpu --extra diarization --extra loopback transcreve-ai
```

## Technical decisions

**One transcript, two tracks.** The app reads 20 ms of audio at a time to reduce input buffering. It aligns the sources in 100 ms blocks at 16 kHz and sends one mix to Whisper. A voice detector closes each sentence when the speaker pauses. Until then, the provisional text is refined. Overlapping speech can still require manual correction.

**Recoverable edits.** Each saved version stores its differences from the original. Restoring a version creates a new revision when the content changes. Editing a sentence removes its outdated word timestamps from JSON while preserving the segment times.

[Architecture](docs/architecture.md) · [Capture profiles](docs/hybrid-realtime.md) · [Release notes](CHANGELOG.md)

## Tests

```sh
uv sync --locked --extra dev
uv audit --locked
uv run --locked --extra dev ruff check
uv run --locked --extra dev ruff format --check
uv run --locked --extra dev python -m pytest -q
```

On a headless Linux host, set `QT_QPA_PLATFORM=offscreen`. The [CI workflow](.github/workflows/ci.yml) runs the suite and builds a wheel on Linux and Windows with Python 3.11 and 3.12. It audits the lockfile including extras. The tests exercise Qt, SQLite, FFmpeg and PyAV with simulated audio devices, inference and external services. A separate [acoustic check](docs/hybrid-realtime.md#teste-acústico-opcional) uses real speakers and a microphone only when explicitly started.

## Origin and credits

The [original commit history](https://github.com/ddcsilva/transcreve-ai/commits/d6f14d67fc3347bee1863224b67e72435b97a6d5/) records Danilo Silva’s work on the desktop queue, real-time capture and text analysis. TranscreveAI uses [Whisper](https://github.com/openai/whisper), [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [FFmpeg](https://ffmpeg.org/) and [Qt for Python](https://doc.qt.io/qtforpython-6/). Speaker diarization uses [sherpa-onnx](https://k2-fsa.github.io/sherpa/onnx/speaker-diarization/index.html), [pyannote.audio](https://github.com/pyannote/pyannote-audio) segmentation 3.0 (CNRS) and ERes2Net from [3D-Speaker](https://github.com/modelscope/3D-Speaker).

[Danilo Silva](https://github.com/ddcsilva) · [MIT license](LICENSE). Dependencies and models retain their own licenses and terms of use.
