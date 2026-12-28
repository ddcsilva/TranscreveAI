# Arquitetura do TranscreveAI

A janela Qt tem três páginas: biblioteca, gravação e ajustes. Os fluxos convergem no SQLite. Uma sessão salva pode ser pesquisada ou exportada sem carregar o modelo de reconhecimento novamente.

## Transcrição de arquivos

1. A janela cria um conjunto de parâmetros para os arquivos selecionados. A fila FIFO mantém um sinal de cancelamento para cada tarefa.
2. O `JobWorker` roda em uma QThread. Registra o início no banco, executa o pipeline e comunica progresso, segmentos e estado à interface.
3. O ffprobe lê os metadados. O FFmpeg extrai WAV mono PCM de 16 kHz em um diretório temporário exclusivo. A normalização de volume é opcional. O diretório é descartado após sucesso, falha ou cancelamento.
4. O motor carrega o modelo pelo nome, dispositivo e precisão. A transcrição pode incluir VAD e marcas por palavra. Quando a diarização está ativa, o sherpa-onnx estima os turnos de fala. O aplicativo usa a sobreposição entre os turnos e as palavras para separar as trocas de voz. Se o alinhamento estiver incompleto, mantém o texto original e atribui o falante com maior tempo de fala no segmento. Só armazena as marcas por palavra quando solicitado.
5. A aplicação persiste o resultado e o idioma reconhecido. O histórico também registra falhas e cancelamentos processados pelo worker.

## Interface

A [janela](../app/ui/main_window.py) cuida da navegação, da fila e do encerramento. As [páginas](../app/ui/pages) não conversam entre si, só emitem sinais. O identificador da tarefa na fila é o mesmo da sessão no banco. Por isso a [biblioteca](../app/ui/pages/library.py) mostra o que está em andamento e o que já foi salvo em uma lista só.

O [tema](../app/ui/theme.py) concentra as cores claras e escuras, a fonte e os ícones em SVG. A folha `base.qss` recebe esses valores. Os testes verificam o contraste mínimo de 4,5:1 nos textos. As escolhas feitas em Ajustes ficam na tabela `settings` do banco e só registram o que difere do `.env`.

As leituras e gravações no banco rodam em um [conjunto de threads](../app/ui/tasks.py), para a janela continuar respondendo.

## Persistência e busca

O [schema SQLite](../app/database/schema.py) usa WAL, chaves estrangeiras e FTS5. Gatilhos sincronizam os índices de texto. A versão 6 preserva os metadados da versão 5. A conexão cria e verifica um backup antes da migração, aplica as alterações em uma transação e recusa esquemas mais novos.

| Dados | Tabelas |
| --- | --- |
| Arquivos e fila | `media_files`, `transcription_jobs`, `result_metadata` |
| Falas | `segments`, `words`, `speakers` |
| Captura | `realtime_sessions`, `realtime_events` |
| Revisões | `review_versions`, `review_fts` |
| Gravações e retenção | `recording_tracks`, `pending_deletions`, `settings` |
| Controle de análises | `analysis_state` |
| Insights | `ai_summaries`, `ai_topics`, `ai_highlights` |

O [serviço de sessões](../app/database/session_service.py) consulta as duas origens com SQL parametrizado. A busca combina o índice de texto, com prefixo e palavras em qualquer ordem, e o nome do arquivo. Para a captura, reconstrói a versão final mais recente de cada segmento. A exclusão remove os registros derivados em uma transação. O texto permanece disponível nos arquivos que o usuário já exportou.

## Insights

Um loop de asyncio separado da thread gráfica executa as requisições de modelo. O pipeline divide a transcrição em trechos, gera resumos parciais e os consolida em etapas. Depois extrai tópicos e destaques. O repositório grava o conjunto completo em uma transação, preservando o resultado anterior se a nova geração falhar.

Ollama local é o padrão. O cliente Gemini requer chave e permissão de nuvem. O histórico recupera os insights já calculados sem fazer outra chamada ao modelo.

## Revisões e arquivos

O par de origem e identificador distingue arquivos e capturas. A versão zero é reconstruída dos dados originais. Cada versão posterior guarda as diferenças em relação à origem, sem copiar áudio ou palavras. A maior revisão humana identifica o texto atual. A mesma transação compara a versão esperada, atualiza o FTS e remove revisões antigas. Uma análise só substitui a anterior quando a sessão, a revisão e o pedido continuam válidos.

A gravação e a transcrição usam [um relógio comum](hybrid-realtime.md). A remoção de áudio registra primeiro o pedido no banco. Depois da confirmação da transação, a biblioteca verifica o caminho, o marcador da reunião e os metadados do arquivo. Pedidos pendentes sobrevivem ao encerramento. A recuperação usa uma trava por sessão para evitar interromper outra instância ativa.

## Limites

- A fila pendente fica na memória. Uma tarefa interrompida aparece como falha na abertura seguinte e pode ser repetida.
- A identificação de falantes é uma estimativa por intervalo e não reconhece pessoas pelo nome.
- A busca é textual. A aplicação não mantém um índice vetorial.
- O cancelamento da transcrição é cooperativo e pode aguardar FFmpeg ou a inferência atual.

O histórico conserva o [plano original da camada semântica](https://github.com/ddcsilva/transcreve-ai/blob/d6f14d67fc3347bee1863224b67e72435b97a6d5/docs/semantic-layer-plan.md) e o [roteiro inicial](https://github.com/ddcsilva/transcreve-ai/blob/d6f14d67fc3347bee1863224b67e72435b97a6d5/docs/roadmap.md).
