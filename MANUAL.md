# Manual do TranscreveAI

> **TranscreveAI** é uma plataforma de transcrição de áudio e vídeo 100% local.  
> Seus arquivos **nunca** são enviados para a internet — tudo roda na sua máquina.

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
