"""Checagem rápida da lógica de decisão, sem Frigate/MQTT/OpenCV.
Rode:  python notificador/teste_notificador.py
"""
import sys
import threading
import time
import types
from pathlib import Path

for nome in ("cv2", "numpy", "requests", "paho", "paho.mqtt", "paho.mqtt.client"):
    sys.modules.setdefault(nome, types.ModuleType(nome))
sys.modules["numpy"].ndarray = getattr(sys.modules["numpy"], "ndarray", object)
sys.path.insert(0, str(Path(__file__).parent))

import config as C  # noqa: E402
import notificador as N  # noqa: E402

DESLIGADO = {"modo": "desligado", "amarelo": None, "azul": None, "correios": None}
enviados = []
no_pc = []
N.baixar_frame = lambda: (time.sleep(0.2), "frame")[1]
N.tamanho_detect = lambda: None
N.conferir_presenca = lambda label, frame, caixa: (frame, caixa)
N.escalar_caixa = lambda caixa, frame, det: tuple(caixa)
N.salvar_captura = lambda *a, **k: None
N.enviar_telegram = lambda frame, caixa, legenda: enviados.append(legenda)
avisar_tv = N.avisar_tv  # a de verdade, testada no item 10
na_tv = []
N.avisar_tv = lambda: na_tv.append(1)
N.avisar_pc = lambda frame, caixa, legenda: no_pc.append((frame, legenda))


def pessoa(i):
    return {"id": f"p-{i}", "label": "person", "box": [0, 0, 10, 10]}


# 1. carro: genérico só com a flag; amarelo continua tendo prioridade
C.ALERTA_CARRO_QUALQUER = False
assert N.decidir_mensagem("car", DESLIGADO) is None
C.ALERTA_CARRO_QUALQUER = True
assert N.decidir_mensagem("car", DESLIGADO) == "🚗 Carro parou na frente"
C.ALERTA_CARRO = True
assert "AMARELO" in N.decidir_mensagem("car", {"modo": "cor", "amarelo": 0.4, "azul": None, "correios": True})

# 1b. pessoa: modelo de carteiro acima do limiar vence; abaixo cai no genérico; IR + modelo ainda funciona
assert "modelo 87%" in N.decidir_mensagem("person", {**DESLIGADO, "modelo": 0.87})
assert N.decidir_mensagem("person", {**DESLIGADO, "modelo": 0.10}) == "🚶 Pessoa no portão"
assert "modelo" in N.decidir_mensagem("person", {"modo": "ir", "amarelo": None, "azul": None, "correios": None, "modelo": 0.9})

# 2. "carro parou há pouco" usa a hora em que PAROU (vizinho estacionado há horas não conta)
agora = time.time()
N.registrar_carro({"id": "c-velho"}, agora - 3000)
assert not N.carro_parou_recente(agora)
N.registrar_carro({"id": "c-velho"}, agora)  # updates do mesmo carro não renovam a hora
assert not N.carro_parou_recente(agora)
N.registrar_carro({"id": "c-novo"}, agora - 30)
assert N.carro_parou_recente(agora)

# 3. pessoa no portão logo depois do carro -> mensagem com contexto (já parada há 1 min)
N.atualizar_zona(b"1", time.time() - 60)
N.processar(pessoa(0))
assert enviados == [f"🚶 Pessoa no portão (um carro parou na frente há pouco)\n{enviados[0].split(chr(10))[1]}"], enviados

# 4. duas pessoas ao mesmo tempo -> 1 alerta só (cooldown)
enviados.clear()
N._ultimo_alerta["person"] = 0.0
ts = [threading.Thread(target=N.processar, args=(pessoa(i),)) for i in (1, 2)]
[t.start() for t in ts]
[t.join() for t in ts]
assert len(enviados) == 1, enviados

# 5. pessoa passando na calçada (zona ocupada há 1s): não avisa agora; se sair antes do tempo, nunca avisa
enviados.clear()
N._ultimo_alerta["person"] = 0.0
C.PESSOA_PARADA_SEGUNDOS = 1
N.atualizar_zona(b"0")
N.atualizar_zona(b"1")
N.processar(pessoa(3))
assert enviados == [], enviados
N.atualizar_zona(b"0")  # foi embora
time.sleep(1.8)
assert enviados == [], enviados

# 6. pessoa que FICA parada: a rechecagem agendada avisa
N.atualizar_zona(b"1")
N.processar(pessoa(4))
assert enviados == []
time.sleep(1.8)
assert len(enviados) == 1 and enviados[0].startswith("🚶 Pessoa no portão"), enviados

# 6b. pessoa que passa DEVAGAR (zona ocupada o tempo todo, mas a caixa andou): não avisa
enviados.clear()
N._ultimo_alerta["person"] = 0.0
N.atualizar_zona(b"0")
N.atualizar_zona(b"1")
N.processar(pessoa(6))
N._caixa_atual["p-6"] = [0, 40, 10, 50]  # desceu 40 px numa pessoa de 10 px
time.sleep(1.8)
assert enviados == [], enviados
assert not N.andou([0, 0, 10, 10], [2, 3, 12, 13])  # mexer no lugar não conta

# 6c. Frigate ainda conta a pessoa na zona, mas ela já saiu da imagem: não avisa (nem carro, nem na tela do PC)
enviados.clear(); no_pc.clear(); na_tv.clear()
N._ultimo_alerta["person"] = N._ultimo_alerta["car"] = 0.0
N.atualizar_zona(b"1", time.time() - 60)
N.conferir_presenca = lambda label, frame, caixa: None
N.processar(pessoa(7))
N.processar({"id": "c-7", "label": "car", "box": [0, 0, 10, 10]})
assert enviados == [] and no_pc == [] and na_tv == [], (enviados, no_pc, na_tv)

# 6d. a foto que vai é a de quando a pessoa chegou, não a dos ~10 s
enviados.clear(); fotos = []; no_pc.clear()
N._ultimo_alerta["person"] = 0.0
N.enviar_telegram = lambda frame, caixa, legenda: (fotos.append(frame), enviados.append(legenda))
N.conferir_presenca = lambda label, frame, caixa: (frame, caixa)
quadros = iter(["chegada", "depois"])
N.baixar_frame = lambda: next(quadros)
N.atualizar_zona(b"0"); N.atualizar_zona(b"1")
N.processar(pessoa(8))
time.sleep(1.8)
assert fotos == ["chegada"], fotos
assert no_pc == [("chegada", enviados[0])], no_pc  # a janela do PC recebe o mesmo aviso e a mesma foto
assert na_tv == [1], na_tv
N.baixar_frame = lambda: (time.sleep(0.2), "frame")[1]

# 6e. pés dentro/fora da zona (polígono relativo da calçada)
zona = N.np.array([[0.46, 1.0], [0.65, 0.0], [0.77, 0.0], [0.73, 1.0]], N.np.float32) if hasattr(N.np, "array") else None
if zona is not None:
    assert N.na_zona((850, 300, 880, 400), (720, 1280), zona)      # na calçada
    assert not N.na_zona((100, 300, 160, 400), (720, 1280), zona)  # no asfalto
assert N.na_zona((0, 0, 1, 1), (720, 1280), None)  # sem zona lida, não barra

# 7. Correios avisa na hora, mesmo sem tempo parado
enviados.clear()
N._ultimo_alerta["person"] = 0.0
N.atualizar_zona(b"0")
N.atualizar_zona(b"1")
N.analisar = lambda label, frame, caixa: {**DESLIGADO, "modelo": 0.9}
N.processar(pessoa(5))
assert len(enviados) == 1 and "CORREIOS" in enviados[0], enviados

# 8. câmera fora do ar: um aviso só na queda, um só na volta; oscilação curta e madrugada não avisam
textos = []
chega = True
video = dia = True
N.enviar_texto = lambda t: (textos.append(t), chega)[1]
N.tem_video = lambda: video
N.dentro_horario = lambda: dia
C.CAMERA_FORA_MINUTOS = 3


def minutos(n):
    for _ in range(n):
        N.vigiar_camera()


video = False; minutos(2); video = True; minutos(1); video = False; minutos(2)
assert textos == [], textos  # duas quedas curtas não somam
minutos(10)
assert len(textos) == 1 and "SEM IMAGEM" in textos[0], textos
video = True; minutos(5)
assert len(textos) == 2 and "voltou" in textos[1], textos
textos.clear(); dia = video = False; minutos(10)
assert textos == [], textos
dia = True; minutos(1)
assert len(textos) == 1, textos  # caiu de madrugada: avisa quando o horário começa
video = True; dia = False; minutos(3)
assert len(textos) == 1, textos
dia = True; minutos(1)
assert len(textos) == 2 and "voltou" in textos[1], textos
textos.clear(); chega = video = False; minutos(4)
chega = True; minutos(5)
assert len(textos) == 3, textos  # sem internet nos minutos 3 e 4; chegou no 5 e parou

# 9. modelos saem da memória só depois de ociosos
M = sys.modules["modelo"]
M._redes["x"] = object()
M._ultimo_uso = time.monotonic()
assert not M.liberar_se_ocioso(60) and M._redes
M._ultimo_uso -= 61
assert M.liberar_se_ocioso(60) and not M._redes
assert not M.liberar_se_ocioso(60)  # já vazio: nada a fazer

# 10. TV: abre só se estiver ligada; em espera, fora da rede ou sem TV_IP, não abre nem quebra
aberturas = []


def tv(estado):
    def get(url, timeout):
        if estado is None:
            raise OSError("sem rede")
        return types.SimpleNamespace(json=lambda: {"device": {"PowerState": estado}})
    N.requests = types.SimpleNamespace(
        get=get, post=lambda url, timeout: (aberturas.append(url), types.SimpleNamespace(ok=True))[1])
    avisar_tv()


C.TV_IP = ""; tv("on")
C.TV_IP = "tv"; tv("standby"); tv(None)
assert aberturas == [], aberturas
tv("on")
assert aberturas == ["http://tv:8001/api/v2/applications/CamPip0001.CameraPip"], aberturas

print("OK: 14 checagens passaram")
