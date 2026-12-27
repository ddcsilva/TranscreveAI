# Notas de versão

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
