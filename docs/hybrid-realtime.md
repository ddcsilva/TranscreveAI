# Captura em tempo real

Escolha o microfone, o áudio do sistema ou as duas fontes juntas em **Gravar**. O programa recebe amostras mono de 16 kHz. O perfil selecionado determina o modelo de captura, independentemente do modelo escolhido para transcrever arquivos.

| Perfil | Modelo | Atualização do texto | Destino |
| --- | --- | --- | --- |
| Leve (`economy`) | small | 2 s | Computador |
| Equilibrado (`balanced`) | turbo | 1,5 s | Computador |
| Máxima precisão (`premium_accuracy`) | large-v3 | 3 s | Computador |
| Só neste computador (`offline_safe`) | turbo | 1,5 s | Computador |
| Deepgram, na nuvem (`ultra_realtime`) | nova-2 | Contínua | Deepgram |

O código entre parênteses é o valor aceito em `TRANSCREVEAI_DEFAULT_PROFILE`. O perfil fica em **Mais opções**.

**Leve** é um bom ponto de partida em CPU. Os perfis locais usam int8 nesse dispositivo. O tempo para o texto aparecer depende também do computador. O modelo é carregado antes de abrir o microfone. No primeiro uso, isso inclui o download.

No modo local, uma thread acumula o áudio e um detector de voz procura as pausas. Enquanto a pessoa fala, o trecho aberto é transcrito de novo no intervalo da tabela e aparece como provisório, em cinza. Em uma pausa de meio segundo, a versão final substitui a provisória. Quem fala sem pausar recebe um corte a cada 12 segundos, no ponto de menor volume. O silêncio não chega ao modelo.

Com o idioma em **Detectar**, a primeira fala final espera pelo menos 5 segundos de áudio. O idioma reconhecido vale até o fim da sessão. Escolher o idioma dá um resultado melhor desde o começo.

Se o computador atrasar, o aplicativo junta frases para processar menos vezes. Com mais de 60 segundos de atraso, descarta o áudio mais antigo ainda não lido, avisa na tela e marca a sessão como incompleta. A gravação em arquivo não é afetada.

No perfil **Deepgram, na nuvem**, habilite a nuvem e configure a chave conforme o [guia de instalação](setup.md#recursos-opcionais). A interface pede confirmação antes da transmissão. O estabilizador acompanha revisões de resultados parciais e finais que compartilham um índice. A exportação usa apenas versões finais. Se a conexão for recusada ou cair, a sessão termina como incompleta e a tela mostra o motivo.

**Só neste computador** controla a captura. Para manter a análise de texto local, use Ollama no computador e mantenha `TRANSCREVEAI_ALLOW_CLOUD=false`.

## Como as faixas ficam alinhadas

As fontes entregam 320 amostras por leitura de 20 ms. O aplicativo reúne os dados em blocos de 100 ms. O sincronizador usa um relógio monotônico e a contagem de amostras. Ajusta pequenos desvios por reamostragem, tolera até três blocos de atraso e preenche lacunas com silêncio. As filas são limitadas. Uma falha de gravação permite que o reconhecimento prossiga e sinaliza o resultado parcial.

Após confirmação, a biblioteca recebe uma cópia por fonte antes do reconhecimento. Cada WAV mono usa PCM de 16 bits a 16 kHz, cerca de 115 MB por hora. A gravação atualiza o cabeçalho a cada bloco para facilitar a recuperação. A interface consulta os níveis e aguarda a finalização em segundo plano.

A mistura gera uma transcrição local. A faixa do sistema reúne todos os participantes remotos. Falas simultâneas ou com eco podem exigir revisão. O atraso físico depende dos dispositivos. O modo Deepgram usa uma fonte e não oferece a gravação em duas faixas.

## Módulos

- [Perfis](../app/settings/profiles.py) e [seleção do provedor](../app/providers/manager.py)
- [Sincronização](../app/realtime/sync.py), [biblioteca](../app/database/library.py) e [reprodução](../app/realtime/playback.py)
- [Captura](../app/realtime/capture.py) e [ciclo da sessão](../app/realtime/realtime_pipeline.py)
- [Estabilização](../app/realtime/stabilizer.py) e [persistência de eventos](../app/database/realtime_repo.py)

## Teste acústico opcional

Este diagnóstico usa o microfone e a saída padrão por cerca de seis segundos. Execute apenas em ambiente autorizado. Feche as demais fontes de som, use os alto-falantes em volume baixo e mantenha o microfone próximo. Fones de ouvido impedem que o microfone ouça os sinais.

```sh
uv run --locked --extra loopback python scripts/check_dual_audio.py --record
```

O teste reproduz quatro pulsos curtos. O mesmo fluxo de captura e gravação do aplicativo salva as duas faixas em uma pasta temporária. Um contador de amostras substitui o reconhecimento de fala. O teste não transcreve nem envia o áudio. Ao sair, inclusive se a medição falhar, o programa tenta remover a pasta temporária.

O resultado informa as amostras por faixa e a diferença em milissegundos para cada pulso. Um valor positivo indica que o microfone captou o pulso depois do monitor da saída. A medida inclui o caminho acústico e a latência dos dispositivos. Diferença acima de 100 ms, sinal insuficiente ou gravação parcial faz o teste falhar. Uma medição curta não garante a mesma precisão em reuniões longas ou com outros drivers.
