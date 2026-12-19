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
N.baixar_frame = lambda: (time.sleep(0.2), "frame")[1]
N.tamanho_detect = lambda: None
N.escalar_caixa = lambda caixa, frame, det: tuple(caixa)
N.salvar_captura = lambda *a, **k: None
N.enviar_telegram = lambda frame, caixa, legenda: enviados.append(legenda)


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

# 7. Correios avisa na hora, mesmo sem tempo parado
enviados.clear()
N._ultimo_alerta["person"] = 0.0
N.atualizar_zona(b"0")
N.atualizar_zona(b"1")
N.analisar = lambda label, frame, caixa: {**DESLIGADO, "modelo": 0.9}
N.processar(pessoa(5))
assert len(enviados) == 1 and "CORREIOS" in enviados[0], enviados

print("OK: 8 checagens passaram")
