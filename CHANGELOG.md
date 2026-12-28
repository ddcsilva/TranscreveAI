# Notas de versão

## Não publicado

### Interface

- A fila de arquivos e o histórico formam uma **Biblioteca** única. Texto, áudio, versões e insights da sessão ficam no mesmo lugar. A lateral dá acesso a **Gravar** e **Ajustes**.
- Identidade própria: temas claro e escuro, ícones em SVG e a fonte Atkinson Hyperlegible Next. O amarelo de marca-texto indica a fala que está tocando, o resultado da busca, os destaques e o progresso.
- Os ajustes continuam valendo depois de fechar o aplicativo. **Restaurar padrões** desfaz as mudanças.
- Arquivos podem ser soltos em qualquer ponto da janela. **Transcrever de novo** e **Tentar de novo** repetem uma sessão.
- Um único diálogo exporta um ou mais formatos, para arquivos e gravações.
- Os perfis de captura têm nomes em português. Os códigos do `.env` não mudaram.

### Correções

- O modo padrão juntava quase 30 segundos de fala em um só trecho. Agora cada frase tem seu horário. Sessões antigas podem ser transcritas de novo.
- O texto ao vivo era cortado a cada 1,5 a 3 segundos, no meio das palavras, e cada pedaço podia ser lido em um idioma diferente. Agora cada fala termina em uma pausa e o idioma reconhecido vale para a sessão.
- Tarefas interrompidas por uma queda deixam de aparecer como em andamento para sempre.
- Falhas de conexão e de chave no Deepgram e de carregamento do modelo ao vivo aparecem na tela. O modelo é carregado antes de abrir o microfone, o que evita perder as primeiras falas.
- Se faltar memória na placa de vídeo, o aplicativo libera os modelos em cache e tenta de novo antes de usar a CPU.
- A busca encontra começo de palavra, palavras fora de ordem e nome de arquivo. Erros do banco são mostrados em vez de uma lista vazia.
- O aplicativo avisa quando o modelo escolhido não traduz ou só entende inglês.
- O painel de insights informa o destino real do texto, considera quem falou e avisa se não conseguir salvar o arquivo.
- Legendas SRT deixam de trocar `&` por `&amp;`. Vídeos sem áudio recebem uma mensagem clara.
- Rolar a página de ajustes não altera mais os campos.
- Erros na abertura, como um `.env` inválido, aparecem em um diálogo.

## 0.2.0

A versão estável reúne a revisão de transcrições, o histórico de versões e a gravação local opcional da [candidata](https://github.com/ddcsilva/transcreve-ai/releases/tag/v0.2.0-rc.1). Antes de atualizar uma instalação antiga, consulte o [guia de backup](docs/setup.md#atualização-e-recuperação). A migração para o esquema 6 preserva o histórico. Quem já usa a candidata permanece no mesmo esquema.

### Correções após a candidata

- A captura lê 20 ms por vez e mantém blocos de 100 ms para gravação e transcrição. A mudança reduziu o atraso observado com o microfone interno e o monitor de saída no Fedora com PipeWire. O [teste acústico opcional](docs/hybrid-realtime.md#teste-acústico-opcional) permite medir a diferença em outros equipamentos.
- A normalização de volume protege a conversão para PCM contra amostras não finitas. Isso preserva o silêncio em versões do FFmpeg nas quais uma entrada silenciosa produzia sinal saturado.
- A janela **Sobre** informa a versão do aplicativo. A distribuição de código inclui o manual, os dois READMEs, os scripts de verificação e a suíte de testes.

### Validação e limites

A integração contínua passou a executar os testes e gerar pacotes no Linux e no Windows com Python 3.11 e 3.12. O teste de áudio com dispositivos físicos foi feito em Linux. No Windows os dispositivos foram simulados. As chamadas de nuvem também foram simuladas. A precisão do sincronismo depende do equipamento, do driver e da duração da reunião.

## 0.2.0rc1 · versão candidata

### Revisão de transcrições

- **Sessões → Revisar e ouvir** permite ir direto à fala, corrigir o texto, atribuir nomes, renomear um falante em toda a sessão e copiar o texto.
- O histórico salva revisões automaticamente, preserva o original e permite comparar e restaurar versões. A busca e os cinco formatos de exportação usam o texto atual.
- O painel de insights mantém a análise anterior com aviso quando há mudanças. A atualização após edições é manual.

### Gravação opcional de reuniões

- Perfis locais aceitam microfone e áudio do sistema ao mesmo tempo. A opção de salvar áudio vem desligada. Quando ativada e confirmada, grava cada fonte em WAV separado.
- A biblioteca permite escolher uma pasta, proteger faixas e configurar retenção. O padrão é excluir manualmente. É possível apagar apenas o áudio ou confirmar a exclusão da sessão inteira.
- O encerramento aguarda as últimas falas em segundo plano. Sessões interrompidas podem ser recuperadas parcialmente.

### Antes de atualizar

Veja o [procedimento de backup e recuperação](docs/setup.md#atualização-e-recuperação) antes da migração para o esquema 6. O banco, as cópias e o áudio são locais e não recebem criptografia adicional do aplicativo.

### Limites desta candidata

As duas fontes alimentam uma transcrição. A saída do sistema inclui notificações e reúne as vozes remotas. O desempenho depende do dispositivo. Os testes de sincronismo com sinais simulados não garantem a mesma precisão em interfaces físicas. A validação em Linux incluiu CPU, GPU NVIDIA e saída virtual. O funcionamento com dispositivos físicos simultâneos no Windows e os serviços de nuvem com contas reais ainda requerem validação.
