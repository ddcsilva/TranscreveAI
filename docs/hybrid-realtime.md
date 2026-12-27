# Captura em tempo real

Escolha o microfone ou o áudio do sistema na aba **Tempo Real**. O programa recebe amostras mono de 16 kHz. O perfil selecionado determina o modelo de captura, independentemente do modelo escolhido para transcrever arquivos.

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

## Módulos

- [Perfis](../app/settings/profiles.py) e [seleção do provedor](../app/providers/manager.py)
- [Captura](../app/realtime/capture.py) e [ciclo da sessão](../app/realtime/realtime_pipeline.py)
- [Estabilização](../app/realtime/stabilizer.py) e [persistência de eventos](../app/database/realtime_repo.py)
