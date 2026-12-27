# Manual do TranscreveAI

[Instalação](docs/setup.md) · [Perfis de tempo real](docs/hybrid-realtime.md) · [Início](README.md)

## Transcrever uma gravação

Na aba **Configurações**, escolha o modelo e o idioma. Se a fala estiver em português, selecione **Português (Brasil)**. A detecção automática também está disponível. A opção de tradução gera texto em inglês e requer um modelo multilíngue com suporte a tradução, como `small` ou `medium`.

| Ajuste | Quando usar |
| --- | --- |
| CPU, int8, lote 1 | Primeiro teste ou pouca memória disponível |
| CUDA, precisão automática | Ambiente com GPU NVIDIA e bibliotecas compatíveis |
| Detecção de voz | Ignorar silêncios prolongados |
| Normalizar volume | Gravações de volume baixo ou irregular, com uma etapa extra no FFmpeg |
| Marcas por palavra | Análise detalhada no JSON |
| Diarização | Identificar falantes por rótulos anônimos, com o complemento instalado |

Pressione **Ctrl+O** ou arraste um ou mais arquivos para a tabela. Cada tarefa conserva os parâmetros selecionados quando entrou na fila. Com a diarização ativa, os trechos aparecem após a separação das vozes. Nos demais casos, aparecem conforme a transcrição avança. O cancelamento aguarda a etapa em andamento devolver o controle ao aplicativo.

## Salvar e compartilhar

Selecione uma tarefa concluída e pressione **Ctrl+E**. Marque os formatos desejados e escolha uma pasta. O programa cria uma subpasta para a transcrição. O menu de contexto também permite copiar o texto completo.

**Remover da lista** retira a linha da tela. Para excluir o registro do banco, abra **Sessões**, selecione a sessão e confirme **Excluir Sessão**. Essa operação remove segmentos, palavras e insights associados. A gravação de origem, arquivos já exportados e registros de diagnóstico permanecem no disco.

## Consultar sessões

Pesquise uma palavra ou sequência de palavras. A busca usa o texto da transcrição. Apague a consulta e clique em **Buscar** para voltar à lista geral. Clique duas vezes em uma sessão para ler os segmentos, consultar insights ou reexportar um formato. A lista mostra até 100 sessões por consulta.

## Gravar em tempo real

Escolha a fonte e o perfil em **Tempo Real**. Para um primeiro teste local, use o microfone e o perfil **Economy**. Clique em **Iniciar Captura**, fale e depois clique em **Parar Captura**. A sessão pode ser exportada pela própria aba ou pelo histórico. O tempo de resposta depende do modelo e do hardware. Janelas de áudio sobrepostas podem gerar repetições.

Só grave conversas que você tenha autorização para registrar. O perfil **Ultra Realtime** envia áudio ao Deepgram. Antes de ativá-lo, leia os [requisitos de configuração](docs/setup.md#recursos-opcionais).

## Gerar insights

1. Configure Ollama ou Gemini conforme o [guia de instalação](docs/setup.md).
2. Abra uma sessão com segmentos e selecione **Insights**.
3. Clique em **Gerar Insights**. O aplicativo divide o conteúdo em trechos, resume cada um e combina as respostas.
4. Confira o resumo e os destaques na gravação. Os horários indicam o intervalo do trecho analisado.
5. Copie o resultado ou exporte como Markdown ou TXT.

A geração automática, se ativada, usa o provedor selecionado ao concluir uma transcrição de arquivo. Com Gemini habilitado, isso envia o texto ao Google. Desative a opção ao trabalhar com material confidencial.

## Problemas comuns

| Sintoma | Verificação |
| --- | --- |
| FFmpeg ausente | Execute `ffmpeg -version` e `ffprobe -version` no terminal em que abre o programa. Reinicie após ajustar o PATH. |
| Modelo não inicia | Confira a conexão para o primeiro download e o espaço disponível. Tente `small` em CPU. |
| Uso de memória alto | Reduza o lote para 1 e escolha um modelo menor. |
| Sem falantes identificados | Confira a instalação do [complemento de diarização](docs/setup.md#recursos-opcionais) e a conexão no primeiro download. A transcrição continua mesmo se a diarização falhar. |
| Loopback indisponível | Confira o complemento `loopback` e o monitor da saída padrão. O aplicativo interrompe a abertura se não encontrar o monitor correspondente. |
| Microfone indisponível | Confira as permissões do sistema, o dispositivo escolhido e o PortAudio. |
| Ollama indisponível | Verifique se o servidor está ativo e se o nome selecionado aparece em `ollama list`. |

Pressione **Ctrl+Q** para fechar. Se houver tarefas em andamento, a interface solicitará confirmação antes de cancelá-las.
