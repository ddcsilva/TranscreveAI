# TranscreveAI

![TranscreveAI. Da fala ao texto, no seu computador](docs/images/capa.png)

[![CI](https://github.com/ddcsilva/transcreve-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/ddcsilva/transcreve-ai/actions/workflows/ci.yml)
[![Python 3.11 e 3.12](https://img.shields.io/badge/Python-3.11%20%7C%203.12-57606A?style=flat)](pyproject.toml)
[![Licença MIT](https://img.shields.io/badge/Licen%C3%A7a-MIT-57606A?style=flat)](LICENSE)

Transcreva uma gravação ou reunião ao vivo no seu computador. Clique no horário para ouvir o que foi dito, corrija o texto ou o nome de quem falou e exporte a transcrição ou as legendas. O TranscreveAI é um aplicativo desktop em português brasileiro que executa o **faster-whisper** localmente, sem chave de API.

[Baixar v0.2.0](https://github.com/ddcsilva/transcreve-ai/releases/tag/v0.2.0) · [Como começar](#como-começar) · [Gravar uma reunião](#gravar-uma-reunião) · [Manual de uso](MANUAL.md) · [English](README.md)

![Biblioteca com sessões à esquerda e, à direita, a transcrição com horários, falantes, uma fala grifada durante a reprodução e os controles de áudio](docs/images/revisao.png)

## Funcionalidades

- Solte arquivos de áudio ou vídeo na janela, acompanhe o progresso e cancele quando quiser. Escolha o idioma, normalize o volume e ative as marcas de tempo por palavra.
- Separe as falas com rótulos anônimos, mesmo quando o Whisper reúne várias vozes em um trecho. Renomeie o falante em uma frase ou na sessão inteira.
- Grave o microfone e a saída do sistema em faixas separadas. Ajuste o volume de cada uma durante a reprodução ou silencie uma delas. Proteja gravações da limpeza automática.
- Encontre arquivos e gravações em uma só biblioteca. A busca aceita partes de palavras e nomes de arquivo. Compare versões salvas e restaure o original. Exporte de novo sem repetir o reconhecimento.
- Gere resumos, tópicos e destaques com Ollama ou Google Gemini. Após uma edição, o aplicativo avisa que a análise anterior está desatualizada e aguarda seu pedido para refazê-la.

| Formato | Resultado |
| --- | --- |
| TXT | Texto simples para ler e copiar |
| Markdown | Registro da reunião com horários e falantes |
| JSON | Segmentos, metadados e marcas de tempo opcionais por palavra |
| SRT e WebVTT | Legendas sincronizadas para reprodutores e páginas web |

## Tecnologias

| Componente | Tecnologia | Função |
| --- | --- | --- |
| Desktop | Python, PySide6 | Uma thread do Qt processa os arquivos na ordem da fila enquanto a interface continua disponível |
| Áudio | FFmpeg, sounddevice, SoundCard | Decodificação de mídia, entrada do microfone e captura opcional da saída do sistema |
| Fala | faster-whisper, CTranslate2, Silero VAD | Reconhecimento local e detecção de voz em CPU ou GPU NVIDIA |
| Falantes | sherpa-onnx | Diarização local opcional com dois modelos verificados por SHA-256 |
| Histórico | SQLite FTS5 | Sessões, revisões e busca textual |
| Análise | asyncio, Ollama, Gemini | Consultas opcionais aos modelos de linguagem em um ciclo de eventos separado |

<a id="como-executar"></a>

## Como começar

**Já usa o aplicativo?** Feche-o e [faça uma cópia do banco e das pastas de gravação](docs/setup.md#atualização-e-recuperação) antes de atualizar. O aplicativo cria uma cópia do banco antes de migrar um histórico antigo para o esquema 6. Essa cópia não inclui o áudio.

Instale **Python 3.11 ou 3.12** com SQLite FTS5 e **FFmpeg** com `ffprobe` no `PATH`. No Linux, instale também o PortAudio. O [guia de instalação para Windows e Linux](docs/setup.md) lista os pacotes do sistema. Use uma sessão gráfica e escolha a instalação pelo pacote ou pelo código-fonte.

### Instalar a versão estável

Baixe o [pacote wheel da v0.2.0](https://github.com/ddcsilva/transcreve-ai/releases/download/v0.2.0/transcreve_ai-0.2.0-py3-none-any.whl). Ative um ambiente virtual e execute estes comandos na pasta do arquivo baixado.

```sh
python -m pip install ./transcreve_ai-0.2.0-py3-none-any.whl
transcreve-ai
```

Para capturar o áudio do sistema, instale o pacote com `python -m pip install "./transcreve_ai-0.2.0-py3-none-any.whl[loopback]"`. A [página da versão](https://github.com/ddcsilva/transcreve-ai/releases/tag/v0.2.0) inclui as somas de verificação e o [relatório de validação](https://github.com/ddcsilva/transcreve-ai/releases/download/v0.2.0/VALIDACAO.md).

### Executar pelo código-fonte

Com o Git instalado, clone o repositório e entre na pasta do projeto.

```sh
git clone https://github.com/ddcsilva/transcreve-ai.git
cd transcreve-ai
```

**Início rápido com [uv](https://docs.astral.sh/uv/)**

- **Linux** — execute `bash TranscreveAI.sh`. Para adicionar o app ao menu, rode `bash TranscreveAI.sh --atalho` uma vez.
- **Windows** — dê dois cliques em `TranscreveAI.bat`.
- **Diagnóstico** — use `bash TranscreveAI.sh --check` ou `.\TranscreveAI.bat --check` no PowerShell.

Os scripts usam o uv para preparar o ambiente com suporte ao áudio do sistema. A primeira execução pode baixar dependências. Sem uv, os scripts usam a `.venv` já configurada.

Use o [uv](https://docs.astral.sh/uv/) para instalar as versões registradas no repositório e abrir o aplicativo.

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

**Linux · Bash**

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m app.main
```

</details>

## Exemplo de uso

### Transcrever e revisar um arquivo

1. Abra **Ajustes**. O modelo padrão é **Turbo**. Para experimentar em CPU, selecione **Small** e o idioma da gravação. O primeiro uso de cada modelo exige um download do Hugging Face. Depois, você pode transcrever arquivos sem conexão.
2. Pressione **Ctrl+O** ou solte uma gravação curta na janela. O texto aparece na **Biblioteca** enquanto a transcrição avança.
3. Clique no horário para ouvir a fala. Dê um duplo clique no nome ou na frase para corrigir. O salvamento é automático.
4. Pressione **Ctrl+E** e marque os formatos. A busca e as exportações já refletem suas correções.

<details>
<summary>Ver uma transcrição em andamento e uma busca</summary>

![Arquivo sendo transcrito, com o progresso como um traço amarelo sob o nome e as falas surgindo à direita](docs/images/transcricao.png)

![Tema escuro com a busca por “protótipo” e a palavra grifada no texto](docs/images/sessoes.png)

</details>

As telas foram feitas em Linux com dados de demonstração. Nomes e falas são fictícios. O aplicativo acompanha o tema claro ou escuro do sistema.

### Gravar uma reunião

Se instalou o pacote com `loopback`, abra o programa com `transcreve-ai`. Se usa o código-fonte, execute o comando abaixo na pasta do projeto.

```sh
uv run --locked --extra loopback transcreve-ai
```

Peça autorização aos participantes. Em **Gravar**, escolha **Os dois** para captar o microfone e o som do computador. O teste de níveis fica em **Mais opções**. Para guardar o áudio, marque **Guardar também o áudio** e confirme ao começar. Ao parar, a sessão abre na biblioteca.

A gravação e a limpeza automática começam desativadas. As duas faixas WAV ocupam cerca de 230 MB por hora. A saída do sistema inclui outros aplicativos e notificações. Todos os participantes remotos compartilham essa faixa. Veja [retenção, recuperação e exclusão](MANUAL.md#biblioteca-de-gravações).

### Privacidade e recursos opcionais

A instalação básica funciona sem `.env`. O histórico e os registros ficam em `~/.transcreveai/` por padrão. **O aplicativo não criptografa o banco, as cópias ou as gravações.** O JSON pode incluir o caminho do arquivo original. Confira nomes, números e decisões antes de compartilhar transcrições ou resumos.

O acesso à nuvem vem desativado. O Ollama usa o servidor configurado, inicialmente em localhost. O Gemini envia o texto ao Google. O perfil **Deepgram, na nuvem** transmite uma fonte de áudio ao Deepgram. Consulte [complementos, credenciais e permissões](docs/setup.md#recursos-opcionais) antes de habilitar esses serviços.

Para usar CUDA em Linux x86-64, identificar falantes e capturar a saída do sistema, mantenha os três complementos no comando de inicialização.

```sh
uv run --locked --extra gpu --extra diarization --extra loopback transcreve-ai
```

## Decisões técnicas

**Uma transcrição e duas faixas.** Para reduzir o atraso na entrada, o aplicativo lê 20 ms de áudio por vez. Ele alinha as fontes em blocos de 100 ms a 16 kHz e envia uma mistura ao Whisper. Um detector de voz fecha cada frase na pausa de quem fala. O texto provisório é refeito até lá. Falas simultâneas ainda podem exigir correção manual.

**Revisões recuperáveis.** Cada versão salva guarda as diferenças em relação ao original. A restauração cria uma revisão quando o conteúdo muda. Ao corrigir uma frase, o aplicativo retira do JSON as marcas desatualizadas das palavras e mantém os horários do segmento.

[Arquitetura](docs/architecture.md) · [Perfis de captura](docs/hybrid-realtime.md) · [Notas da versão](CHANGELOG.md)

## Testes

```sh
uv sync --locked --extra dev
uv audit --locked
uv run --locked --extra dev ruff check
uv run --locked --extra dev ruff format --check
uv run --locked --extra dev python -m pytest -q
```

Em Linux sem tela, defina `QT_QPA_PLATFORM=offscreen`. A [integração contínua](.github/workflows/ci.yml) executa a suíte e gera um pacote wheel no Linux e no Windows com Python 3.11 e 3.12. A auditoria inclui as dependências dos complementos. Os testes exercitam Qt, SQLite, FFmpeg e PyAV com dispositivos, inferência e serviços externos simulados. O [teste acústico opcional](docs/hybrid-realtime.md#teste-acústico-opcional) só usa alto-falantes e microfone reais quando iniciado explicitamente.

## Origem e créditos

O [histórico original](https://github.com/ddcsilva/transcreve-ai/commits/d6f14d67fc3347bee1863224b67e72435b97a6d5/) registra o trabalho de Danilo Silva na fila de arquivos, na captura em tempo real e na análise de texto. O TranscreveAI usa [Whisper](https://github.com/openai/whisper), [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [FFmpeg](https://ffmpeg.org/) e [Qt for Python](https://doc.qt.io/qtforpython-6/). A diarização usa [sherpa-onnx](https://k2-fsa.github.io/sherpa/onnx/speaker-diarization/index.html), o modelo de segmentação 3.0 do [pyannote.audio](https://github.com/pyannote/pyannote-audio) (CNRS) e o ERes2Net do [3D-Speaker](https://github.com/modelscope/3D-Speaker).

[Danilo Silva](https://github.com/ddcsilva) · [Licença MIT](LICENSE). Bibliotecas e modelos mantêm suas próprias licenças e condições de uso.
