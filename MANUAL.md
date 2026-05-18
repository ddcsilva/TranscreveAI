# Manual do TranscreveAI

> **TranscreveAI** é uma plataforma de transcrição de áudio e vídeo com arquitetura híbrida **local + cloud**.  
> Por padrão, tudo roda na sua máquina — providers cloud são opcionais e exigem opt-in explícito.

---

## Índice

1. [O que é o TranscreveAI?](#1-o-que-é-o-transcreve-ai)
2. [Requisitos do Sistema](#2-requisitos-do-sistema)
3. [Como Executar](#3-como-executar)
4. [Tour pela Interface](#4-tour-pela-interface)
   - [Aba Transcrição](#aba-transcrição)
   - [Aba Tempo Real](#aba-tempo-real)
   - [Aba Configurações](#aba-configurações)
   - [Aba Sessões](#aba-sessões)
5. [Referência de Configurações](#5-referência-de-configurações)
6. [Passo a Passo: Transcrever um Arquivo](#6-passo-a-passo-transcrever-um-arquivo)
7. [Exportar Resultados](#7-exportar-resultados)
8. [Modo Tempo Real](#8-modo-tempo-real)
   - [Perfis de Captura](#perfis-de-captura)
   - [Status Cloud](#status-cloud)
   - [Usando o Deepgram (Ultra Realtime)](#usando-o-deepgram-ultra-realtime)
   - [Exportar Sessão Realtime](#exportar-sessão-realtime)
   - [Entendendo a Saída](#entendendo-a-saída)
9. [Aba Sessões — Histórico e Busca](#9-aba-sessões--histórico-e-busca)
10. [Configuração de Providers Cloud](#10-configuração-de-providers-cloud)
11. [Atalhos de Teclado](#11-atalhos-de-teclado)
12. [Perguntas Frequentes (FAQ)](#12-perguntas-frequentes-faq)
13. [Solução de Problemas](#13-solução-de-problemas)

---

## 1. O que é o TranscreveAI?

O TranscreveAI converte fala em texto usando o modelo de IA **OpenAI Whisper** (via `faster-whisper`)
e opcionalmente providers cloud como **Deepgram** e **Groq**. O processamento local funciona
inteiramente no seu computador, sem conexão com a internet durante a transcrição.

**O que ele faz:**
- Transcreve arquivos de áudio e vídeo (MP3, WAV, MP4, MKV e muitos outros formatos)
- Detecta automaticamente o idioma falado
- Gera legendas nos formatos SRT e VTT
- Exporta a transcrição em texto simples, Markdown e JSON
- Transcreve em tempo real a partir do microfone ou áudio do sistema
  - **Local:** Whisper via CUDA (RTX recomendada) — nenhum dado sai da máquina
  - **Cloud:** Deepgram nova-2 via streaming — ultra baixa latência (~250 ms)
- Identifica quem está falando (diarização, recurso opcional)

---

## 2. Requisitos do Sistema

| Componente          | Mínimo                         | Recomendado                      |
|---------------------|--------------------------------|----------------------------------|
| Sistema Operacional | Windows 10/11 (64-bit)         | Windows 11 (64-bit)              |
| Python              | 3.10 ou superior (até 3.12)    | Python 3.12                      |
| RAM                 | 8 GB                           | 16 GB ou mais                    |
| GPU                 | Não obrigatória (CPU funciona) | NVIDIA com ≥ 4 GB VRAM (CUDA)    |
| Armazenamento       | 2 GB livres (modelos em cache) | 10 GB (todos os modelos)         |
| FFmpeg              | Obrigatório                    | Instalado via `winget`           |

> **Nota sobre GPU:** Uma GPU NVIDIA acelera a transcrição em até 10×.  
> Sem GPU, use os modelos `tiny`, `base` ou `small` para velocidade aceitável na CPU.

### Instalação do FFmpeg (se necessário)

Abra o **PowerShell** ou **Terminal** e execute:

```powershell
winget install yt-dlp.FFmpeg
```

Reinicie o computador (ou o terminal) após a instalação.

---

## 3. Como Executar

### Opção A — Duplo clique (mais fácil)

1. Abra a pasta do TranscreveAI no Explorer
2. Dê duplo clique em **`TranscreveAI.bat`**
3. Uma janela de terminal abrirá brevemente e então a interface gráfica aparecerá

### Opção B — Terminal

```powershell
cd d:\Projetos\AWS\TranscreveAi
.venv\Scripts\python.exe -m app.main
```

### Primeiro uso

Na primeira vez que executar um modelo (ex.: `large-v3`), o TranscreveAI baixará
automaticamente os pesos do modelo do Hugging Face. Isso pode levar alguns minutos
dependendo da sua internet (~1–3 GB por modelo). Os modelos ficam em cache em:

```
C:\Users\<seu-usuário>\.cache\huggingface\hub\
```

Nas próximas execuções, o modelo carrega diretamente do disco (mais rápido).

---

## 4. Tour pela Interface

### Aba Transcrição

Esta é a aba principal. Aqui você adiciona e gerencia os arquivos a transcrever.

```
┌─────────────────────────────────────────────────────────────────┐
│ [➕ Adicionar Arquivos] [⏹ Cancelar] [💾 Exportar] [📁 Export.] │
│ 💡 Arraste e solte arquivos aqui                                 │
├─────────┬────────┬──────────┬──────────┬────────────┬───────────┤
│ Arquivo │ Idioma │ Duração  │  Status  │  Progresso │   Etapa   │
├─────────┼────────┼──────────┼──────────┼────────────┼───────────┤
│ audio.mp3│  PT   │  5:32    │ concluído│ ████████ 100%│ finaliz. │
└─────────┴────────┴──────────┴──────────┴────────────┴───────────┘
│ Transcrição em Andamento                                         │
│ [0.0s → 3.2s]  Olá, bem-vindos ao podcast...                   │
└─────────────────────────────────────────────────────────────────┘
```

**Botões:**
- **➕ Adicionar Arquivos** — Abre o seletor de arquivos (`Ctrl+O`)
- **⏹ Cancelar** — Cancela o job selecionado na tabela
- **💾 Exportar** — Salva a transcrição concluída (`Ctrl+E`)
- **📁 Exportações** — Abre a pasta de saída no Explorer

**Tabela de Jobs:**
- Cada linha representa um arquivo sendo processado
- **Arrastar e soltar:** Arraste arquivos do Explorer diretamente para a tabela
- **Clique com botão direito** em qualquer linha para abrir o menu de contexto:
  - Exportar transcrição
  - Copiar texto para área de transferência
  - Cancelar job
  - Remover da lista

**Cores de Status:**
| Cor      | Significado                     |
|----------|---------------------------------|
| Cinza    | Na fila (aguardando)            |
| Azul     | Processando agora               |
| Verde    | Concluído com sucesso           |
| Vermelho | Falha durante a transcrição     |
| Laranja  | Cancelado pelo usuário          |

---

### Aba Tempo Real

Transcreve áudio em tempo real com arquitetura de providers plugáveis (local ou cloud).

```
┌──────────────────────────────────────────────────────────────────────┐
│ 🔴 Modo Tempo Real (híbrido) — providers plugáveis Local/Cloud        │
├─ Perfil e Captura ───────────────────────────────────────────────────┤
│ Perfil:    [Balanced (RTX, distil-large-v3) - padrão          ▾]    │
│ Descrição: Padrão recomendado para RTX 4050. Baixa latência...       │
│ Cloud: Deepgram ✅ chave configurada • Groq ⚪ chave não configurada  │
│        opt-in global: não                                             │
│ Fonte de áudio:  [🎤 Microfone                                 ▾]    │
│ Dispositivo:     [(dispositivo padrão do sistema)              ▾]    │
├──────────────────────────────────────────────────────────────────────┤
│ [▶ Iniciar Captura]  [⏹ Parar Captura]  [💾 Exportar Sessão…]       │
├─ Transcrição em Tempo Real ──────────────────────────────────────────┤
│ ✓ [1.2s] <local>  Olá, aqui é um teste.                             │
│ ✓ [2.4s] <local>  Estou testando o TranscreveAI.                    │
└──────────────────────────────────────────────────────────────────────┘
```

**Controles:**
- **Perfil** — Seleciona o preset de captura (ver [Perfis de Captura](#perfis-de-captura))
- **Fonte de áudio** — `Microfone` ou `Loopback (sistema)`
- **Dispositivo** — Microfone específico ou padrão do sistema
- **▶ Iniciar Captura** — Inicia a sessão
- **⏹ Parar Captura** — Encerra a sessão e habilita o botão de exportação
- **💾 Exportar Sessão…** — Exporta os segmentos da sessão encerrada (habilitado após parar)

---

### Aba Configurações

Todas as configurações técnicas do modelo e do hardware.  
Ver [Seção 5](#5-referência-de-configurações) para detalhes completos.

---

## 5. Referência de Configurações

### Modelo de Reconhecimento de Fala

| Modelo              | Requer GPU? | Velocidade | Qualidade    | VRAM estimada |
|---------------------|-------------|------------|--------------|---------------|
| `tiny`              | Não         | Muito alta | Baixa        | —             |
| `base`              | Não         | Alta       | Razoável     | —             |
| `small`             | Não         | Alta       | Boa          | —             |
| `medium`            | Recomendada | Média      | Muito boa    | ~2 GB         |
| `large-v2`          | Sim         | Baixa      | Excelente    | ~5 GB         |
| `large-v3`          | Sim         | Baixa      | Excelente    | ~5 GB         |
| `distil-large-v3`   | Sim         | Alta ★     | Excelente    | ~3 GB         |
| `distil-medium.en`  | Sim         | Alta       | Boa (só en)  | ~1.5 GB       |

> **Recomendação para Português (pt-BR) com GPU:** `distil-large-v3` (melhor custo-benefício)  
> **Sem GPU:** `small` para áudio limpo, `base` para máxima velocidade

---

### Processador (Device)

| Opção                   | Comportamento                                                         |
|-------------------------|-----------------------------------------------------------------------|
| **Automático**          | Usa GPU NVIDIA se disponível; caso contrário, usa CPU                 |
| **GPU — CUDA (NVIDIA)** | Força uso da GPU. Dá erro se não houver placa NVIDIA compatível       |
| **CPU**                 | Sempre usa a CPU. Funciona em qualquer máquina, mas é mais lento      |

---

### Tipo de Cálculo (Compute Type)

Define a precisão numérica dos cálculos do modelo:

| Opção            | GPU/CPU | Qualidade | Velocidade | VRAM        |
|------------------|---------|-----------|------------|-------------|
| **Automático**   | Ambos   | —         | —          | —           |
| **float16**      | GPU     | Máxima    | Alta       | Normal      |
| **int8_float16** | GPU     | Ótima     | Alta       | ~30% menos  |
| **int8**         | Ambos   | Boa       | Muito alta | Mínima      |
| **float32**      | Ambos   | Máxima    | Baixa      | 2× mais     |

> Se aparecer erro **"CUDA out of memory"**, troque para `int8_float16` e reduza o batch para 4.

---

### Tamanho do Lote (Batch Size)

Quantos segmentos de áudio são processados ao mesmo tempo:
- **1–4:** Mínimo de VRAM, mais lento
- **8:** Padrão, bom equilíbrio (recomendado)
- **16–32:** Mais rápido, exige mais VRAM

---

### Idioma do Áudio

- **Detectar automaticamente:** O modelo analisa os primeiros segundos e decide.  
  Use quando não souber o idioma ou o arquivo tiver múltiplos idiomas.
- **Idioma específico:** Mais rápido e preciso. Para pt-BR, selecione `Português (Brasil)`.

> **Dica para Tempo Real:** Se o modelo detectar idiomas errados (coreano, inglês aleatório),
> fixe o idioma como `Português (Brasil)` nas Configurações.

---

### Tarefa

| Opção                    | Resultado                                                      |
|--------------------------|----------------------------------------------------------------|
| **Transcrever**          | Texto no mesmo idioma do áudio (ex.: áudio PT → texto PT)     |
| **Traduzir para Inglês** | Converte o áudio diretamente para inglês, independente do idioma original |

---

### VAD — Detecção de Voz (Silero)

O VAD (Voice Activity Detection) remove silêncios do áudio antes de enviar ao modelo.
No modo Tempo Real, o VAD do faster-whisper é o único filtro ativo — não há pré-filtro por amplitude.

- **Ativo (recomendado):** Mais rápido, evita transcrição de ruídos e silêncios
- **Inativo:** Útil em raros casos de áudio muito silencioso ou com pausas longas e significativas

---

### Timestamps por Palavra

- **Desativado (padrão):** Gera timestamps por segmento (ex.: `[0.0s → 5.3s]`)
- **Ativo:** Gera timestamps para cada palavra individual
  - Útil para: karaokê, sincronização precisa de legendas, análise de fala
  - ⚠️ Aumenta significativamente o tempo de processamento

---

### Tamanho do Feixe (Beam Size)

Controla a estratégia de decodificação do modelo:
- **1:** Decodificação gulosa — mais rápido, menor qualidade
- **5:** Padrão — excelente equilíbrio ★ recomendado
- **10:** Máxima precisão — mais lento

---

### Diarização de Falantes

Identifica automaticamente quem está falando em cada trecho, adicionando rótulos como `SPEAKER_00`, `SPEAKER_01`.

**Requisitos para ativar:**
1. Instalar WhisperX: `pip install whisperx`
2. Criar conta em [huggingface.co](https://huggingface.co)
3. Aceitar os termos do modelo [pyannote/speaker-diarization-3.1](https://huggingface.co/pyannote/speaker-diarization-3.1)
4. Gerar um token em [huggingface.co/settings/tokens](https://huggingface.co/settings/tokens)
5. Adicionar ao arquivo `.env` na pasta do programa:
   ```
   HUGGINGFACE_TOKEN=hf_seu_token_aqui
   ```

---

## 6. Passo a Passo: Transcrever um Arquivo

### Passo 1 — Abra o TranscreveAI

Dê duplo clique em `TranscreveAI.bat` ou execute via terminal.

### Passo 2 — Configure o Modelo (opcional)

Clique na aba **⚙ Configurações** e selecione:
- **Modelo:** Para pt-BR com GPU, recomenda-se `distil-large-v3`
- **Idioma:** Selecione `Português (Brasil)` para melhor precisão
- Demais configurações podem permanecer no padrão

### Passo 3 — Adicione o Arquivo

Opção A: Clique em **➕ Adicionar Arquivos…** e selecione seu arquivo  
Opção B: Arraste o arquivo do Explorer e solte diretamente na tabela

### Passo 4 — Aguarde o Processamento

- O status mudará de **aguardando** → **processando** → **concluído**
- A barra de progresso mostra o andamento
- Os segmentos aparecem em tempo real no painel "Transcrição em Andamento"

### Passo 5 — Exporte o Resultado

1. Selecione a linha do job na tabela (clique nela)
2. Clique em **💾 Exportar…** ou clique com botão direito → **Exportar transcrição…**
3. Escolha os formatos desejados e a pasta de destino
4. Os arquivos serão salvos em uma subpasta com o nome do arquivo original

---

## 7. Exportar Resultados

Após a conclusão (batch ou tempo real), você pode exportar em 5 formatos:

| Formato  | Extensão | Uso                                              |
|----------|----------|--------------------------------------------------|
| Texto    | `.txt`   | Leitura simples, colar em documentos             |
| Markdown | `.md`    | Documentação com timestamps formatados           |
| JSON     | `.json`  | Integração com outros sistemas, timestamps completos |
| SRT      | `.srt`   | Legendas para VLC, PotPlayer, DaVinci Resolve    |
| VTT      | `.vtt`   | Legendas para web (tag `<video>` do HTML5)       |

**Para copiar o texto rapidamente** sem exportar (apenas para batch):  
Clique com botão direito na linha → **📋 Copiar texto completo**  
O texto vai diretamente para a área de transferência (Ctrl+V para colar).

---

## 8. Modo Tempo Real

O Modo Tempo Real transcreve enquanto você fala, ideal para:
- Legendar chamadas de vídeo
- Ditar textos por voz
- Transcrever áudio que está tocando no PC

### Como usar:

1. Clique na aba **🔴 Tempo Real**
2. Selecione um **Perfil** (ver tabela abaixo)
3. Selecione a **Fonte de áudio:**
   - 🎤 **Microfone** — captura sua voz
   - 🔊 **Loopback (sistema)** — captura tudo que está tocando no PC  
     *(requer instalação: `pip install soundcard`)*
4. Selecione o **Dispositivo** específico (ou mantenha o padrão)
5. Clique em **▶ Iniciar Captura**
6. Fale ou reproduza o áudio — o texto aparecerá automaticamente
7. Clique em **⏹ Parar Captura** quando terminar
8. (Opcional) Clique em **💾 Exportar Sessão…** para salvar os segmentos

---

### Perfis de Captura

O perfil define qual engine será usada e com quais parâmetros:

| Perfil                              | Provider  | Modelo           | Cloud? | Descrição                                              |
|-------------------------------------|-----------|------------------|--------|--------------------------------------------------------|
| **Economy (CPU/GPU leve)**          | Local     | `small`          | Não    | Modelo pequeno, baixo consumo. Para hardware modesto.  |
| **Balanced (RTX, distil-large-v3)** | Local     | `distil-large-v3`| Não    | Padrão para RTX 4050. Baixa latência, alta qualidade.  |
| **Ultra Realtime (Deepgram cloud)** | Deepgram  | `nova-2`         | **Sim**| Streaming cloud. Requer chave Deepgram e opt-in.        |
| **Premium Accuracy (large-v3)**     | Local     | `large-v3`       | Não    | Máxima qualidade local. Latência maior.                |
| **Offline Safe (cloud bloqueado)**  | Local     | `distil-large-v3`| Bloq.  | Bloqueia qualquer provider cloud mesmo com chave conf. |

> O **modelo selecionado na aba Configurações** é aplicado aos perfis locais, substituindo o padrão do perfil.

---

### Status Cloud

Abaixo do seletor de perfil há um indicador de status dos providers cloud:

```
Cloud: Deepgram ✅ chave configurada • Groq ⚪ chave não configurada • opt-in global: não
```

| Indicador | Significado                                                     |
|-----------|-----------------------------------------------------------------|
| ✅ verde   | Chave API configurada no `.env`                                 |
| ⚪ cinza   | Chave API ausente — provider cloud não disponível               |
| opt-in global: **sim** | `TRANSCREVEAI_ALLOW_CLOUD=true` no `.env`          |
| opt-in global: **não** | `TRANSCREVEAI_ALLOW_CLOUD=false` — cloud bloqueado globalmente |

Ao iniciar com um perfil cloud, o programa exibe um diálogo de confirmação informando que
o áudio será enviado ao provider externo.

---

### Usando o Deepgram (Ultra Realtime)

O perfil **Ultra Realtime** usa o Deepgram nova-2 via WebSocket streaming, com latência de ~250 ms (muito menor que o local).

**Configuração:**
1. Crie uma conta em [deepgram.com](https://deepgram.com) e gere uma API Key
2. Adicione ao arquivo `.env`:
   ```
   DEEPGRAM_API_KEY=sua_chave_aqui
   TRANSCREVEAI_ALLOW_CLOUD=true
   ```
3. Reinicie o TranscreveAI
4. Selecione o perfil **Ultra Realtime (Deepgram cloud)**
5. Ao iniciar, confirme o opt-in no diálogo exibido

> **Privacidade:** Com o Deepgram ativo, o áudio capturado é enviado ao servidor Deepgram nos EUA.
> Use o perfil **Offline Safe** se precisar garantir que nenhum dado saia da máquina.

---

### Exportar Sessão Realtime

Após parar a captura, o botão **💾 Exportar Sessão…** fica habilitado:

1. Clique em **💾 Exportar Sessão…**
2. Selecione os formatos desejados (TXT, MD, JSON, SRT, VTT)
3. Escolha a pasta de destino
4. Uma subpasta com o ID da sessão é criada automaticamente

Os arquivos exportados contêm apenas os segmentos finalizados (sem parciais), ordenados por timestamp.

---

### Entendendo a Saída

Cada linha no painel de Tempo Real tem o formato:

```
[status] [timestamp] <provider>  Texto transcrito.
```

| Elemento        | Valor           | Significado                                         |
|-----------------|-----------------|-----------------------------------------------------|
| `status`        | `…`             | Segmento parcial (pode ser revisado)                |
| `status`        | `✓`             | Segmento finalizado                                 |
| `timestamp`     | `[1.2s]`        | Tempo de início do segmento na sessão               |
| `<provider>`    | `<local>`       | Transcrito pelo Whisper local                       |
| `<provider>`    | `<deepgram>`    | Transcrito pelo Deepgram cloud                      |

> **Sobre repetições:** Com o modelo local, palavras na fronteira entre janelas consecutivas
> podem aparecer duas vezes (overlap de 0.3 s). Isso é normal e esperado.  
> **Sobre alucinações:** Chunks com muito silêncio ou ruído podem gerar transcrições em idiomas errados.
> Fixar o idioma em Configurações → "Português (Brasil)" elimina esse problema.

---

---

## 9. Aba Sessões — Histórico e Busca

A aba **📋 Sessões** reúne num só lugar todas as transcrições já realizadas — tanto jobs em lote quanto
sessões de tempo real — com busca textual em tempo real via **SQLite FTS5**.

### Como usar

**Listar todas as sessões:**
1. Clique na aba **📋 Sessões**
2. A lista é carregada automaticamente, ordenada da mais recente para a mais antiga
3. Clique em **🔄 Atualizar** para recarregar após novas transcrições

**Buscar por conteúdo:**
1. Digite uma palavra ou frase no campo de busca  
   (ex.: `contrato`, `reunião`, `nome de uma pessoa`)
2. Pressione **Enter** ou clique **Buscar**
3. A lista filtra apenas as sessões que contêm aquele texto em algum segmento

**Ver segmentos de uma sessão:**
1. Dê duplo clique em qualquer linha da tabela
2. O painel inferior exibe todos os segmentos com timestamps e speaker (quando disponível)

**Re-exportar uma sessão:**
1. Abra o detalhe da sessão (duplo clique)
2. Clique em **💾 Re-exportar…**
3. Selecione o formato (TXT, MD, JSON, SRT ou VTT)
4. Escolha a pasta de destino

**Excluir uma sessão:**
1. Abra o detalhe da sessão (duplo clique) *ou* clique com botão direito na linha
2. Clique em **🗑 Excluir Sessão…** (ou escolha no menu de contexto)
3. Confirme o diálogo — a exclusão apaga:
   - A sessão (job batch ou sessão realtime)
   - Todos os segmentos e palavras associados
   - O registro de mídia (somente se nenhum outro job referenciar o mesmo arquivo)
   - O índice de busca FTS5 correspondente
4. A lista é atualizada automaticamente

> ⚠️ **Atenção:** A exclusão é permanente e não pode ser desfeita.  
> O arquivo de mídia original **não é apagado** — apenas o registro no banco de dados.

### Menú de Contexto (botão direito)

Clique com o botão direito em qualquer linha para acessar:

| Opção | Descrição |
|--------|-----------|
| 🔍 Ver segmentos | Abre o detalhe da sessão no painel inferior |
| 💾 Re-exportar… | Gera novo arquivo de exportação |
| 🗑 Excluir sessão… | Remove permanentemente do banco |

### Detalhes técnicos

- **Banco de dados:** SQLite com schema v3 (`transcreveai.sqlite3`)
- **Busca:** SQLite FTS5 — índice invertido sobre o texto dos segmentos
- **Thread-safety:** Os dados são carregados em `QThread` dedicada — a UI nunca trava
- **Cascata de exclusão:** `FOREIGN KEY ... ON DELETE CASCADE` garante que apagar um job
  remove automaticamente segmentos, palavras, speakers e exports associados

---

## 10. Configuração de Providers Cloud

Todas as chaves e flags cloud ficam no arquivo `.env` na raiz do projeto:

```env
# ── Providers Cloud (opcional) ──────────────────────────────────

# Habilita providers cloud globalmente (true/false).
# false = nenhum perfil cloud funciona, mesmo com chave configurada.
TRANSCREVEAI_ALLOW_CLOUD=false

# Chave API do Deepgram (https://deepgram.com)
DEEPGRAM_API_KEY=

# Chave API do Groq (https://console.groq.com)
GROQ_API_KEY=

# Perfil padrão do modo Tempo Real
TRANSCREVEAI_DEFAULT_PROFILE=balanced
```

**Outros campos do `.env`:**

```env
# Token HuggingFace para diarização (pyannote)
HUGGINGFACE_TOKEN=

# Hardware e modelo padrão
TRANSCREVEAI_DEVICE=auto          # auto | cuda | cpu
TRANSCREVEAI_COMPUTE_TYPE=auto    # auto | float16 | int8_float16 | int8 | float32
TRANSCREVEAI_MODEL=large-v3

# Idioma padrão (vazio = autodetecção)
TRANSCREVEAI_LANGUAGE=

# VAD habilitado por padrão
TRANSCREVEAI_VAD_ENABLED=true

# Batch size para processamento em lote
TRANSCREVEAI_BATCH_SIZE=8

# Nível de log
TRANSCREVEAI_LOG_LEVEL=INFO
```

> O arquivo `.env` **nunca deve ser commitado** — ele contém chaves privadas.

---

## 11. Atalhos de Teclado

| Atalho     | Ação                              |
|------------|-----------------------------------|
| `Ctrl+O`   | Abrir seletor de arquivos         |
| `Ctrl+E`   | Exportar job selecionado          |
| `Ctrl+Q`   | Sair do programa                  |
| Botão Dir. | Menu de contexto na tabela        |

---

## 12. Perguntas Frequentes (FAQ)

**P: O TranscreveAI envia meus arquivos para a internet?**  
R: Por padrão, **não**. O processamento é 100% local. Os únicos dados que saem são:
- O download inicial dos modelos Whisper (do Hugging Face)
- O áudio capturado, **apenas** se você usar o perfil **Ultra Realtime (Deepgram cloud)** e confirmar o opt-in

---

**P: Quanto tempo leva para transcrever um arquivo?**  
R: Depende do modelo, hardware e duração do áudio:
- Com GPU NVIDIA + `large-v3`: ~1 minuto para cada 6 minutos de áudio
- Com CPU + `small`: ~1 minuto para cada minuto de áudio
- Com GPU + `distil-large-v3`: ~1 minuto para cada 30 minutos de áudio

---

**P: Posso transcrever vários arquivos ao mesmo tempo?**  
R: Os arquivos são processados em fila (um por vez). Você pode adicionar vários — eles serão processados na ordem em que foram adicionados.

---

**P: Por que a primeira transcrição demora muito?**  
R: O modelo é baixado na primeira execução (~1–3 GB). Além disso, o PyTorch carrega as DLLs CUDA na primeira vez (~30 segundos). Nas próximas vezes será mais rápido.

---

**P: O idioma foi detectado errado. Como corrigir?**  
R: Vá em **⚙ Configurações** → **Idioma do áudio** e selecione o idioma correto. Isso força o modelo a usar o idioma especificado em vez de tentar detectar automaticamente.

---

**P: O modo Tempo Real local está transcrevendo em coreano / inglês aleatório. O que fazer?**  
R: Isso são alucinações do Whisper em janelas com silêncio ou pouca fala. Fixe o idioma em **⚙ Configurações** → **Idioma** → `Português (Brasil)`. O VAD do faster-whisper já filtra silêncio, mas com janelas longas e poucas palavras o modelo pode inventar texto.

---

**P: Qual a diferença entre o Deepgram e o Whisper local no modo Tempo Real?**  

| Característica     | Whisper local (Balanced) | Deepgram (Ultra Realtime) |
|--------------------|--------------------------|---------------------------|
| Latência           | ~3–8 s (inclui inferência)| ~250 ms                   |
| Privacidade        | 100% local               | Áudio vai para o cloud     |
| Custo              | Zero (local)             | Deepgram cobra por minuto  |
| Requer internet    | Não                      | Sim                        |
| Qualidade          | Alta (large-v3)          | Alta (nova-2)              |

---

**P: Como instalar o modo loopback (áudio do sistema)?**  
R: Abra o terminal e execute:
```powershell
d:\Projetos\AWS\TranscreveAi\.venv\Scripts\pip.exe install soundcard
```
Reinicie o TranscreveAI.

---

**P: Onde ficam os arquivos exportados?**  
R: Por padrão em `C:\Users\<usuário>\.transcreveai\exports\`.  
Clique em **📁 Exportações** para abrir essa pasta no Explorer.

---

**P: Posso usar o TranscreveAI offline?**  
R: Sim, após os modelos serem baixados uma vez, o programa funciona completamente offline (exceto se usar o perfil Deepgram).

---

**P: O que é o perfil "Offline Safe"?**  
R: É um perfil que bloqueia explicitamente qualquer provider cloud, mesmo que `TRANSCREVEAI_ALLOW_CLOUD=true` e a chave Deepgram estejam configuradas. Use-o quando precisar garantir que nenhum áudio saia da máquina.

---

**P: Como apago uma transcrição antiga que não preciso mais?**  
R: Vou até a aba **📋 Sessões**, dê duplo clique na sessão (ou botão direito) e clique em
**🗑 Excluir Sessão…**. Confirme o diálogo. O arquivo de mídia original **não é afetado**.

---

**P: Posso buscar por conteúdo de uma transcrição antiga?**  
R: Sim. Na aba **📋 Sessões**, use o campo de busca. A pesquisa usa FTS5 (full-text search)
 e encontra sessões que contêm a palavra buscada em qualquer segmento transcrito.

---

## 13. Solução de Problemas

### "FFmpeg não encontrado"

**Causa:** O FFmpeg não está instalado ou não está no PATH do sistema.  
**Solução:**
```powershell
winget install yt-dlp.FFmpeg
```
Reinicie o computador e tente novamente.

---

### "CUDA out of memory" ou falha de GPU

**Causa:** O modelo usa mais VRAM do que sua placa tem disponível.  
**Soluções (tente na ordem):**
1. Troque o **Tipo de cálculo** para `int8_float16`
2. Reduza o **Tamanho do lote** para `4` ou `2`
3. Use um modelo menor (`distil-large-v3` → `medium` → `small`)

---

### A janela abre mas o aplicativo trava na inicialização

**Causa:** O PyTorch está carregando as DLLs CUDA pela primeira vez.  
**Solução:** Aguarde 30–60 segundos. O carregamento inicial é demorado apenas uma vez por sessão.

---

### O modelo não é encontrado / erro de download

**Causa:** Falha no download dos pesos do modelo.  
**Solução:**
1. Verifique sua conexão com a internet
2. Tente novamente — o download é retomado de onde parou
3. Os modelos ficam em: `C:\Users\<usuário>\.cache\huggingface\hub\`

---

### Modo Tempo Real: nenhum texto aparece

**Verificações:**
1. Confirme que o microfone está funcionando (teste no Windows → Configurações de Som)
2. Verifique no log (janela de terminal) se há `transcribe_done duration=1.5 n_segments=0` — indica que o VAD removeu todo o áudio (silêncio ou volume muito baixo)
3. Aumente o volume do microfone nas Configurações de Som do Windows
4. Tente desativar o **VAD** nas Configurações para verificar se o problema é o filtro de silêncio

---

### Modo Tempo Real: "QObject: Cannot create children for parent in different thread"

**Causa:** Versão antiga do código tentava atualizar a UI diretamente de uma thread de fundo.  
**Solução:** Atualize para a versão mais recente — esse bug foi corrigido.

---

### Perfil cloud (Deepgram) não inicia

**Verificações:**
1. Confirme que `DEEPGRAM_API_KEY` está preenchida no `.env`
2. Confirme que `TRANSCREVEAI_ALLOW_CLOUD=true` no `.env`
3. Verifique sua conexão com a internet
4. Verifique o saldo/cota da sua conta Deepgram em [console.deepgram.com](https://console.deepgram.com)

---

### Diarização não funciona

**Causa:** Faltam dependências ou o token do HuggingFace não está configurado.  
**Verificação:**
1. Abra o arquivo `.env` na pasta do programa
2. Confirme que `HUGGINGFACE_TOKEN=hf_seu_token_aqui` está presente com o token correto
3. Verifique se o WhisperX está instalado: `.venv\Scripts\pip.exe show whisperx`

---

### Transcrição com muitos erros

**Dicas para melhorar a precisão:**
- Use um **modelo maior** (`large-v3` ou `distil-large-v3`)
- Especifique o **idioma** em vez de usar detecção automática
- Aumente o **tamanho do feixe** para 8 ou 10
- Garanta que o áudio tenha boa qualidade (sem muito ruído de fundo)
- Verifique se o **VAD** está ativado

---

*TranscreveAI — Processamento de fala local e cloud com OpenAI Whisper + Deepgram.*


---

## Índice

1. [O que é o TranscreveAI?](#1-o-que-é-o-transcreve-ai)
2. [Requisitos do Sistema](#2-requisitos-do-sistema)
3. [Como Executar](#3-como-executar)
4. [Tour pela Interface](#4-tour-pela-interface)
   - [Aba Transcrição](#aba-transcrição)
   - [Aba Tempo Real](#aba-tempo-real)
   - [Aba Configurações](#aba-configurações)
5. [Referência de Configurações](#5-referência-de-configurações)
6. [Passo a Passo: Transcrever um Arquivo](#6-passo-a-passo-transcrever-um-arquivo)
7. [Exportar Resultados](#7-exportar-resultados)
8. [Modo Tempo Real](#8-modo-tempo-real)
9. [Atalhos de Teclado](#9-atalhos-de-teclado)
10. [Perguntas Frequentes (FAQ)](#10-perguntas-frequentes-faq)
11. [Solução de Problemas](#11-solução-de-problemas)

---

## 1. O que é o TranscreveAI?

O TranscreveAI converte fala em texto usando o modelo de IA **OpenAI Whisper** (via `faster-whisper`),
que funciona inteiramente no seu computador, sem conexão com a internet durante a transcrição.

**O que ele faz:**
- Transcreve arquivos de áudio e vídeo (MP3, WAV, MP4, MKV e muitos outros formatos)
- Detecta automaticamente o idioma falado
- Gera legendas nos formatos SRT e VTT
- Exporta a transcrição em texto simples, Markdown e JSON
- Transcreve em tempo real a partir do microfone ou áudio do sistema
- Identifica quem está falando (diarização, recurso opcional)

---

## 2. Requisitos do Sistema

| Componente         | Mínimo                         | Recomendado                      |
|--------------------|--------------------------------|----------------------------------|
| Sistema Operacional | Windows 10/11 (64-bit)       | Windows 11 (64-bit)              |
| Python             | 3.10 ou superior (até 3.12)   | Python 3.12                      |
| RAM                | 8 GB                           | 16 GB ou mais                    |
| GPU                | Não obrigatória (CPU funciona) | NVIDIA com ≥ 4 GB VRAM (CUDA)    |
| Armazenamento      | 2 GB livres (modelos em cache) | 10 GB (todos os modelos)         |
| FFmpeg             | Obrigatório                    | Instalado via `winget`           |

> **Nota sobre GPU:** Uma GPU NVIDIA acelera a transcrição em até 10×.  
> Sem GPU, use os modelos `tiny`, `base` ou `small` para velocidade aceitável na CPU.

### Instalação do FFmpeg (se necessário)

Abra o **PowerShell** ou **Terminal** e execute:

```powershell
winget install yt-dlp.FFmpeg
```

Reinicie o computador (ou o terminal) após a instalação.

---

## 3. Como Executar

### Opção A — Duplo clique (mais fácil)

1. Abra a pasta do TranscreveAI no Explorer
2. Dê duplo clique em **`TranscreveAI.bat`**
3. Uma janela de terminal abrirá brevemente e então a interface gráfica aparecerá

### Opção B — Terminal

```powershell
cd d:\Projetos\AWS\TranscreveAi
.venv\Scripts\python.exe -m app.main
```

### Primeiro uso

Na primeira vez que executar um modelo (ex.: `large-v3`), o TranscreveAI baixará
automaticamente os pesos do modelo do Hugging Face. Isso pode levar alguns minutos
dependendo da sua internet (~1–3 GB por modelo). Os modelos ficam em cache em:

```
C:\Users\<seu-usuário>\.cache\huggingface\hub\
```

Nas próximas execuções, o modelo carrega diretamente do disco (mais rápido).

---

## 4. Tour pela Interface

### Aba Transcrição

Esta é a aba principal. Aqui você adiciona e gerencia os arquivos a transcrever.

```
┌─────────────────────────────────────────────────────────────────┐
│ [➕ Adicionar Arquivos] [⏹ Cancelar] [💾 Exportar] [📁 Export.] │
│ 💡 Arraste e solte arquivos aqui                                 │
├─────────┬────────┬──────────┬──────────┬────────────┬───────────┤
│ Arquivo │ Idioma │ Duração  │  Status  │  Progresso │   Etapa   │
├─────────┼────────┼──────────┼──────────┼────────────┼───────────┤
│ audio.mp3│  PT   │  5:32    │ concluído│ ████████ 100%│ finaliz. │
└─────────┴────────┴──────────┴──────────┴────────────┴───────────┘
│ Transcrição em Andamento                                         │
│ [0.0s → 3.2s]  Olá, bem-vindos ao podcast...                   │
└─────────────────────────────────────────────────────────────────┘
```

**Botões:**
- **➕ Adicionar Arquivos** — Abre o seletor de arquivos (Ctrl+O)
- **⏹ Cancelar** — Cancela o job selecionado na tabela
- **💾 Exportar** — Salva a transcrição concluída (Ctrl+E)
- **📁 Exportações** — Abre a pasta de saída no Explorer

**Tabela de Jobs:**
- Cada linha representa um arquivo sendo processado
- **Arrastar e soltar:** Arraste arquivos do Explorer diretamente para a tabela
- **Clique com botão direito** em qualquer linha para abrir o menu de contexto:
  - Exportar transcrição
  - Copiar texto para área de transferência
  - Cancelar job
  - Remover da lista

**Cores de Status:**
| Cor      | Significado                     |
|----------|---------------------------------|
| Cinza    | Na fila (aguardando)            |
| Azul     | Processando agora               |
| Verde    | Concluído com sucesso           |
| Vermelho | Falha durante a transcrição     |
| Laranja  | Cancelado pelo usuário          |

### Aba Tempo Real

Transcreve áudio diretamente do microfone ou do áudio do sistema em tempo real.

> ⚠️ A qualidade é menor que transcrever arquivos completos, pois cada janela de áudio
> é processada de forma independente, sem contexto das janelas anteriores.

**Controles:**
- **Fonte de áudio:** Microfone ou loopback (áudio do sistema)
- **Dispositivo:** Microfone específico a usar
- **Janela de captura:** Tamanho da janela de áudio em segundos

### Aba Configurações

Todas as configurações técnicas do modelo e do hardware.  
Ver [Seção 5](#5-referência-de-configurações) para detalhes completos.

---

## 5. Referência de Configurações

### Modelo de Reconhecimento de Fala

| Modelo            | Requer GPU? | Velocidade | Qualidade | VRAM estimada |
|-------------------|-------------|------------|-----------|---------------|
| `tiny`            | Não         | Muito alta | Baixa     | —             |
| `base`            | Não         | Alta       | Razoável  | —             |
| `small`           | Não         | Alta       | Boa       | —             |
| `medium`          | Recomendada | Média      | Muito boa | ~2 GB         |
| `large-v2`        | Sim         | Baixa      | Excelente | ~5 GB         |
| `large-v3`        | Sim         | Baixa      | Excelente | ~5 GB         |
| `distil-large-v3` | Sim         | Alta ★     | Excelente | ~3 GB         |
| `distil-medium.en`| Sim         | Alta       | Boa (en)  | ~1.5 GB       |

> **Recomendação para Português (pt-BR) com GPU:** `distil-large-v3` (melhor custo-benefício)  
> **Sem GPU:** `small` para áudio limpo, `base` para máxima velocidade

---

### Processador (Device)

| Opção                  | Comportamento                                                          |
|------------------------|------------------------------------------------------------------------|
| **Automático**         | Usa GPU NVIDIA se disponível; caso contrário, usa CPU                  |
| **GPU — CUDA (NVIDIA)**| Força uso da GPU. Dá erro se não houver placa NVIDIA compatível        |
| **CPU**                | Sempre usa a CPU. Funciona em qualquer máquina, mas é mais lento       |

---

### Tipo de Cálculo (Compute Type)

Define a precisão numérica dos cálculos do modelo:

| Opção           | GPU/CPU | Qualidade | Velocidade | VRAM       |
|-----------------|---------|-----------|------------|------------|
| **Automático**  | Ambos   | —         | —          | —          |
| **float16**     | GPU     | Máxima    | Alta       | Normal     |
| **int8_float16**| GPU     | Ótima     | Alta       | ~30% menos |
| **int8**        | Ambos   | Boa       | Muito alta | Mínima     |
| **float32**     | Ambos   | Máxima    | Baixa      | 2× mais    |

> Se aparecer erro **"CUDA out of memory"**, troque para `int8_float16` e reduza o batch para 4.

---

### Tamanho do Lote (Batch Size)

Quantos segmentos de áudio são processados ao mesmo tempo:
- **1–4:** Mínimo de VRAM, mais lento
- **8:** Padrão, bom equilíbrio (recomendado)
- **16–32:** Mais rápido, exige mais VRAM

---

### Idioma do Áudio

- **Detectar automaticamente:** O modelo analisa os primeiros segundos e decide.  
  Use quando não souber o idioma ou o arquivo tiver múltiplos idiomas.
- **Idioma específico:** Mais rápido e preciso. Para pt-BR, selecione `Português (Brasil)`.

---

### Tarefa

| Opção                  | Resultado                                                     |
|------------------------|---------------------------------------------------------------|
| **Transcrever**        | Texto no mesmo idioma do áudio (ex.: áudio PT → texto PT)    |
| **Traduzir para Inglês**| Converte o áudio diretamente para inglês, independente do idioma original |

---

### VAD — Detecção de Voz (Silero)

O VAD (Voice Activity Detection) remove silêncios do áudio antes de enviar ao modelo:
- **Ativo (recomendado):** Mais rápido, evita transcrição de ruídos e silêncios
- **Inativo:** Útil em raros casos de áudio muito silencioso ou com pausas longas e significativas

---

### Timestamps por Palavra

- **Desativado (padrão):** Gera timestamps por segmento (ex.: `[0.0s → 5.3s]`)
- **Ativo:** Gera timestamps para cada palavra individual
  - Útil para: karaokê, sincronização precisa de legendas, análise de fala
  - ⚠️ Aumenta significativamente o tempo de processamento

---

### Tamanho do Feixe (Beam Size)

Controla a estratégia de decodificação do modelo:
- **1:** Decodificação gulosa — mais rápido, menor qualidade
- **5:** Padrão — excelente equilíbrio ★ recomendado
- **10:** Máxima precisão — mais lento

---

### Diarização de Falantes

Identifica automaticamente quem está falando em cada trecho, adicionando rótulos como `SPEAKER_00`, `SPEAKER_01`.

**Requisitos para ativar:**
1. Instalar WhisperX: `pip install whisperx`
2. Criar conta em [huggingface.co](https://huggingface.co)
3. Aceitar os termos do modelo [pyannote/speaker-diarization-3.1](https://huggingface.co/pyannote/speaker-diarization-3.1)
4. Gerar um token em [huggingface.co/settings/tokens](https://huggingface.co/settings/tokens)
5. Adicionar ao arquivo `.env` na pasta do programa:
   ```
   HF_TOKEN=hf_seu_token_aqui
   ```

---

## 6. Passo a Passo: Transcrever um Arquivo

### Passo 1 — Abra o TranscreveAI

Dê duplo clique em `TranscreveAI.bat` ou execute via terminal.

### Passo 2 — Configure o Modelo (opcional)

Clique na aba **⚙ Configurações** e selecione:
- **Modelo:** Para pt-BR com GPU, recomenda-se `distil-large-v3`
- **Idioma:** Selecione `Português (Brasil)` para melhor precisão
- Demais configurações podem permanecer no padrão

### Passo 3 — Adicione o Arquivo

Opção A: Clique em **➕ Adicionar Arquivos…** e selecione seu arquivo  
Opção B: Arraste o arquivo do Explorer e solte diretamente na tabela

### Passo 4 — Aguarde o Processamento

- O status mudará de **aguardando** → **processando** → **concluído**
- A barra de progresso mostra o andamento
- Os segmentos aparecem em tempo real no painel "Transcrição em Andamento"

### Passo 5 — Exporte o Resultado

1. Selecione a linha do job na tabela (clique nela)
2. Clique em **💾 Exportar…** ou clique com botão direito → **Exportar transcrição…**
3. Escolha uma pasta de destino
4. Os arquivos serão salvos automaticamente em todos os formatos (TXT, MD, JSON, SRT, VTT)

---

## 7. Exportar Resultados

Após a conclusão, você pode exportar em 5 formatos:

| Formato  | Extensão | Uso                                             |
|----------|----------|-------------------------------------------------|
| Texto    | `.txt`   | Leitura simples, colar em documentos            |
| Markdown | `.md`    | Documentação com timestamps formatados          |
| JSON     | `.json`  | Integração com outros sistemas, timestamps completos |
| SRT      | `.srt`   | Legendas para VLC, PotPlayer, DaVinci Resolve   |
| VTT      | `.vtt`   | Legendas para web (tag `<video>` do HTML5)      |

**Para copiar o texto rapidamente** sem exportar:  
Clique com botão direito na linha → **📋 Copiar texto completo**  
O texto vai diretamente para a área de transferência (Ctrl+V para colar).

---

## 8. Modo Tempo Real

O Modo Tempo Real transcreve enquanto você fala, ideal para:
- Legendar chamadas de vídeo
- Ditar textos por voz
- Transcrever áudio que está tocando no PC

### Como usar:

1. Clique na aba **🔴 Tempo Real**
2. Selecione a **Fonte de áudio:**
   - 🎤 **Microfone** — captura sua voz
   - 🔊 **Áudio do Sistema** — captura tudo que está tocando no PC  
     *(requer instalação: `pip install soundcard`)*
3. Selecione o **Dispositivo** específico (ou mantenha o padrão)
4. Ajuste a **Janela de captura** (5s é um bom ponto de partida)
5. Clique em **▶ Iniciar Captura**
6. Fale ou reproduza o áudio — o texto aparecerá automaticamente
7. Clique em **⏹ Parar Captura** quando terminar

> **Dica:** Use o modelo `small` ou `distil-large-v3` para menor latência no modo tempo real.

---

## 9. Atalhos de Teclado

| Atalho     | Ação                              |
|------------|-----------------------------------|
| `Ctrl+O`   | Abrir seletor de arquivos         |
| `Ctrl+E`   | Exportar job selecionado          |
| `Ctrl+Q`   | Sair do programa                  |
| Botão Dir. | Menu de contexto na tabela        |

---

## 10. Perguntas Frequentes (FAQ)

**P: O TranscreveAI envia meus arquivos para a internet?**  
R: Não. O processamento é 100% local. Os únicos dados que saem são o download inicial dos modelos Whisper do Hugging Face.

---

**P: Quanto tempo leva para transcrever um arquivo?**  
R: Depende do modelo, hardware e duração do áudio:
- Com GPU NVIDIA + `large-v3`: ~1 minuto para cada 6 minutos de áudio
- Com CPU + `small`: ~1 minuto para cada minuto de áudio
- Com GPU + `distil-large-v3`: ~1 minuto para cada 30 minutos de áudio

---

**P: Posso transcrever vários arquivos ao mesmo tempo?**  
R: Os arquivos são processados em fila (um por vez). Você pode adicionar vários — eles serão processados na ordem em que foram adicionados.

---

**P: Por que a primeira transcrição demora muito?**  
R: O modelo é baixado na primeira execução (~1–3 GB). Além disso, o PyTorch carrega as DLLs CUDA na primeira vez (~30 segundos). Nas próximas vezes será mais rápido.

---

**P: O idioma foi detectado errado. Como corrigir?**  
R: Vá em **⚙ Configurações** → **Idioma do áudio** e selecione o idioma correto. Isso força o modelo a usar o idioma especificado em vez de tentar detectar automaticamente.

---

**P: Como instalar o modo loopback (áudio do sistema)?**  
R: Abra o terminal e execute:
```powershell
d:\Projetos\AWS\TranscreveAi\.venv\Scripts\pip.exe install soundcard
```
Reinicie o TranscreveAI.

---

**P: Onde ficam os arquivos exportados?**  
R: Por padrão em `C:\Users\<usuário>\.transcreveai\exports\`.  
Clique em **📁 Exportações** para abrir essa pasta no Explorer.

---

**P: Posso usar o TranscreveAI offline?**  
R: Sim, após os modelos serem baixados uma vez, o programa funciona completamente offline.

---

## 11. Solução de Problemas

### "FFmpeg não encontrado"

**Causa:** O FFmpeg não está instalado ou não está no PATH do sistema.  
**Solução:**
```powershell
winget install yt-dlp.FFmpeg
```
Reinicie o computador e tente novamente.

---

### "CUDA out of memory" ou falha de GPU

**Causa:** O modelo usa mais VRAM do que sua placa tem disponível.  
**Soluções (tente na ordem):**
1. Troque o **Tipo de cálculo** para `int8_float16`
2. Reduza o **Tamanho do lote** para `4` ou `2`
3. Use um modelo menor (`distil-large-v3` → `medium` → `small`)

---

### A janela abre mas o aplicativo trava na inicialização

**Causa:** O PyTorch está carregando as DLLs CUDA pela primeira vez.  
**Solução:** Aguarde 30–60 segundos. O carregamento inicial é demorado apenas uma vez por sessão.

---

### O modelo não é encontrado / erro de download

**Causa:** Falha no download dos pesos do modelo.  
**Solução:**
1. Verifique sua conexão com a internet
2. Tente novamente — o download é retomado de onde parou
3. Os modelos ficam em: `C:\Users\<usuário>\.cache\huggingface\hub\`

---

### Erro ao fechar com job em andamento

**Causa:** O programa pergunta se deve cancelar os jobs ativos antes de fechar.  
**Solução:** Clique "Sim" para cancelar e sair, ou "Não" para continuar aguardando.

---

### Diarização não funciona

**Causa:** Faltam dependências ou o token do HuggingFace não está configurado.  
**Verificação:**
1. Abra o arquivo `.env` na pasta do programa
2. Confirme que `HF_TOKEN=hf_seu_token_aqui` está presente com o token correto
3. Verifique se o WhisperX está instalado: `.venv\Scripts\pip.exe show whisperx`

---

### Transcrição com muitos erros

**Dicas para melhorar a precisão:**
- Use um **modelo maior** (`large-v3` ou `distil-large-v3`)
- Especifique o **idioma** em vez de usar detecção automática
- Aumente o **tamanho do feixe** para 8 ou 10
- Garanta que o áudio tenha boa qualidade (sem muito ruído de fundo)
- Verifique se o **VAD** está ativado

---

*TranscreveAI — Processamento de fala local com OpenAI Whisper.*
