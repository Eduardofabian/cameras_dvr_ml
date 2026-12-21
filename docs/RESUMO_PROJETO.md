# Portão Correios: visão computacional caseira para não perder mais entrega

> Resumo completo do projeto para virar post de LinkedIn. Tudo aqui aconteceu de verdade, em uma noite
> (17/12/2026), com o Claude Code como par de programação. Números e erros são reais.
> **Não contém** senhas, tokens, IPs públicos nem dados pessoais. Os IPs citados são da rede interna de casa.

---

## 1. O problema (o gancho do post)

Os Correios **vieram entregar e voltaram dizendo que não acharam o endereço**. A encomenda ficou para o dia
seguinte. Não era a primeira vez: o carteiro passa, bate palma ou para no portão por alguns segundos e, se
ninguém aparece, vai embora.

Eu já tinha 4 câmeras Intelbras e um NVR (gravador) em casa, gravando 24h. Ou seja: **a câmera via o carteiro,
mas ninguém via a câmera**. O vídeo só servia para descobrir depois que a entrega tinha falhado.

A pergunta virou: **dá pra câmera me avisar no celular ENQUANTO o carteiro ainda está no portão?**
Sem mensalidade, sem nuvem, rodando no notebook que eu já tenho.

Resposta curta: dá. Numa noite saiu um sistema que:
- detecta **pessoa parada no portão** (≥ 3 s na calçada da casa) e manda **foto no Telegram** em segundos;
- avisa quando **um carro para na frente** (≥ 10 s) e, se em seguida alguém vem ao portão, a mensagem diz
  "um carro parou na frente há pouco";
- tenta dizer se é **Correios** (farda amarela/azul) com um filtro de cor calibrado em 1.355 carteiros reais
  e um **modelo YOLOv8 treinado na minha GPU** com ~2.800 imagens;
- roda **100% local** (Docker no notebook), abre sozinho quando eu ligo o PC e não expõe nenhuma porta.

---

## 2. Arquitetura

```
NVR Intelbras NVD 1304 (4 câmeras)
   │  RTSP (stream principal 1280x960, decodificado na GPU; canal 4 = câmera externa da calçada/rua)
   ▼
Frigate 0.18 (Docker) ── detecção de pessoa/carro + zonas "portao" e "rua" + tempo de permanência
   │  MQTT: frigate/events (new/update)
   ▼
Mosquitto (broker MQTT, só na rede interna do Docker)
   ▼
Notificador (Python, Docker)
   ├─ janela de horário + cooldown + anti-duplicado
   ├─ filtro de cor (amarelo/azul da farda)        ─┐ "Provável CORREIOS"
   ├─ modelo YOLOv8n "carteiro" (ONNX via OpenCV)  ─┘
   ├─ contexto: "um carro parou na frente há pouco"
   ├─ salva cada detecção (foto + recorte + JSON) → dataset futuro
   └─ Telegram Bot API → foto + legenda no celular
```

**Por que assim:**
- **Frigate** já resolve o difícil (decodificar vídeo, detectar objetos, rastrear, zonas, tempo parado).
  Eu só escrevo a regra de negócio.
- **MQTT** desacopla: o Frigate publica eventos, o notificador consome. Dá pra trocar qualquer lado.
- **Notificador em Python puro** (~330 linhas): fácil de ler, testar e mudar.
- **Telegram** em vez de app próprio: bot de graça, foto chega na hora, funciona em qualquer celular.

---

## 3. Ferramentas e tecnologias (o que é cada uma)

| Ferramenta | O que é | Papel no projeto |
|---|---|---|
| **NVR Intelbras NVD 1304** | Gravador de vídeo em rede, 4 canais | Fonte do vídeo; expõe RTSP para outros programas lerem |
| **RTSP** | Protocolo de streaming de vídeo de câmera | Como o Frigate "assiste" a câmera sem mexer no NVR |
| **Docker / Docker Compose** | Containers: cada serviço isolado com suas dependências | Sobe Frigate + Mosquitto + notificador com 1 comando |
| **Frigate NVR** (open source) | NVR com IA local: detecção de objetos em tempo real | Detecta pessoa/carro, zonas, tempo de permanência, snapshots, UI web |
| **Mosquitto** | Broker MQTT (mensageria leve, padrão de IoT) | Leva os eventos do Frigate até o notificador |
| **Python 3.12** | Linguagem | Notificador e ferramentas de diagnóstico |
| **paho-mqtt** | Cliente MQTT em Python | Notificador assina `frigate/events` |
| **OpenCV** | Biblioteca de visão computacional | Recorte, análise de cor em HSV, desenhar caixa, rodar o modelo ONNX |
| **NumPy** | Arrays numéricos | Imagens e pós-processamento do modelo |
| **Telegram Bot API** | API HTTP para bots | Envio da foto com legenda |
| **Roboflow Universe** | Repositório público de datasets de visão | Fonte de 5 datasets (positivos e negativos) |
| **Ultralytics YOLOv8** | Família de detectores de objetos em tempo real | Modelo `carteiro` (versão nano, 3 M parâmetros) |
| **PyTorch + CUDA** | Framework de deep learning + GPU NVIDIA | Treino na RTX 3050 Laptop (4 GB) dentro de container |
| **ONNX** | Formato aberto de modelo | Exporta o YOLO para rodar só com OpenCV, sem PyTorch (imagem leve) |
| **Windows Task Scheduler** | Agendador do Windows | Abre tudo ao fazer login e às 06:00 |
| **Claude Code** | Agente de programação da Anthropic | Par de programação: revisão, diagnóstico de rede, código, testes, treino |

### Scripts do projeto

| Arquivo | Para que serve |
|---|---|
| `docker-compose.yml` | Define os 3 serviços (mosquitto, frigate, notificador) |
| `frigate/config/config.yml` | Câmera, detector, zonas `portao` (3 s) e `rua` (10 s), gravação de eventos |
| `notificador/notificador.py` | Regra de negócio: filtra eventos, decide mensagem, salva captura, manda Telegram |
| `notificador/cor.py` | Heurística de cor: % de amarelo e azul no tronco, detecção de infravermelho |
| `notificador/modelo.py` | Roda o YOLOv8 ONNX com OpenCV DNN (letterbox, NMS, score por pessoa) |
| `notificador/config.py` | Todas as flags vindas do `.env` |
| `notificador/teste_notificador.py` | Checagens da lógica (cooldown, carro recente, prioridade do modelo) |
| `ferramentas/01_testar_rtsp.py` | Testa o RTSP e salva 1 frame por canal (para achar a câmera do portão) |
| `ferramentas/02_testar_telegram.py` | Descobre o chat_id e manda mensagem de teste |
| `ferramentas/03_calibrar_amarelo.py` | Calibra os limiares de cor com fotos ou capturas reais |
| `modelo/preparar_dataset.py` | Junta carteiros (rotulados) + negativos (sem rótulo) no formato YOLO |
| `modelo/correios.yaml` + `modelo/README.md` | Config e receita de treino/exportação |
| `abrir_cameras.ps1` / `.bat` | Liga Docker, sobe containers, abre Frigate + NVR + log ao vivo |

---

## 4. A jornada (problemas reais e como foram resolvidos)

Esta é a parte boa para o post: **quase nada funcionou de primeira**, e cada problema ensinou algo.

### 4.1 Revisão antes de rodar: o código vinha com suposições erradas
O projeto começou como um esqueleto pronto. Antes de executar, cruzei com o documento de inventário da casa:
- IP padrão de fábrica no exemplo (`192.168.1.108`) ≠ IP real do NVR.
- Script mandava varrer **8 canais**; o NVR tem **4**.
- **Risco grave:** o NVR trava a conta por ~30 min após senhas erradas. Varrer 8 canais com senha errada =
  8 logins falhos = conta travada. **Correção:** o teste para na 1ª falha, e o Frigate usa um **usuário
  só-leitura** dedicado (se ele travar, o admin continua livre).
- **Bug de concorrência:** dois eventos ao mesmo tempo (ou o Frigate perdendo e reencontrando a mesma pessoa
  com ID novo) passavam juntos pelo cooldown → **alerta duplicado**. Reproduzi com teste (2 alertas no
  original, 1 no corrigido) e corrigi rechecando o cooldown dentro da trava.

### 4.2 "O NVR não responde": a rede errada
O notebook estava no cabo do roteador da operadora (rede `192.168.100.x`), e as câmeras ficam atrás de
**outro roteador** (D-Link, rede `192.168.0.x`, em modo roteador/NAT). De um lado não se enxerga o outro.
**Solução sem mexer na casa:** cabo continua na operadora (internet), **Wi-Fi no D-Link** (câmeras).
O Windows roteia `192.168.0.x` pelo Wi-Fi sozinho.

### 4.3 "Agora o NVR sumiu": DHCP trocou o IP
Na rede certa, nada no IP documentado. Varredura de portas (80/554/37777) achou as 4 câmeras e uma página
"Intelbras" em **outro IP**: o NVR pega IP por DHCP e, depois de algum reinício, ganhou um novo; o antigo foi
para um celular. Lição: **reserva de DHCP** para equipamento de infraestrutura.

### 4.4 Achar a câmera certa
Script salvou 1 frame de cada canal. Canal 1 = sala, 2 = quintal, 3 = garagem por dentro,
**4 = câmera externa vendo calçada e rua**. Zonas desenhadas em cima dessa imagem e depois ajustadas com um
print marcado pelo próprio usuário ("essa área é minha calçada + portão").

### 4.5 Detecção ficando ligada à noite
O notificador desliga a detecção do Frigate fora do horário (poupa CPU). Mas ele mandava o "OFF" **antes** de
o Frigate terminar de subir, e o comando se perdia. **Correção:** republicar o estado a cada minuto.

### 4.6 O filtro de cor estava jogando fora 1 a cada 4 carteiros
Regra original: tronco com **amarelo ≥ 8% E azul ≥ 10%** (calibrada em 4 fotos). Medindo nos 1.355
carteiros "vistos de câmera" do dataset público: só **77%** passavam. Motivo: a **jaqueta de moto é toda
amarela, sem o azul** do peito da camisa. Regra nova: **amarelo ≥ 20% OU (amarelo ≥ 8% E azul ≥ 10%)** →
**98%**.

### 4.7 "Veio alerta de carro, mas não tinha carro"
Uma picape passou devagar (7 s na zona da rua). A regra era 4 s "na zona", não "parado". E quando o
notificador baixou a foto, ela já tinha saído → foto vazia. **Correção:** 10 s na zona. Carro passando sai
antes; carro que estaciona continua lá na hora da foto. Diagnóstico feito pela API do Frigate (snapshot do
evento mostrou a picape).

### 4.8 "Meu CS está travando"
O detector do Frigate rodava com 3 threads e consumia **~4 núcleos** (400% de CPU) à noite (ruído do
infravermelho gera movimento em quase todo quadro). Para 1 câmera a 5 fps, 1 thread basta:
**400% → 80% de CPU**, mesma taxa de detecção (5 fps, 72 ms por inferência).

### 4.9 Python do Windows x Telegram
O Python do Windows teve a conexão TLS com o Telegram resetada algumas vezes (o PowerShell e o container
funcionavam). Como o que importa é o container, o chat_id foi descoberto pelo PowerShell e o teste enviado
de dentro do Docker, que é o caminho real do alerta.

---

## 5. Machine learning: dados, decisões e treino

### 5.1 Por que não "só baixar fotos de carteiro da internet"
Foto de banco de imagem é de perto, de frente, bem iluminada. A câmera de casa vê de cima, de longe, em
704x480 e à noite em infravermelho. Um modelo treinado só com isso acerta no teste e erra na rua.
A decisão foi usar **datasets públicos com licença aberta**, de preferência **de câmeras de segurança**, e
somar depois as **capturas reais** que o próprio sistema já salva.

### 5.2 Datasets usados (todos do Roboflow Universe)

| Dataset | Autor / link | Licença | Imagens | Papel |
|---|---|---|---|---|
| **Correios** v2 | Frigate Brasil · https://universe.roboflow.com/frigate-brasil/correios-qvhft-9tptp | CC0 (domínio público) | 1.758 (2.122 carteiros rotulados) | **Positivos**: classe `carteiro` |
| **Doorbell** v5 | https://universe.roboflow.com/first-workspace-prszc/doorbell-qcv2w | CC BY 4.0 | 2.890 | Negativos: câmera de porta, entregadores, colete de obra |
| **parcel-detection** v2 | https://universe.roboflow.com/vicky-duyzx/parcel-detection-sakgu | MIT | 256 | Negativos: caixas de papelão |
| **Person and Corrugated Boxes** v4 | https://universe.roboflow.com/tablecelldetectiondiya/person-and-corrugated-boxes | CC BY 4.0 | 138 | Negativos: pessoa + papelão |
| **touch detection1** v3 | https://universe.roboflow.com/yolo-touch-project/touch-detection1 | CC BY 4.0 | 1.755 | Negativos: entregadores de app, mochila amarela |

Achado importante: o dataset dos Correios tem **muita imagem de câmera Intelbras vista de cima** (carteiro de
moto na calçada), muito parecida com a minha câmera. Também tem cenas de reportagem de TV, mais de perto.

### 5.3 A ideia dos negativos ("pegadinhas")
Um modelo treinado só com carteiros aprende "amarelo = carteiro". Os negativos são exatamente o que confunde:
**colete amarelo de obra, mochila amarela de entregador de app, entregador de uniforme azul, papelão**.
Entram **sem rótulo** (fundo): o modelo aprende "isso não é carteiro". Os rótulos originais deles (pessoa,
caixa) são descartados de propósito.

Dataset final: **2.779 imagens de treino** (1.228 com carteiro, 1.551 negativas) e **723 de validação**
(441 com carteiro, 282 negativas, para medir também alarme falso).

### 5.4 Treino
- Modelo: **YOLOv8n** (nano), 1 classe, entrada 640x640, até 80 épocas com early stopping (paciência 20).
- Hardware: **RTX 3050 Laptop 4 GB** via Docker + CUDA (`--gpus all`), imagem oficial Ultralytics.
- ~1 min por época; 1,9-3,1 GB de VRAM.
- Treino **pausado no meio para jogar CS** (literalmente) e retomado do checkpoint.
- Resultado parcial na **época 7**: **mAP50 = 96,7%**, **precisão = 88,8%**, **recall = 97,7%**.
  (Validação feita nos datasets públicos; o número que importa de verdade vai ser medido nas capturas reais.)

### 5.5 Deploy do modelo sem PyTorch
O modelo é exportado para **ONNX** e rodado com **OpenCV DNN** dentro do notificador (letterbox, NMS e
"carteiro cujo centro cai dentro da caixa da pessoa"). A imagem do notificador continua leve (sem os GB do
PyTorch), e trocar o modelo é só substituir um arquivo montado por volume + restart.

Decisão: o **modelo e o filtro de cor votam em OU**. Se qualquer um disser "Correios", a mensagem vira
"🟡 Provável CORREIOS (modelo 87%)" ou "(amarelo 30%)". O alerta de **pessoa no portão sai sempre**: a
classificação só muda a legenda. Errar a legenda é barato; perder o carteiro não.

---

## 6. Segurança e privacidade (decisões conscientes)

- **Nada na nuvem**: vídeo, detecção e modelo rodam no notebook. Só a foto do alerta vai para o Telegram.
- **Não usei a API de inferência do Roboflow** (rodaria na nuvem e mandaria a imagem da calçada para fora).
- **Nenhuma porta aberta** no roteador. UI do Frigate só em `127.0.0.1`. MQTT sem porta publicada.
- **Usuário só-leitura** no NVR para o Frigate.
- Segredos (senha do NVR, token do bot) só no `.env`, fora do git. O `.gitignore` também bloqueia o
  `.jwt_secret`, o banco do Frigate, o dataset (383 MB) e as capturas.
- Senhas e tokens foram digitados **pelo dono da casa**, não pela IA.

---

## 7. Números

| Métrica | Valor |
|---|---|
| Tempo do zero ao alerta no celular | 1 noite (~4 h, com pausa pra jogar) |
| Câmeras no NVR / usadas na detecção | 4 / 1 (externa) |
| Resolução e taxa analisadas | 1280x960 a 5 fps (até 20/12/2026: 704x480 esticado para 1280x720) |
| Tempo parado para alertar pessoa / carro | 3 s / 10 s |
| Latência alvo do alerta | < 10 s |
| CPU do Frigate antes → depois do ajuste | ~400% → ~80% |
| Inferência do detector (CPU, 1 thread) | ~72 ms |
| Filtro de cor: carteiros detectados antes → depois | 77% → 98% (n = 1.355) |
| Imagens de treino / validação | 2.779 / 723 |
| YOLOv8n época 7: mAP50 / precisão / recall | 96,7% / 88,8% / 97,7% |
| Eventos do Frigate na 1ª noite | 22 carros, 10 pessoas |
| Custo de hardware novo | R$ 0 |
| Mensalidade | R$ 0 |
| Linhas de Python do notificador | ~330 (+ ~500 em ferramentas, modelo e testes) |

---

## 8. Próximos passos

1. **Teste real** com a entrega dos Correios do dia seguinte (é por isso que tudo isso existe).
2. **Terminar o treino** (80 épocas), exportar ONNX, testar nas imagens da câmera de casa (pessoas e carros
   que não podem virar "carteiro").
3. **Dataset próprio**: cada detecção já é salva (`dados/bronze/capturas`, foto + recorte + JSON com cor e
   score). Em 2 a 4 semanas: rotular "Correios / outros" e re-treinar com dados da minha câmera.
4. **Reserva de DHCP** para o NVR (o IP mudou uma vez).
5. Mover a detecção do Frigate para a GPU (TensorRT/ONNX) para liberar ainda mais CPU.
6. Visão de longo prazo (do planejamento da casa): mini PC 24h com Proxmox, VLAN para câmeras, Tailscale para
   acesso remoto, câmeras na Alexa via Scrypted.

---

## 9. Lições (material para o post)

- **O problema era de "atenção", não de câmera.** A câmera já via o carteiro. Faltava alguém olhar no
  momento certo. Automação boa resolve atenção.
- **Revisar antes de rodar** evitou travar a conta do NVR e alerta duplicado, coisas que só apareceriam em
  produção.
- **Rede de casa é o primeiro bug.** Duas redes atrás de dois roteadores e um DHCP que troca IP custaram mais
  tempo que qualquer código.
- **Medir em dados públicos antes de confiar em heurística**: 4 fotos diziam que o filtro funcionava;
  1.355 mostraram que ele perdia 23% dos carteiros.
- **Negativos importam tanto quanto positivos.** Sem colete de obra e mochila de app no treino, "amarelo"
  vira "carteiro".
- **Errar para o lado barato:** o alerta de pessoa sempre sai; a IA só melhora a legenda.
- **Local-first:** nada do vídeo da calçada sai de casa.
- **Ferramenta certa para cada camada:** Frigate (visão) + MQTT (eventos) + 300 linhas de Python (regra) >
  escrever tudo do zero.
- **IA como par de programação**: diagnóstico de rede, varredura de portas, leitura de logs, testes de
  concorrência, calibração com dataset e treino na GPU, tudo na mesma conversa. Mas senha, token e decisões de
  segurança ficaram com o humano.

---

## 10. Sugestões de ângulo para o post

- **História:** "Os Correios disseram que não acharam minha casa. Minha câmera viu o carteiro. Ninguém viu a
  câmera." → o que construí numa noite.
- **Técnico:** Frigate + MQTT + YOLOv8 + 5 datasets públicos + RTX de notebook = detector de carteiro local.
- **Dados:** como um filtro "validado" em 4 fotos perdia 23% dos casos, e o que 1.355 exemplos mostraram.
- **Engenharia de verdade:** os 8 problemas que apareceram (rede, DHCP, bloqueio de conta, race condition,
  picape fantasma, CPU a 400%...) e como cada um foi resolvido.
- **IA no dia a dia:** usar um agente de código para um projeto pessoal, com limites claros (senhas com o
  humano, nada na nuvem).

Hashtags possíveis: #VisaoComputacional #ComputerVision #YOLO #MachineLearning #Python #Docker #IoT
#Frigate #OpenSource #DataEngineering #ClaudeCode #SmartHome

---

## 11. Créditos

- Datasets: Frigate Brasil (Correios, CC0); first-workspace-prszc (Doorbell, CC BY 4.0); vicky-duyzx
  (parcel-detection, MIT); tablecelldetectiondiya (Person and Corrugated Boxes, CC BY 4.0);
  yolo-touch-project (touch detection1, CC BY 4.0). Todos via Roboflow Universe.
- Software: Frigate NVR, Eclipse Mosquitto, Ultralytics YOLOv8, OpenCV, PyTorch, Docker.
- Desenvolvido com Claude Code (Anthropic) como par de programação.
