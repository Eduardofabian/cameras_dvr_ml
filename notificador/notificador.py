"""Notificador: escuta eventos do Frigate (MQTT) e manda alerta no Telegram.

Fluxo:
  frigate/events (new/update) -> pessoa na zona 'portao' ou carro na zona 'rua'
  -> dentro da janela de horário? -> cooldown ok? -> (opcional) filtro de amarelo
  -> salva captura em dados/bronze/capturas -> Telegram (se NOTIFICAR=true)

Alerta sai no INÍCIO do evento (enquanto a pessoa ainda está no portão), não no fim.
"""
import base64
import json
import logging
import threading
import time
from datetime import datetime

import cv2
import numpy as np
import paho.mqtt.client as mqtt
import requests

import config as C
from cor import caixa_tronco, eh_infravermelho, proporcao_amarelo, proporcao_azul, recortar
from modelo import CLASSES_COCO, detectar, liberar_se_ocioso, presente, score_na_pessoa

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("notificador")

_trava = threading.Lock()
_notificados: set[str] = set()
_tentativas: dict[str, int] = {}
_ultimo_alerta: dict[str, float] = {"person": 0.0, "car": 0.0}
_tamanho_detect: tuple[int, int] | None = None  # (largura, altura) do detect no Frigate
_carros_na_rua: dict[str, float] = {}  # evento_id do carro -> quando parou na zona "rua"
_zona_desde: float | None = None  # desde quando tem gente na zona do portão (tópico frigate/portao/person)
_adiados: set[str] = set()  # eventos de pessoa comum esperando completar o tempo parado
_caixa_atual: dict[str, list] = {}  # evento_id da pessoa -> caixa mais recente (pra saber se andou)
_primeira_foto: dict[str, tuple] = {}  # evento_id -> (frame, caixa) de quando a pessoa chegou: é a foto do alerta
_cliente = None  # conexão MQTT, pra mandar o aviso pra tela do PC
_zonas: dict[str, np.ndarray] = {}  # nome da zona -> polígono em coordenadas relativas (0..1), lido do Frigate


# ---------------------------------------------------------------- utilidades
def dentro_horario(agora: datetime | None = None) -> bool:
    agora = agora or datetime.now()
    return C.HORA_INICIO <= agora.hour < C.HORA_FIM


def tamanho_detect() -> tuple[int, int] | None:
    """Lê do Frigate a resolução de detecção (as caixas do MQTT vêm nessa escala)."""
    global _tamanho_detect
    if _tamanho_detect:
        return _tamanho_detect
    try:
        cfg = requests.get(f"{C.FRIGATE_URL}/api/config", timeout=5).json()
        det = cfg["cameras"][C.CAMERA]["detect"]
        if det.get("width") and det.get("height"):
            _tamanho_detect = (int(det["width"]), int(det["height"]))
            log.info("Resolução de detecção: %sx%s", *_tamanho_detect)
    except Exception as e:  # noqa: BLE001
        log.warning("Não consegui ler /api/config do Frigate: %s", e)
    return _tamanho_detect


def poligono_zona(nome: str) -> np.ndarray | None:
    """Polígono da zona como está no config do Frigate (relativo, 0..1). None se não deu pra ler."""
    if nome not in _zonas:
        try:
            cfg = requests.get(f"{C.FRIGATE_URL}/api/config", timeout=5).json()
            coords = cfg["cameras"][C.CAMERA]["zones"][nome]["coordinates"]
            if isinstance(coords, list):
                coords = ",".join(map(str, coords))
            _zonas[nome] = np.array([float(v) for v in coords.split(",")], np.float32).reshape(-1, 2)
        except Exception as e:  # noqa: BLE001
            log.warning("Não consegui ler a zona %s do Frigate: %s", nome, e)
            return None
    return _zonas[nome]


def na_zona(caixa, frame_shape, poligono: np.ndarray | None) -> bool:
    """Os pés (meio da borda de baixo da caixa) estão dentro da zona? Mesmo critério do Frigate.
    Sem polígono, não barra."""
    if poligono is None:
        return True
    h, w = frame_shape[:2]
    x1, _, x2, y2 = caixa
    pes = ((x1 + x2) / 2 / w, min(y2 / h, 0.999))
    return cv2.pointPolygonTest(poligono.reshape(-1, 1, 2), pes, False) >= 0


def baixar_frame() -> np.ndarray | None:
    try:
        r = requests.get(f"{C.FRIGATE_URL}/api/{C.CAMERA}/latest.jpg", timeout=5)
        r.raise_for_status()
        return cv2.imdecode(np.frombuffer(r.content, np.uint8), cv2.IMREAD_COLOR)
    except Exception as e:  # noqa: BLE001
        log.error("Falha ao baixar frame: %s", e)
        return None


def escalar_caixa(caixa, frame: np.ndarray, detect: tuple[int, int] | None):
    x1, y1, x2, y2 = caixa
    if not detect:
        return int(x1), int(y1), int(x2), int(y2)
    sx = frame.shape[1] / detect[0]
    sy = frame.shape[0] / detect[1]
    return int(x1 * sx), int(y1 * sy), int(x2 * sx), int(y2 * sy)


# ---------------------------------------------------------------- decisão
def analisar(label: str, frame: np.ndarray, caixa) -> dict:
    """Filtro de cor + (para pessoa) score do modelo de carteiro, que roda com ou sem cor (inclusive IR)."""
    analise = analisar_cor(label, frame, caixa)
    analise["modelo"] = score_na_pessoa(frame, caixa, C.MODELO_CARTEIRO) if label == "person" else None
    return analise


def analisar_cor(label: str, frame: np.ndarray, caixa) -> dict:
    """Retorna {'modo': 'desligado'|'ir'|'cor', 'amarelo': float|None, 'correios': bool|None}."""
    if not C.FILTRO_COR:
        return {"modo": "desligado", "amarelo": None, "azul": None, "correios": None}
    if eh_infravermelho(frame, C.IR_SAT_MAX):
        return {"modo": "ir", "amarelo": None, "azul": None, "correios": None}

    if label == "person":
        regiao = recortar(frame, caixa_tronco(caixa, C.TRONCO_TOPO, C.TRONCO_BASE))
        amarelo = proporcao_amarelo(regiao, C.H_MIN, C.H_MAX, C.S_MIN, C.V_MIN)
        azul = proporcao_azul(regiao)
        correios = amarelo >= C.LIMIAR_PESSOA_SO_AMARELO or (
            amarelo >= C.LIMIAR_PESSOA_AMARELO and azul >= C.LIMIAR_PESSOA_AZUL
        )
        return {"modo": "cor", "amarelo": round(amarelo, 3), "azul": round(azul, 3), "correios": correios}

    amarelo = proporcao_amarelo(recortar(frame, caixa), C.H_MIN, C.H_MAX, C.S_MIN, C.V_MIN)
    return {"modo": "cor", "amarelo": round(amarelo, 3), "azul": None, "correios": amarelo >= C.LIMIAR_CARRO}


def decidir_mensagem(label: str, analise: dict) -> str | None:
    """Texto do alerta, ou None se não deve notificar."""
    modo, correios, amarelo = analise["modo"], analise["correios"], analise["amarelo"]

    if label == "person":
        modelo = analise.get("modelo")
        if modelo is not None and modelo >= C.LIMIAR_MODELO:
            return f"🟡 Provável CORREIOS no portão (modelo {modelo:.0%})"
        if modo == "cor" and correios:
            return f"🟡 Provável CORREIOS no portão (amarelo {amarelo:.0%})"
        if C.APENAS_CORREIOS and (modo == "cor" or modelo is not None):
            return None
        if modo == "ir":
            return "🚶 Pessoa no portão (câmera sem cor, não dá pra saber se é Correios)"
        return "🚶 Pessoa no portão"

    if label == "car":
        if C.ALERTA_CARRO and modo == "cor" and correios:
            return f"🚐 Carro AMARELO parado na frente (amarelo {amarelo:.0%}) — Correios chegando?"
        if C.ALERTA_CARRO_QUALQUER:
            return "🚗 Carro parou na frente"
        return None

    return None


def registrar_carro(depois: dict, agora: float | None = None):
    """Guarda quando cada carro parou na zona 'rua' (o Frigate só põe a zona depois do loitering_time)."""
    agora = agora or time.time()
    with _trava:
        _carros_na_rua.setdefault(depois["id"], agora)
        for k in [k for k, t in _carros_na_rua.items() if t < agora - 3600]:
            del _carros_na_rua[k]


def carro_parou_recente(agora: float | None = None) -> bool:
    """Algum carro parou na frente nos últimos JANELA_CARRO_PESSOA segundos?
    ponytail: usa a hora em que o carro PAROU, então carro de vizinho estacionado há horas não conta."""
    agora = agora or time.time()
    with _trava:
        return any(agora - t <= C.JANELA_CARRO_PESSOA for t in _carros_na_rua.values())


def atualizar_zona(contagem: bytes, agora: float | None = None):
    """Frigate publica quantas pessoas estão na zona (já contando o loitering_time)."""
    global _zona_desde
    try:
        n = int(contagem or 0)
    except ValueError:
        return
    with _trava:
        if n <= 0:
            _zona_desde = None
        elif _zona_desde is None:
            _zona_desde = agora or time.time()


def tempo_na_zona(agora: float | None = None) -> float:
    with _trava:
        return 0.0 if _zona_desde is None else (agora or time.time()) - _zona_desde


def andou(caixa_antes, caixa_agora) -> bool:
    """Centro da caixa andou mais que a altura da pessoa? Então estava passando, não parada.
    ponytail: régua = altura da caixa; ajuste aqui se quem para e mexe muito (procura a campainha) não avisar."""
    x1, y1, x2, y2 = caixa_antes
    a1, b1, a2, b2 = caixa_agora
    dist = (((a1 + a2) - (x1 + x2)) ** 2 + ((b1 + b2) - (y1 + y2)) ** 2) ** 0.5 / 2
    return dist > (y2 - y1)


def conferir_presenca(label: str, frame: np.ndarray, caixa):
    """(frame, caixa) com a pessoa/carro de fato na imagem E dentro da zona, ou None. 3 quadros, 1 s entre eles."""
    if not C.MODELO_PRESENCA.exists():
        return frame, caixa
    poligono = poligono_zona(zona_alvo(label))
    for i in range(3):
        if i:
            time.sleep(1)
            novo = baixar_frame()
            frame = frame if novo is None else novo
        candidatos = presente(frame, label, caixa, C.MODELO_PRESENCA) or [  # perto da última caixa; senão, a imagem toda
            d[:4] for d in detectar(frame, C.MODELO_PRESENCA, 0.15, classes=CLASSES_COCO[label])]
        dentro = [c for c in candidatos if na_zona(c, frame.shape, poligono)]
        if dentro:  # qualquer um dentro serve (ex.: moto no asfalto + entregador no portão)
            return frame, dentro[0]
    return None


def zona_alvo(label: str) -> str | None:
    return {"person": C.ZONA_PESSOA, "car": C.ZONA_CARRO}.get(label)


# ---------------------------------------------------------------- saída
def salvar_captura(evento_id: str, label: str, frame: np.ndarray, caixa, analise: dict, msg: str | None):
    agora = datetime.now()
    pasta = C.DIR_CAPTURAS / agora.strftime("%Y-%m-%d")
    pasta.mkdir(parents=True, exist_ok=True)
    base = f"{agora:%H%M%S}_{label}_{evento_id.split('-')[-1]}"
    cv2.imwrite(str(pasta / f"{base}_frame.jpg"), frame)
    cv2.imwrite(str(pasta / f"{base}_recorte.jpg"), recortar(frame, caixa))
    linha = {
        "ts": agora.isoformat(timespec="seconds"),
        "evento_id": evento_id,
        "label": label,
        "caixa": list(caixa),
        **analise,
        "mensagem": msg,
        "notificado": bool(msg and C.NOTIFICAR),
        "arquivo": base,
    }
    with open(C.DIR_CAPTURAS / "capturas.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(linha, ensure_ascii=False) + "\n")


def avisar_pc(frame: np.ndarray, caixa, legenda: str):
    """Mesmo aviso e mesma foto do Telegram, pra janela do PC (ferramentas/alerta_portao.pyw). PNG porque o tkinter não abre JPEG."""
    if _cliente is None:
        return
    anotado = frame.copy()
    cv2.rectangle(anotado, caixa[:2], caixa[2:], (0, 0, 255), 2)
    r = 800 / anotado.shape[1]
    ok, png = cv2.imencode(".png", cv2.resize(anotado, None, fx=r, fy=r, interpolation=cv2.INTER_AREA))
    foto = base64.b64encode(png.tobytes()).decode() if ok else None
    _cliente.publish("portao/alerta", json.dumps({"texto": legenda, "foto": foto}))


def avisar_tv():
    """Abre a câmera na TV. Só se ela já estiver ligada: em espera ela ainda responde, e abrir poderia acendê-la."""
    if not C.TV_IP:
        return
    api = f"http://{C.TV_IP}:8001/api/v2/"
    try:
        if requests.get(api, timeout=3).json()["device"].get("PowerState") != "on":
            log.info("TV em espera: câmera não aberta")
            return
        r = requests.post(f"{api}applications/{C.TV_APP}", timeout=5)
        log.info("Câmera aberta na TV" if r.ok else f"TV respondeu {r.status_code}")
    except Exception as e:  # noqa: BLE001
        log.info("TV desligada ou fora da rede (%s)", type(e).__name__)


def enviar_telegram(frame: np.ndarray, caixa, legenda: str):
    anotado = frame.copy()
    cv2.rectangle(anotado, caixa[:2], caixa[2:], (0, 0, 255), 2)
    ok, jpg = cv2.imencode(".jpg", anotado, [cv2.IMWRITE_JPEG_QUALITY, 85])
    if not ok:
        log.error("Falha ao codificar JPEG")
        return
    if not C.NOTIFICAR:
        log.info("[SIMULAÇÃO, NOTIFICAR=false] %s", legenda)
        return
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{C.TELEGRAM_TOKEN}/sendPhoto",
            data={"chat_id": C.TELEGRAM_CHAT_ID, "caption": legenda},
            files={"photo": ("portao.jpg", jpg.tobytes(), "image/jpeg")},
            timeout=15,
        )
        if r.ok:
            log.info("Telegram enviado: %s", legenda)
        else:
            log.error("Telegram respondeu %s: %s", r.status_code, r.text[:200])
    except Exception as e:  # noqa: BLE001
        log.error("Falha no Telegram: %s", e)


def enviar_texto(texto: str) -> bool:
    """Mensagem sem foto. False se não chegou ao Telegram (quem chama tenta de novo)."""
    if not C.NOTIFICAR:
        log.info("[SIMULAÇÃO, NOTIFICAR=false] %s", texto)
        return True
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{C.TELEGRAM_TOKEN}/sendMessage",
            data={"chat_id": C.TELEGRAM_CHAT_ID, "text": texto},
            timeout=15,
        )
    except Exception as e:  # noqa: BLE001
        log.error("Falha no Telegram: %s", type(e).__name__)  # só o tipo: o texto do erro traz a URL com o token
        return False
    if r.ok:
        log.info("Telegram enviado: %s", texto)
    else:
        log.error("Telegram respondeu %s", r.status_code)
    return r.ok


# ---------------------------------------------------------------- câmera fora do ar
_minutos_sem_video = 0
_queda_avisada = False


def tem_video() -> bool:
    try:
        stats = requests.get(f"{C.FRIGATE_URL}/api/stats", timeout=5).json()
        return stats["cameras"][C.CAMERA]["camera_fps"] > 0
    except Exception as e:  # noqa: BLE001
        log.warning("Não consegui ler /api/stats do Frigate: %s", e)
        return False


def vigiar_camera():
    """Chamada 1x/min: um aviso quando a câmera cai, outro quando volta. Fora do horário, espera a manhã.
    ponytail: estado só na memória; se o notificador reiniciar durante a queda, avisa a queda de novo."""
    global _minutos_sem_video, _queda_avisada
    video = tem_video()
    _minutos_sem_video = 0 if video else _minutos_sem_video + 1
    if not dentro_horario():
        return
    if video and _queda_avisada:
        if enviar_texto(f"✅ Câmera da frente voltou\n{datetime.now():%H:%M:%S}"):
            _queda_avisada = False
    elif not _queda_avisada and _minutos_sem_video >= C.CAMERA_FORA_MINUTOS:
        _queda_avisada = enviar_texto(
            "⚠️ Câmera da frente SEM IMAGEM: o portão está sem vigilância.\n"
            f"Confira a energia e o cabo da câmera e o Wi-Fi das câmeras no PC.\n{datetime.now():%H:%M:%S}"
        )


# ---------------------------------------------------------------- processamento
def processar(depois: dict, forcar: bool = False):
    """forcar=True: rechecagem agendada de pessoa comum (não gasta tentativa)."""
    evento_id, label = depois["id"], depois["label"]

    with _trava:
        if evento_id in _notificados:
            return
        if not forcar and _tentativas.get(evento_id, 0) >= C.MAX_TENTATIVAS_POR_EVENTO:
            return
        if time.time() - _ultimo_alerta.get(label, 0) < C.COOLDOWN_SEGUNDOS:
            return
        _tentativas[evento_id] = _tentativas.get(evento_id, 0) + 1

    frame = baixar_frame()
    if frame is None:
        return
    caixa = escalar_caixa(depois["box"], frame, tamanho_detect())
    analise = analisar(label, frame, caixa)
    msg = decidir_mensagem(label, analise)
    # pessoa comum: só avisa se ficar PARADA no portão (quem passa andando na calçada não conta).
    # Correios (modelo/cor) continua avisando na hora.
    if msg and label == "person" and "CORREIOS" not in msg:
        with _trava:
            agora_caixa = _caixa_atual.get(evento_id, depois["box"])
        if forcar and andou(depois["box"], agora_caixa):
            log.info("Evento %s: pessoa andando pela calçada, sem alerta", evento_id)
            return
        falta = C.PESSOA_PARADA_SEGUNDOS - tempo_na_zona()
        if falta > 0:
            with _trava:
                agendar = evento_id not in _adiados
                _adiados.add(evento_id)
                _primeira_foto.setdefault(evento_id, (frame, caixa))
                if len(_primeira_foto) > 50:  # cada uma é um quadro inteiro na memória
                    _primeira_foto.pop(next(iter(_primeira_foto)))
            if agendar:  # uma rechecagem só; se a pessoa já tiver ido embora, morre aqui
                threading.Timer(falta + 0.5, processar, args=(depois,), kwargs={"forcar": True}).start()
            log.info("Evento %s: pessoa comum, esperando %.0fs parada", evento_id, falta)
            return
        caixa = escalar_caixa(agora_caixa, frame, tamanho_detect())
    if msg and "CORREIOS" not in msg:
        visto = conferir_presenca(label, frame, caixa)
        if visto is None:
            log.info("Evento %s (%s): já foi embora, sem alerta", evento_id, label)
            return
        frame, caixa = visto
        with _trava:
            foto = _primeira_foto.pop(evento_id, None)
        if foto is not None:  # confirmou que ficou: manda a foto de quando chegou (pessoa ainda inteira e de frente)
            frame, caixa = foto
    if msg and label == "person" and carro_parou_recente():
        msg += " (um carro parou na frente há pouco)"
    log.info("Evento %s (%s) analise=%s -> %s", evento_id, label, analise, msg or "ignorado")

    salvar_captura(evento_id, label, frame, caixa, analise, msg)
    if not msg:
        return

    with _trava:
        # recheca o cooldown: outro evento pode ter alertado enquanto este baixava o frame
        if evento_id in _notificados or time.time() - _ultimo_alerta.get(label, 0) < C.COOLDOWN_SEGUNDOS:
            return
        _notificados.add(evento_id)
        _ultimo_alerta[label] = time.time()
    legenda = f"{msg}\n{datetime.now():%H:%M:%S}"
    if label == "person":
        avisar_pc(frame, caixa, legenda)
        threading.Thread(target=avisar_tv, daemon=True).start()  # TV desligada não pode atrasar o Telegram
    enviar_telegram(frame, caixa, legenda)


def deve_processar(payload: dict) -> dict | None:
    """Filtro rápido (sem rede). Retorna o 'after' se o evento interessa."""
    if payload.get("type") not in ("new", "update"):
        return None
    depois = payload.get("after") or {}
    if depois.get("camera") != C.CAMERA or depois.get("false_positive"):
        return None
    zona = zona_alvo(depois.get("label", ""))
    if not zona or zona not in (depois.get("current_zones") or []):
        return None
    if depois.get("label") == "car":
        registrar_carro(depois)
    elif depois.get("box"):
        with _trava:
            _caixa_atual[depois["id"]] = depois["box"]
            if len(_caixa_atual) > 500:
                _caixa_atual.clear()
    if not dentro_horario():
        return None
    return depois


# ---------------------------------------------------------------- MQTT
def ao_conectar(cliente, _userdata, _flags, reason_code, _props):
    log.info("MQTT conectado (%s). Assinando frigate/events", reason_code)
    cliente.subscribe("frigate/events")
    cliente.subscribe(f"frigate/{C.ZONA_PESSOA}/person")
    ajustar_deteccao(cliente, forcar=True)


def ao_receber(_cliente, _userdata, msg):
    if msg.topic == f"frigate/{C.ZONA_PESSOA}/person":
        atualizar_zona(msg.payload)
        return
    try:
        payload = json.loads(msg.payload)
    except json.JSONDecodeError:
        return
    depois = deve_processar(payload)
    if depois:
        threading.Thread(target=processar, args=(depois,), daemon=True).start()


_estado_deteccao: bool | None = None


def ajustar_deteccao(cliente, forcar: bool = False):
    """Liga/desliga a detecção do Frigate conforme a janela de horário.

    Republica a cada chamada (1x/min): se o Frigate reiniciar, ele volta com a detecção
    do config.yml e perderia o OFF enviado antes de a câmera subir.
    """
    global _estado_deteccao
    if not C.DESLIGAR_FORA_HORARIO:
        return
    desejado = dentro_horario()
    cliente.publish(f"frigate/{C.CAMERA}/detect/set", "ON" if desejado else "OFF")
    if forcar or desejado != _estado_deteccao:
        log.info("Detecção do Frigate -> %s", "ON" if desejado else "OFF")
        _estado_deteccao = desejado


def loop_agenda(cliente):
    while True:
        time.sleep(60)
        try:
            if liberar_se_ocioso():
                log.info("Sem movimento: modelos fora da memória")
            ajustar_deteccao(cliente)
            vigiar_camera()
        except Exception as e:  # noqa: BLE001
            log.error("Erro na agenda: %s", e)


def main():
    global _cliente
    log.info(
        "Iniciando | NOTIFICAR=%s FILTRO_COR=%s APENAS_CORREIOS=%s ALERTA_CARRO=%s janela=%02d-%02dh",
        C.NOTIFICAR, C.FILTRO_COR, C.APENAS_CORREIOS, C.ALERTA_CARRO, C.HORA_INICIO, C.HORA_FIM,
    )
    if C.NOTIFICAR and not (C.TELEGRAM_TOKEN and C.TELEGRAM_CHAT_ID):
        log.error("NOTIFICAR=true mas TELEGRAM_TOKEN/TELEGRAM_CHAT_ID vazios no .env")
    C.DIR_CAPTURAS.mkdir(parents=True, exist_ok=True)

    cliente = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="notificador-portao")
    _cliente = cliente
    cliente.on_connect = ao_conectar
    cliente.on_message = ao_receber
    cliente.reconnect_delay_set(min_delay=2, max_delay=30)

    while True:
        try:
            cliente.connect(C.MQTT_HOST, C.MQTT_PORT, keepalive=60)
            break
        except OSError as e:
            log.warning("MQTT indisponível (%s), tentando de novo em 5s", e)
            time.sleep(5)

    threading.Thread(target=loop_agenda, args=(cliente,), daemon=True).start()
    cliente.loop_forever(retry_first_connection=True)


if __name__ == "__main__":
    main()
