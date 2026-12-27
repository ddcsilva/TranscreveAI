# Manual do TranscreveAI

[Instalação](docs/setup.md) · [Perfis de tempo real](docs/hybrid-realtime.md) · [Início](README.pt-BR.md)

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

**Remover da lista** retira a linha da tela. Para excluir o registro do banco, abra **Sessões**, selecione a sessão e confirme **Excluir Sessão**. A confirmação remove do histórico a transcrição original, as revisões, as palavras e as análises. Também solicita a exclusão das faixas gerenciadas pela biblioteca, inclusive as protegidas. Arquivos importados, exportações, cópias antigas do banco e registros de diagnóstico permanecem no disco.

## Consultar sessões

Pesquise uma palavra ou sequência de palavras. A busca usa o texto da transcrição. Apague a consulta e clique em **Buscar** para voltar à lista geral. Clique duas vezes em uma sessão para ler os segmentos, consultar insights ou reexportar um formato. A lista mostra até 100 sessões por consulta.

## Revisar e ouvir

1. Abra uma sessão encerrada e clique em **Revisar e ouvir**. Se pesquisou um termo, o editor procura a primeira ocorrência. Use **Próxima** para avançar.
2. Clique no horário de início. O reprodutor acompanha a fala e permite pausar ou arrastar a posição. O botão com o nome da faixa silencia ou reativa o canal. A barra ao lado ajusta o volume ouvido. Esses controles preservam o áudio original.
3. Dê um duplo clique no texto ou na coluna **Falante**. Confirme com Enter ou ao sair da célula. **Renomear falante** mostra quantas falas com aquele nome serão alteradas.
4. Aguarde **Salvo** ou escolha **Salvar**. O editor agrupa mudanças próximas em uma revisão. **Concluir revisão** espera a escrita terminar. Se outra janela já tiver salvo, copie seu texto antes de descartar o rascunho e reabrir.
5. Escolha uma versão e use **Comparar**. As linhas com sinal de menos pertencem à versão selecionada. As linhas com sinal de mais pertencem à atual. **Restaurar** cria uma nova versão quando o conteúdo muda.

O original é a versão zero. O limite inicial é de 20 revisões adicionais. Mude-o em **Configurações → Gravações e revisões**. O próximo salvamento com mudanças aplica o limite a essa sessão. A busca consulta a versão atual. Os horários dos segmentos são preservados. Se você mudar o texto de um segmento, o JSON omite as marcas individuais das palavras desse trecho até a restauração do texto original.

Para arquivos importados, o reprodutor abre a mídia no caminho de origem. Se ela foi movida, ainda é possível corrigir, copiar e exportar o texto. Cada exportação já salva é independente.

## Gravar em tempo real

Escolha a fonte e o perfil em **Tempo Real**. Para um primeiro teste local, use o microfone e o perfil **Economy**. Clique em **Iniciar Captura**, fale e depois clique em **Parar Captura**. A sessão pode ser exportada pela própria aba ou pelo histórico. O tempo de resposta depende do modelo e do hardware. Janelas de áudio sobrepostas podem gerar repetições.

Só grave conversas que você tenha autorização para registrar. O perfil **Ultra Realtime** envia áudio ao Deepgram. Antes de ativá-lo, leia os [requisitos de configuração](docs/setup.md#recursos-opcionais).

### Duas fontes

Com o extra `loopback`, selecione **Microfone + sistema** em um perfil local. Escolha o microfone e confira a saída padrão do computador. Use fones para reduzir o eco. **Testar níveis por 3 s** mede os picos localmente e descarta as amostras. Se uma fonte não abrir, confira as permissões ou escolha só a outra fonte.

A captura transcreve uma mistura. Todos os sons remotos ficam na mesma faixa, incluindo alertas do sistema. Para guardar o áudio, marque **Salvar áudio desta sessão na biblioteca local** e confirme ao iniciar. A opção volta a ficar desmarcada para a próxima sessão. Sem ela, a transcrição e os metadados permanecem no histórico, sem arquivo de gravação.

Ao parar ou fechar, aguarde **Finalizando**. A exportação fica disponível depois das últimas falas. Uma sessão marcada como **parcial** pode conter lacunas. Confira o áudio se houver falha de dispositivo, falta de espaço ou sobrecarga.

## Biblioteca de gravações

Por padrão o áudio fica em `recordings` dentro do diretório de dados. Em **Configurações → Gravações e revisões**, escolha uma pasta gravável e clique em **Salvar preferências**. A mudança só vale para novas reuniões. Cada gravação fica numa pasta com data, hora e identificador próprio.

| Ação | Efeito |
| --- | --- |
| Somente exclusão manual | Padrão inicial. Não há vencimento. |
| Prazo de 7, 15, 30, 60, 90 dias ou personalizado | Conta a partir do fim da captura. Revise as gravações já vencidas antes de confirmar. A limpeza roda ao aplicar, ao abrir o app e a cada hora de uso. |
| Proteger áudio | Impede a limpeza automática daquela sessão. Retirar a proteção pode liberar a exclusão na próxima verificação. |
| Excluir áudio | Apaga as faixas após confirmação e mantém o texto, as versões e as análises. |
| Excluir Sessão | Remove o conteúdo da sessão, incluindo as faixas da biblioteca, após confirmação. |

Se o disco estiver desconectado, reconecte-o e clique em **Verificar pendências**. Passe o mouse sobre o contador de exclusões pendentes para ver os caminhos. Uma faixa alterada ou substituída pode exigir conferência manual. A limpeza não apaga pastas inteiras. Evite renomear os arquivos e preserve o marcador oculto `.owner`.

Se o programa fechar abruptamente, na próxima verificação ele tenta recuperar os blocos gravados, sinaliza a sessão como parcial e protege as faixas recuperadas. O áudio recuperado pode conter falas ainda não transcritas. As cópias de segurança não acompanham as exclusões posteriores. Gerencie-as separadamente.

## Gerar insights

1. Configure Ollama ou Gemini conforme o [guia de instalação](docs/setup.md).
2. Abra uma sessão com segmentos e selecione **Insights**.
3. Clique em **Gerar Insights**. O aplicativo divide o conteúdo em trechos, resume cada um e combina as respostas.
4. Confira o resumo e os destaques na gravação. Os horários indicam o intervalo do trecho analisado.
5. Copie o resultado ou exporte como Markdown ou TXT.

Uma edição ou restauração mantém a análise anterior e mostra a versão analisada e a atual. Confira o modelo e o destino do texto antes de clicar em **Regerar**. Se a atualização falhar, a análise anterior continua disponível. Copiar ou exportar uma análise desatualizada inclui o aviso de versão.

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
