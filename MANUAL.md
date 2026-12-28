# Manual do TranscreveAI

[Instalação](docs/setup.md) · [Perfis de captura](docs/hybrid-realtime.md) · [Início](README.pt-BR.md)

A lateral tem três áreas. A **Biblioteca** reúne os arquivos transcritos e as gravações. **Gravar** transcreve uma conversa ao vivo. **Ajustes** guarda as escolhas, que continuam valendo na próxima abertura.

## Transcrever um arquivo

Pressione **Ctrl+O**, use **Adicionar** ou solte um ou mais arquivos em qualquer ponto da janela. Cada arquivo aparece no topo da biblioteca, em **Em andamento**. Um traço amarelo avança sob o nome conforme o progresso. O texto surge à direita enquanto a transcrição acontece. Com **Separar as vozes** ligado, as falas aparecem depois da separação.

Os arquivos são processados um por vez e conservam os ajustes de quando foram adicionados. O cancelamento espera a etapa atual terminar. Se um arquivo falhar, a sessão mostra o motivo e o botão **Tentar de novo**.

Em **Ajustes**, comece por estes campos:

| Ajuste | Quando usar |
| --- | --- |
| Idioma do áudio | Escolha o idioma se souber. A detecção automática também funciona |
| Modelo | **Turbo** é o padrão. Prefira **Small** em computadores sem placa NVIDIA |
| Separar as vozes | Marca quem fala com rótulos anônimos. Requer o [complemento de diarização](docs/setup.md#recursos-opcionais) |
| Aparência | Clara, escura ou igual ao sistema |

O grupo **Avançado** reúne o restante:

| Ajuste | Quando usar |
| --- | --- |
| Resultado | Traduzir para inglês. Requer um modelo com tradução, como **Small** ou **Medium**. O aplicativo avisa quando o modelo escolhido não traduz |
| Processador e precisão do cálculo | Deixe no automático, exceto para resolver falta de memória |
| Trechos por vez | Reduza para 4 ou 2 se faltar memória |
| Alternativas avaliadas | 1 é o mais rápido, 5 é o padrão |
| Pular os silêncios | Recomendado. Detecta onde há voz antes de transcrever |
| Nivelar o volume | Gravações baixas ou irregulares, com uma etapa extra no FFmpeg |
| Marcar o tempo de cada palavra | Análise detalhada na exportação em dados |

**Restaurar padrões** volta aos valores do `.env` ou, sem ele, aos do aplicativo.

## Encontrar uma sessão

A busca aceita o começo de uma palavra, várias palavras em qualquer ordem e o nome do arquivo. Acentos e maiúsculas não importam. Use **Arquivos** e **Gravações** para filtrar e **Mostrar mais** para ver sessões antigas.

Um clique abre a sessão. Se havia uma busca, o texto já abre na primeira ocorrência, com o trecho grifado. **Ctrl+F** procura dentro da sessão aberta.

## Revisar e ouvir

1. Clique no horário de uma fala para ouvi-la. A fala que está tocando fica grifada. **Espaço** pausa e continua. O botão de volume ajusta ou silencia cada faixa sem alterar a gravação.
2. Dê um duplo clique no texto ou no nome para corrigir. **Enter** confirma e **Esc** desfaz.
3. Em **Mais**, use **Nomear falante** para dar nome a quem fala. O diálogo mostra quantas falas serão alteradas.
4. O salvamento é automático. Trocar de sessão ou fechar o aplicativo espera a escrita terminar. **Ctrl+S** salva na hora. Se não for possível salvar, você escolhe entre continuar editando e descartar.
5. **Versões** mostra o que mudou em cada salvamento e permite voltar a qualquer uma, inclusive à original. Voltar cria uma nova versão.

O limite inicial é de 20 versões além da original. Mude-o em **Ajustes**, no grupo **Gravações e revisões**. O próximo salvamento com mudanças aplica o limite à sessão. Se você mudar o texto de uma fala, a exportação em dados omite as marcas das palavras desse trecho até a volta do texto original.

Para arquivos importados, o áudio é lido do local de origem. Se o arquivo foi movido, ainda é possível corrigir, copiar e exportar o texto.

Sessões transcritas até a versão 0.2.0 podem ter falas longas, de quase 30 segundos. Use **Mais** e **Transcrever de novo** para obter frases curtas. A sessão antiga continua na biblioteca com suas revisões.

## Exportar

Abra a sessão e use **Exportar** ou **Ctrl+E**. Marque um ou mais formatos e confira a pasta. O diálogo lembra a última escolha enquanto o aplicativo estiver aberto e pergunta antes de substituir um arquivo. Para copiar o texto inteiro, use **Mais** e **Copiar texto**.

## Gravar uma conversa

1. Escolha **Microfone**, **Som do computador** ou **Os dois**. As duas últimas opções requerem o extra `loopback`.
2. Marque **Guardar também o áudio** se quiser ouvir depois. Sem isso, só o texto é salvo. A opção volta desmarcada na próxima gravação.
3. Clique em **Começar** e espere o fim da preparação. O primeiro uso de um modelo inclui o download dele.
4. O texto em cinza é provisório. Ele fica definitivo quando há uma pausa na fala. Se todos falam o mesmo idioma, escolha-o em **Mais opções** para um resultado melhor.
5. Ao terminar, clique em **Parar** e aguarde as últimas falas. A sessão abre na biblioteca.

Só grave conversas que você tenha autorização para registrar. Em **Mais opções** ficam o [perfil](docs/hybrid-realtime.md), o microfone, o idioma e o teste de níveis, que ouve por 3 segundos e descarta as amostras. O perfil **Deepgram, na nuvem** envia o áudio para fora do computador e pede confirmação. Leia antes os [requisitos de configuração](docs/setup.md#recursos-opcionais).

Use fones ao gravar as duas fontes, para reduzir o eco. A captura transcreve uma mistura. Todos os sons remotos ficam na mesma faixa, incluindo alertas do sistema.

Uma sessão marcada como **incompleta** pode ter lacunas. A mensagem informa o motivo, como queda de conexão, falha de dispositivo ou sobrecarga.

## Biblioteca de gravações

Por padrão o áudio fica em `recordings` dentro do diretório de dados. Em **Ajustes**, no grupo **Gravações e revisões**, escolha outra pasta e clique em **Salvar**. A mudança só vale para novas gravações. Cada uma fica numa pasta com data, hora e identificador próprio.

| Ação | Efeito |
| --- | --- |
| Apagar áudio antigo: Nunca | Padrão inicial. Não há vencimento |
| Prazo de 7 a 90 dias ou outro | Conta a partir do fim da captura. A confirmação informa quantas gravações já passaram do prazo. A limpeza roda ao salvar, ao abrir o aplicativo e a cada hora de uso |
| Proteger áudio | Impede a limpeza automática daquela sessão. Retirar a proteção pode liberar a exclusão na próxima verificação |
| Excluir áudio | Apaga as faixas após confirmação e mantém o texto, as versões e as análises |
| Excluir sessão | Remove o texto, as versões, as análises e as faixas da biblioteca, inclusive as protegidas, após confirmação |

As três últimas ações ficam em **Mais**, na sessão, e no botão direito da lista. Arquivos importados, exportações, cópias antigas do banco e registros de diagnóstico permanecem no disco.

Se o disco das gravações estiver desconectado, reconecte-o e clique em **Verificar pendências**. Uma faixa alterada ou substituída pode exigir conferência manual. A limpeza não apaga pastas inteiras. Evite renomear os arquivos e preserve o marcador oculto `.owner`.

Se o programa fechar abruptamente, a próxima abertura tenta recuperar os blocos gravados, sinaliza a sessão como incompleta e protege as faixas recuperadas. O áudio recuperado pode conter falas ainda não transcritas. Arquivos que estavam sendo transcritos aparecem como falha, com **Tentar de novo**. As cópias de segurança não acompanham as exclusões posteriores.

## Gerar insights

1. Configure Ollama ou Gemini conforme o [guia de instalação](docs/setup.md) e escolha o modelo em **Ajustes**.
2. Abra uma sessão e selecione **Insights**. A tela informa para onde o texto será enviado.
3. Clique em **Gerar insights**. O aplicativo divide o conteúdo em trechos, resume cada um e combina as respostas.
4. Confira o resumo na gravação. Um clique no horário de um destaque leva até a fala.
5. Copie o resultado ou salve como Markdown ou TXT.

Uma edição mantém a análise anterior e mostra que ela está desatualizada. Use **Gerar de novo** quando quiser atualizar. Se a atualização falhar, a análise anterior continua disponível. A cópia de uma análise desatualizada inclui o aviso de versão.

A geração automática, se ativada, usa o modelo selecionado ao concluir cada arquivo. Com Gemini, isso envia o texto ao Google. Desative a opção ao trabalhar com material confidencial.

## Atalhos

| Tecla | Ação |
| --- | --- |
| Ctrl+O | Adicionar arquivos |
| Ctrl+E | Exportar a sessão aberta |
| Ctrl+F | Localizar no texto ou na biblioteca |
| Ctrl+S | Salvar a edição |
| Espaço | Ouvir ou pausar, fora da edição |
| Ctrl+Q | Sair. Com transcrições em andamento, o aplicativo pede confirmação |

## Problemas comuns

| Sintoma | Verificação |
| --- | --- |
| Falta o FFmpeg | Instale conforme a mensagem e clique em **Verificar de novo**. Se persistir, confira o PATH com `ffmpeg -version` e reinicie |
| Modelo não inicia | Confira a conexão para o primeiro download e o espaço disponível. Tente **Small** em CPU |
| Uso de memória alto | Reduza **Trechos por vez** e escolha um modelo menor |
| Sem falantes identificados | Confira a instalação do [complemento de diarização](docs/setup.md#recursos-opcionais) e a conexão no primeiro download. A transcrição continua mesmo se a separação falhar |
| Som do computador indisponível | Confira o complemento `loopback` e a saída de áudio padrão |
| Microfone indisponível | Confira as permissões do sistema, o dispositivo escolhido e o PortAudio |
| Ollama indisponível | Verifique se o servidor está ativo e se o modelo selecionado aparece em `ollama list` |

Em **Ajustes**, o grupo **Diagnóstico** mostra a placa detectada, a pasta dos dados e o que aconteceu nesta execução. **Copiar diagnóstico** reúne essas informações. Revise nomes e caminhos antes de compartilhar.
