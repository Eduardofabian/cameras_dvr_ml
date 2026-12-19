# Portão Correios: alerta quando o carteiro chega no portão

Detecta pessoa parada no portão (e, opcionalmente, o carro amarelo parando na frente) pela câmera do DVR Intelbras e manda foto no Telegram **enquanto o carteiro ainda está lá**. Roda 100% local num PC Windows com Docker.

```
DVR Intelbras ──RTSP──▶ Frigate (detecção pessoa/carro + zonas)
                            │ MQTT frigate/events (new/update)
                            ▼
                      Mosquitto ──▶ notificador (Python)
                                      ├─ janela 06h-19h + cooldown
                                      ├─ filtro amarelo+azul (opcional)
                                      ├─ salva captura em dados/bronze/capturas
                                      └─ Telegram (foto + legenda)
```

![Câmera externa com as zonas: azul = rua (carro parado ≥ 10 s), laranja = calçada e portão (pessoa ≥ 3 s)](docs/img/camera_zonas.jpg)

*Câmera externa (canal 4 do NVR) vista pelo Frigate: zona azul `rua` (carro parado ≥ 10 s) e zona laranja
`portao` (calçada da casa até o portão, pessoa parada ≥ 3 s).*

## Estrutura

```
docker-compose.yml          3 serviços: mosquitto, frigate, notificador
.env.example                credenciais + flags (copiar para .env)
frigate/config/config.yml   câmera "frente", zonas "portao" e "rua"
mosquitto/mosquitto.conf
notificador/                config.py (central), notificador.py, cor.py, Dockerfile
ferramentas/
  01_testar_rtsp.py         acha o canal da câmera e valida o RTSP
  02_testar_telegram.py     descobre chat_id e testa envio
  03_calibrar_amarelo.py    calibra o filtro de cor com capturas reais
dados/bronze/capturas/      toda detecção: frame + recorte + capturas.jsonl (dataset futuro)
```

## Flags (.env)

| Flag | Padrão | O que faz |
|---|---|---|
| `NOTIFICAR` | `false` | false = só loga `[SIMULAÇÃO]`. Mude pra true depois de validar os logs |
| `HORA_INICIO` / `HORA_FIM` | 6 / 19 | Janela de alerta (fim exclusivo) |
| `DESLIGAR_FORA_HORARIO` | `true` | Desliga a detecção do Frigate fora da janela (poupa CPU) |
| `COOLDOWN_SEGUNDOS` | 120 | Intervalo mínimo entre alertas do mesmo tipo |
| `FILTRO_COR` | `false` | Liga a análise de cor (fase 2) |
| `APENAS_CORREIOS` | `false` | Com cor ligada: só alerta pessoa que passar no filtro de farda |
| `ALERTA_CARRO` | `false` | Alerta de carro amarelo parado na zona "rua" (exige FILTRO_COR) |
| `ALERTA_CARRO_QUALQUER` | `false` | Alerta para qualquer carro parado ≥ 10 s na zona "rua" |
| `JANELA_CARRO_PESSOA` | 120 | Pessoa no portão até N s depois de um carro parar → "um carro parou na frente há pouco" |
| `LIMIAR_MODELO` | 0.5 | Score mínimo do modelo YOLOv8 `carteiro` (`modelo/carteiro.onnx`) para "Provável CORREIOS" |

**Modelo de carteiro:** YOLOv8n treinado com 5 datasets públicos (carteiros + negativos), roda via OpenCV
sem PyTorch. Receita e créditos em [modelo/README.md](modelo/README.md). História completa do projeto em
[docs/RESUMO_PROJETO.md](docs/RESUMO_PROJETO.md).

---

## Passo a passo (cada etapa tem validação; não pule)

### T1. Pré-requisitos no Windows
- [ ] Docker Desktop instalado, backend WSL2, "Start Docker Desktop when you sign in" marcado
- [ ] Python 3.11+ no Windows (para as ferramentas): `pip install opencv-python requests`
- [ ] Energia: Configurações > Sistema > Energia > **Suspender: Nunca** (na tomada). Tampa fechada = "Não fazer nada"
- [ ] Notebook fica **sempre na tomada** (bug conhecido do carregador do Nitro depois de ficar desligado)

**Validação:** `docker version` responde Client e Server.

### T2. Configurar e testar o RTSP (antes de qualquer Docker)
- [ ] No NVR (192.168.0.102), criar um usuário só-leitura para o Frigate (ver `.env.example`)
```powershell
copy .env.example .env      # preencher usuário e senha desse usuário
python ferramentas/01_testar_rtsp.py                 # 1 canal primeiro: confirma a senha com 1 tentativa só
python ferramentas/01_testar_rtsp.py --canais 1-4    # NVD 1304 tem 4 canais
```
- [ ] Abrir `ferramentas/saida/canal_N_sub1.jpg` e achar o canal que mostra o portão
- [ ] Colocar esse número em `FRIGATE_CANAL` no `.env`

**Validação:** o script imprime `OK 704x480` (ou similar) para o canal do portão.
**Se falhar:** o script para na 1ª falha de propósito (senha errada repetida trava a conta ~30 min). Ping em 192.168.0.102; RTSP habilitado no NVR (porta 554); senha com `@ : / # $` precisa de URL-encode (`@` = `%40`); teste `--subtype 0`.
**Não suba o Docker (T4) antes deste passo dar OK:** com senha errada o Frigate tenta reconectar sem parar e a conta não destrava.

### T3. Telegram
- [ ] Criar bot: @BotFather → `/newbot` → colar token em `TELEGRAM_TOKEN`
- [ ] Mandar "oi" pro bot e rodar `python ferramentas/02_testar_telegram.py --descobrir-chat` → colar em `TELEGRAM_CHAT_ID`
- [ ] `python ferramentas/02_testar_telegram.py`

**Validação:** chega "✅ Teste do notificador do portão" no celular.

### T4. Subir os containers (modo simulação)
```powershell
docker compose up -d --build
docker compose logs -f notificador
```
**Validação:**
- [ ] `http://localhost:5000` mostra a câmera "frente" ao vivo
- [ ] Log do notificador: `MQTT conectado` e `Detecção do Frigate -> ON` (dentro da janela)

### T5. Desenhar as zonas (o mais importante)
Na UI do Frigate: Settings → Masks / Zones → câmera `frente`. Redesenhe as zonas sem mudar os nomes:
- `portao`: o chão logo em frente ao portão, onde o carteiro fica parado batendo palma. A presença conta pelo **pé** da pessoa (base da caixa), então a zona é o chão, não a altura do corpo.
- `rua`: a faixa da rua onde o carro encosta.

Salvar e reiniciar o Frigate pela UI.

**Validação:** vá até o portão, fique 5s parado e veja no log:
`Evento ... (person) ... -> 🚶 Pessoa no portão` seguido de `[SIMULAÇÃO, NOTIFICAR=false]`.
Passe andando sem parar: **não** pode gerar evento (`loitering_time: 3`).

### T6. Ligar o alerta de verdade
- [ ] `.env`: `NOTIFICAR=true` → `docker compose up -d` (recria o notificador)

**Validação:** repetir o teste do T5 e receber a foto no Telegram em menos de 10s.

### T7 (fase 2, depois de 1 ou 2 entregas reais). Filtro de farda/carro amarelo
1. `.env`: `FILTRO_COR=true` (deixe `APENAS_CORREIOS=false`) e aguarde entregas reais
2. `python ferramentas/03_calibrar_amarelo.py --capturas dados/bronze/capturas`
3. Compare amarelo/azul das entregas dos Correios com o resto e ajuste `LIMIAR_PESSOA_*` / `LIMIAR_CARRO`
4. Se estiver separando bem: `ALERTA_CARRO=true` (aviso uns 30-60s antes) e, se quiser, `APENAS_CORREIOS=true`

**Validação:** nas capturas reais, todas as entregas dos Correios passam no filtro e as outras pessoas não.

---

## Como o filtro de cor decide (e onde ele falha)

- **Pessoa:** recorta o tronco (20%-70% da altura da caixa) e exige **amarelo ≥ 20%, OU amarelo ≥ 8% E azul ≥ 10%**. A camisa tem o peito azul (pouco amarelo); a jaqueta de moto é toda amarela (quase sem azul). Medido em 1.355 carteiros vistos de câmera do dataset [Roboflow frigate-brasil/correios](https://universe.roboflow.com/frigate-brasil/correios-qvhft-9tptp): só a regra "E" pegava 77%, com o "OU" 98%.
- **Carro:** amarelo ≥ 20% dentro da caixa do carro.
- **Infravermelho:** se o frame não tem saturação (câmera em modo noturno), o filtro é pulado e sai o alerta genérico "câmera sem cor".

Teste com 4 fotos de carteiro e 3 de veículos dos Correios: todas passaram. Negativos (cliente, carro prata, caixas de papelão) não passaram. A faixa de amarelo começa em H=18 de propósito: com H=15, papelão marcava 39% e virava falso positivo.

**Limitações:**
- Fotos de referência são de perto e bem iluminadas. Pelo substream, de longe, a farda tem poucos pixels: **recalibre com capturas reais (T7)**.
- 06h e 18h-19h podem estar escuros → modo IR → sem cor.
- Camisa amarela com algo azul (ex.: seleção com bermuda azul) pode passar. Por isso `APENAS_CORREIOS` vem desligado.
- Moto dos Correios não aciona o alerta de carro; a farda ainda aciona.

## Próximos passos (só depois de semanas rodando)
`dados/bronze/capturas` vira dataset rotulado (Correios / outros) → fine-tune YOLOv8 com classe `correios` → trocar a heurística de cor pelo modelo. Sem dados reais, não comece.

## Widget "Monitor PC"

Painel HTML/JS (`ferramentas/widget/`) com CPU, RAM, GPU/VRAM/temperatura, programas agrupados (Docker, VS Code,
Chrome, CS2...), containers, status do Frigate e progresso do treino. Um servidor Python (`servidor.py`, só em
`127.0.0.1:8765`, psutil + nvidia-smi + docker) coleta os dados e o `abrir_widget.ps1` abre o painel como
janela de app do Edge no canto da tela.

**Widget fixo na área de trabalho** (`widget_desktop.pyw`, tkinter, sem dependência nova): janela sem borda no
canto da tela, estilo os gadgets antigos do Windows, com a mesma coleta + uso do Claude Code no dia (lido dos
transcripts locais em `~/.claude/projects`). Abre sozinho no login (atalho na pasta Inicializar). Arraste para
mover; clique direito para "sempre no topo", abrir o painel web ou fechar.

```powershell
python -m pip install -r requirements.txt
pythonw ferramentas\widget\widget_desktop.pyw                              # widget fixo
powershell -ExecutionPolicy Bypass -File ferramentas\widget\abrir_widget.ps1 # painel no Edge
```

## Alerta no PC e ao vivo com zonas

- **Ao vivo com zonas e caixas:** `http://localhost:5000/api/frente?bbox=1&zones=1&fps=5` (atalho "Portao ao vivo" na área de trabalho).
- **Pessoa parada no portão (~10 s):** `ferramentas/alerta_portao.pyw` escuta `frigate/portao/person` no MQTT (publicado só em `127.0.0.1:1883`) e abre uma janela vermelha por cima de tudo, com foto e bipe. Liga com o Windows (atalho em Inicializar). Teste: `python ferramentas\alerta_portao.pyw --teste`.

## Operação
```powershell
docker compose logs -f notificador     # acompanhar
docker compose up -d                   # depois de mudar o .env (recria; "restart" NÃO relê o .env)
docker compose down                    # parar tudo
```
