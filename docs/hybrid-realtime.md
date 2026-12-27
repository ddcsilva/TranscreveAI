# Captura em tempo real

Escolha o microfone, o áudio do sistema ou as duas fontes juntas na aba **Tempo Real**. O programa recebe amostras mono de 16 kHz. O perfil selecionado determina o modelo de captura, independentemente do modelo escolhido para transcrever arquivos.

| Perfil | Modelo | Janela local | Sobreposição | Destino |
| --- | --- | --- | --- | --- |
| Economy | small | 2 s | 0,3 s | Computador |
| Balanced | turbo | 1,5 s | 0,3 s | Computador |
| Premium Accuracy | large-v3 | 3 s | 0,5 s | Computador |
| Offline Safe | turbo | 1,5 s | 0,3 s | Computador |
| Ultra Realtime | nova-2 | Streaming | — | Deepgram |

**Economy** é um bom ponto de partida em CPU. Os perfis locais usam int8 nesse dispositivo. A duração da janela representa a quantidade de áudio agrupada, não uma garantia de latência. O tempo para obter texto depende também da inferência. O primeiro uso pode exigir o download do modelo.

No modo local, cada janela é processada em uma thread de trabalho. Ao parar, o provedor encaminha o trecho final incompleto e evita reenviar uma janela composta apenas pela sobreposição. Se a máquina estiver sobrecarregada, aguarde o processamento antes de reexportar pelo histórico.

No perfil **Ultra Realtime**, habilite a nuvem e configure a chave conforme o [guia de instalação](setup.md#recursos-opcionais). A interface pede confirmação antes da transmissão. O estabilizador acompanha revisões de resultados parciais e finais que compartilham um índice. A exportação usa apenas versões finais.

**Offline Safe** controla a captura. Para manter a análise de texto local, use Ollama no computador e mantenha `TRANSCREVEAI_ALLOW_CLOUD=false`.

## Como as faixas ficam alinhadas

As fontes entregam 320 amostras por leitura de 20 ms. O aplicativo reúne os dados em blocos de 100 ms. O sincronizador usa um relógio monotônico e a contagem de amostras. Ajusta pequenos desvios por reamostragem, tolera até três blocos de atraso e preenche lacunas com silêncio. As filas são limitadas. Uma falha de gravação permite que o reconhecimento prossiga e sinaliza o resultado parcial.

Após confirmação, a biblioteca recebe uma cópia por fonte antes de sobrepor janelas de reconhecimento. Cada WAV mono usa PCM de 16 bits a 16 kHz, cerca de 115 MB por hora. A gravação atualiza o cabeçalho a cada bloco para facilitar a recuperação. A interface consulta os níveis e aguarda a finalização em segundo plano.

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
