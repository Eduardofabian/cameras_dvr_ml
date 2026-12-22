"""Configuração central do notificador. Tudo vem de variável de ambiente (.env)."""
import os
from pathlib import Path


def _bool(nome: str, padrao: bool = False) -> bool:
    return os.getenv(nome, str(padrao)).strip().lower() in ("1", "true", "sim", "yes", "on")


def _int(nome: str, padrao: int) -> int:
    return int(os.getenv(nome, padrao))


def _float(nome: str, padrao: float) -> float:
    return float(os.getenv(nome, padrao))


# ---------- Conexões ----------
MQTT_HOST = os.getenv("MQTT_HOST", "mosquitto")
MQTT_PORT = _int("MQTT_PORT", 1883)
FRIGATE_URL = os.getenv("FRIGATE_URL", "http://frigate:5000").rstrip("/")

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

# TV Samsung que abre a câmera quando chega alguém (app instalado conforme tv/). Vazio = não usa TV.
TV_IP = os.getenv("TV_IP", "")
TV_APP = "CamPip0001.CameraPip"

# ---------- Nomes no Frigate (precisam bater com frigate/config/config.yml) ----------
CAMERA = os.getenv("CAMERA", "frente")
ZONA_PESSOA = os.getenv("ZONA_PESSOA", "portao")
ZONA_CARRO = os.getenv("ZONA_CARRO", "rua")

# ---------- Comportamento ----------
NOTIFICAR = _bool("NOTIFICAR", False)          # padrão seguro: só loga
HORA_INICIO = _int("HORA_INICIO", 6)
HORA_FIM = _int("HORA_FIM", 19)                # exclusivo: 19 => até 18:59
DESLIGAR_FORA_HORARIO = _bool("DESLIGAR_FORA_HORARIO", True)
COOLDOWN_SEGUNDOS = _int("COOLDOWN_SEGUNDOS", 120)
MAX_TENTATIVAS_POR_EVENTO = 3                  # quantas vezes reanalisar o mesmo objeto
# Pessoa comum só vira alerta se ficar parada na zona esse tempo (+3s do loitering do Frigate = ~10s).
# A foto do alerta é a de quando ela chegou; o aviso só sai se aos ~10s ela ainda estiver dentro da zona.
# Correios avisa na hora. Calçada inteira é zona, então quem passa andando devagar não deve apitar.
PESSOA_PARADA_SEGUNDOS = _int("PESSOA_PARADA_SEGUNDOS", 7)

# Sem imagem por tantos minutos seguidos -> aviso de câmera fora do ar (reinício do Frigate leva menos que isso)
CAMERA_FORA_MINUTOS = _int("CAMERA_FORA_MINUTOS", 3)

# ---------- Filtro de amarelo ----------
FILTRO_COR = _bool("FILTRO_COR", False)
APENAS_CORREIOS = _bool("APENAS_CORREIOS", False)
ALERTA_CARRO = _bool("ALERTA_CARRO", False)
# Alerta para QUALQUER carro que pare na zona "rua" (não precisa de cor; pode ser barulhento)
ALERTA_CARRO_QUALQUER = _bool("ALERTA_CARRO_QUALQUER", False)
# Pessoa no portão até N segundos depois de um carro parar na frente -> mensagem ganha esse contexto
JANELA_CARRO_PESSOA = _int("JANELA_CARRO_PESSOA", 120)
# Farda = (amarelo E azul no tronco: camisa com peito azul) OU muito amarelo (jaqueta de moto, toda amarela).
# Calibrado em 1.355 carteiros vistos de câmera (dataset Roboflow frigate-brasil/correios): só "E" pegava 77%, com "OU" 98%.
LIMIAR_PESSOA_AMARELO = _float("LIMIAR_PESSOA_AMARELO", 0.08)
LIMIAR_PESSOA_AZUL = _float("LIMIAR_PESSOA_AZUL", 0.10)
LIMIAR_PESSOA_SO_AMARELO = _float("LIMIAR_PESSOA_SO_AMARELO", 0.20)
LIMIAR_CARRO = _float("LIMIAR_CARRO", 0.20)

# Modelo de carteiro (ONNX). Se o arquivo não existir, o notificador segue só com o filtro de cor.
MODELO_CARTEIRO = Path(os.getenv("MODELO_CARTEIRO", "/app/modelo/carteiro.onnx"))
LIMIAR_MODELO = _float("LIMIAR_MODELO", 0.5)
# YOLOv8s comum (COCO): confere se a pessoa/carro AINDA está na imagem antes de avisar. Sem o arquivo, avisa sem conferir.
MODELO_PRESENCA = Path(os.getenv("MODELO_PRESENCA", "/app/modelo/yolov8s.onnx"))

# Faixa HSV do amarelo Correios (OpenCV: H 0-179). Ajuste com ferramentas/03_calibrar_amarelo.py
H_MIN = _int("AMARELO_H_MIN", 18)
H_MAX = _int("AMARELO_H_MAX", 35)
S_MIN = _int("AMARELO_S_MIN", 110)
V_MIN = _int("AMARELO_V_MIN", 110)

# Saturação média do frame abaixo disso = câmera em infravermelho (sem cor)
IR_SAT_MAX = _float("IR_SAT_MAX", 18.0)

# Recorte do tronco dentro da caixa da pessoa (fração da altura)
TRONCO_TOPO = 0.20
TRONCO_BASE = 0.70

# ---------- Saída ----------
DIR_CAPTURAS = Path(os.getenv("DIR_CAPTURAS", "/app/dados/bronze/capturas"))
