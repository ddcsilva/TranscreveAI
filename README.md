# TranscreveAI

[![CI](https://github.com/ddcsilva/TranscreveAI/actions/workflows/ci.yml/badge.svg)](https://github.com/ddcsilva/TranscreveAI/actions/workflows/ci.yml)
[![Python 3.11 e 3.12](https://img.shields.io/badge/Python-3.11%20%7C%203.12-3776ab)](pyproject.toml)
[![Licença MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-287a57)](LICENSE)

Aplicativo desktop em português para transcrever arquivos e reuniões, revisar falas ouvindo o áudio e exportar texto e legendas. O reconhecimento de fala roda na máquina com **faster-whisper**. Depois de baixar o modelo, você pode transcrever arquivos sem conexão e sem chave de API.

![Transcrição de uma reunião de demonstração, com quatro trechos em português e horários de início e fim](docs/images/transcricao.png)

## O que você pode fazer

- Arrastar gravações para a fila, acompanhar o progresso e cancelar tarefas.
- Transcrever o microfone, a saída do sistema ou ambos. Nos perfis locais, você pode salvar as duas faixas sincronizadas e ouvi-las separadamente.
- Corrigir texto e falantes, comparar versões automáticas e restaurar o original.
- Proteger gravações e escolher entre exclusão manual e limpeza por prazo.
- Ajustar o idioma, normalizar o volume e marcar o início e o fim de cada palavra.
- Separar as falas de uma gravação com rótulos anônimos, mesmo quando o Whisper reúne várias vozes em um trecho.
- Localizar falas no histórico com busca textual do SQLite e reexportar sem processar a mídia outra vez.
- Gerar resumos, tópicos e destaques com Ollama local ou, mediante autorização, Google Gemini. Ao editar, você decide quando atualizar a análise.

| Saída | Uso |
| --- | --- |
| TXT | Ler, copiar ou revisar o texto |
| Markdown | Documentar uma reunião com horários e falantes |
| JSON | Integrar segmentos, palavras e metadados a outros programas |
| SRT e WebVTT | Sincronizar legendas em reprodutores e páginas web |

## Como executar

Instale **Python 3.11 ou 3.12**, Git e **FFmpeg** com `ffprobe` no `PATH`. No Linux, instale também o PortAudio. A [instalação detalhada](docs/setup.md) inclui os comandos para Windows e Linux.

```sh
git clone https://github.com/ddcsilva/TranscreveAI.git
cd TranscreveAI
```

Com [uv](https://docs.astral.sh/uv/), os comandos a seguir usam as versões registradas no repositório.

```sh
uv sync --locked --python 3.12
uv run --locked python scripts/verify_env.py
uv run --locked transcreve-ai
```

<details>
<summary>Instalação com venv e pip</summary>

**Windows · PowerShell**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m app.main
```

Após a instalação, também é possível abrir o aplicativo pelo arquivo `TranscreveAI.bat`.

**Linux · Bash**

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m app.main
```

</details>

### Primeira transcrição

1. Abra **Configurações**. O modelo padrão é `turbo`. Para experimentar em CPU, selecione `small`, lote 1 e o idioma da gravação.
2. Pressione **Ctrl+O** e escolha um arquivo curto. O primeiro uso de cada modelo exige acesso ao Hugging Face.
3. Selecione a linha concluída e pressione **Ctrl+E** para escolher os formatos e a pasta.
4. Na aba **Sessões**, procure uma frase e clique duas vezes no resultado para consultar os segmentos.

![Sessão salva com idioma, duração, modelo e trechos disponíveis para reexportação](docs/images/sessoes.png)

### Revisar uma reunião

Abra **Revisar e ouvir**. Clique no horário para conferir uma fala. Dê um duplo clique no texto ou no nome do falante para corrigir o trecho. Quando aparecer **Salvo**, a busca e as novas exportações já usam a versão atual. O original continua na lista de versões.

![Editor de uma reunião fictícia com busca, falantes corrigidos, reprodutor e histórico de versões](docs/images/revisao.png)

As telas usam falas sintetizadas em português, em Linux. A primeira mostra uma transcrição com `small` em CPU. Nas demais, a reunião foi processada com `turbo` em CUDA, com nomes fictícios atribuídos na revisão.

### Guardar o áudio de uma chamada

Inicie com `uv run --locked --extra loopback transcreve-ai`. Em **Tempo Real**, escolha um perfil local e **Microfone + sistema**. Confira as fontes em **Testar níveis**. Para guardar o áudio, obtenha autorização dos participantes, marque **Salvar áudio desta sessão** e confirme ao iniciar. A gravação e a limpeza automática começam desativadas.

A saída inclui outros aplicativos e notificações. As duas faixas ocupam cerca de 230 MB por hora. Veja [retenção, recuperação e exclusão](MANUAL.md#biblioteca-de-gravações).

## Privacidade e recursos opcionais

A instalação básica funciona sem `.env`. O histórico e os registros ficam em `~/.transcreveai/` por padrão. **O aplicativo não criptografa o banco, as cópias de migração ou as gravações.** O JSON pode incluir o caminho do arquivo original. Revise o conteúdo antes de compartilhá-lo.

| Recurso | Onde os dados são processados |
| --- | --- |
| Arquivos e perfis locais | No computador, com FFmpeg, Silero VAD e Whisper |
| Identificação de falantes | No computador, com sherpa-onnx e dois modelos públicos verificados por SHA-256 |
| Insights com Ollama | No servidor configurado, por padrão em localhost |
| Insights com Gemini | Texto enviado ao Google |
| Ultra Realtime | Áudio enviado ao Deepgram |

Para usar CUDA em Linux x86-64, identificar falantes e capturar o áudio do sistema, inclua os complementos ao iniciar o aplicativo.

```sh
uv run --locked --extra gpu --extra diarization --extra loopback transcreve-ai
```

As opções de nuvem ficam desativadas por padrão. Consulte [configuração e credenciais](docs/setup.md#recursos-opcionais) antes de habilitá-las. Revise nomes, números e decisões antes de usar uma transcrição ou um resumo como registro definitivo.

## Arquitetura

A interface usa **PySide6**. Uma fila FIFO entrega arquivos a um worker em **QThread**. O FFmpeg converte a mídia em áudio mono de 16 kHz, o **CTranslate2** executa o modelo e o **SQLite FTS5** indexa os segmentos para busca. A geração de insights usa um loop separado de **asyncio**.

[Notas da versão](CHANGELOG.md) · [Manual de uso](MANUAL.md) · [Arquitetura e persistência](docs/architecture.md) · [Perfis de captura](docs/hybrid-realtime.md)

## Desenvolvimento

```sh
uv sync --locked --extra dev
uv audit --locked
uv run --locked --extra dev ruff check
uv run --locked --extra dev ruff format --check
uv run --locked --extra dev python -m pytest -q
```

Em Linux sem tela, defina `QT_QPA_PLATFORM=offscreen`. A suíte exercita a interface, o SQLite e a decodificação real com FFmpeg e PyAV. Os testes automatizados simulam a inferência do modelo e as chamadas externas. O [CI](.github/workflows/ci.yml) audita as dependências de todos os complementos e gera um wheel nas duas versões de Python.

## Créditos e licença

O [histórico original](https://github.com/ddcsilva/TranscreveAI/commits/d6f14d67fc3347bee1863224b67e72435b97a6d5/) registra os commits de Danilo Silva. O projeto usa [Whisper](https://github.com/openai/whisper), [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [FFmpeg](https://ffmpeg.org/), [Qt for Python](https://doc.qt.io/qtforpython-6/) e [pyannote.audio](https://github.com/pyannote/pyannote-audio) como origem do modelo de segmentação. A diarização usa [sherpa-onnx](https://k2-fsa.github.io/sherpa/onnx/speaker-diarization/index.html) com pyannote segmentation 3.0 (CNRS) e ERes2Net do [3D-Speaker](https://github.com/modelscope/3D-Speaker).

Código sob [licença MIT](LICENSE). Bibliotecas e modelos mantêm suas próprias licenças e condições de uso.
