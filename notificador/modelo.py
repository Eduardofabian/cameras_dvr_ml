"""Detector de carteiro: YOLOv8 (1 classe) treinado com Correios + negativos (ver modelo/README.md), rodando via
OpenCV DNN (ONNX), sem PyTorch na imagem do notificador. ~0,7 s por imagem na CPU, só em eventos de pessoa."""
import ctypes
import threading
import time
from pathlib import Path

import cv2
import numpy as np

_redes: dict = {}  # caminho -> rede carregada (sai da RAM em liberar_se_ocioso)
_ultimo_uso = 0.0
_trava = threading.Lock()  # a rede do OpenCV não aguenta duas threads ao mesmo tempo


def liberar_se_ocioso(segundos: float = 60) -> bool:
    """Tira os modelos da RAM (~700 MB) se ninguém os usa há `segundos`. O próximo evento recarrega (~1 s)."""
    with _trava:
        if not _redes or time.monotonic() - _ultimo_uso < segundos:
            return False
        _redes.clear()
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)  # sem isso o Python segura ~230 MB já livres
    except (OSError, AttributeError):
        pass  # fora do Linux (testes no Windows)
    return True


def detectar(img: np.ndarray, caminho: Path, conf: float = 0.25, tam: int = 640,
             classes: tuple[int, ...] = (0,)) -> list[tuple[int, int, int, int, float]]:
    """Caixas (x1, y1, x2, y2, score) das classes pedidas (0 = 'carteiro'). Lista vazia se o modelo não existir."""
    if img is None or img.size == 0 or not Path(caminho).exists():
        return []
    # letterbox: redimensiona mantendo a proporção e completa com cinza (como no treino)
    h, w = img.shape[:2]
    r = tam / max(h, w)
    nh, nw = round(h * r), round(w * r)
    tela = np.full((tam, tam, 3), 114, np.uint8)
    tela[:nh, :nw] = cv2.resize(img, (nw, nh))
    global _ultimo_uso
    with _trava:
        if str(caminho) not in _redes:
            _redes[str(caminho)] = cv2.dnn.readNetFromONNX(str(caminho))
        rede = _redes[str(caminho)]
        rede.setInput(cv2.dnn.blobFromImage(tela, 1 / 255.0, (tam, tam), swapRB=True))
        _ultimo_uso = time.monotonic()
        saida = rede.forward()[0].T  # (8400, 4 + n_classes): cx, cy, w, h, score

    notas = saida[:, [4 + c for c in classes]].max(axis=1)
    saida, notas = saida[notas >= conf], notas[notas >= conf]
    if not len(saida):
        return []
    xywh = [[(cx - bw / 2) / r, (cy - bh / 2) / r, bw / r, bh / r] for cx, cy, bw, bh in saida[:, :4]]
    scores = notas.astype(float).tolist()
    manter = cv2.dnn.NMSBoxes(xywh, scores, conf, 0.5)
    return [
        (int(x), int(y), int(x + bw), int(y + bh), scores[i])
        for i in np.array(manter).flatten()
        for x, y, bw, bh in [xywh[i]]
    ]


def score_na_pessoa(img: np.ndarray, pessoa: tuple[int, int, int, int], caminho: Path) -> float | None:
    """Maior score de carteiro cujo centro cai dentro da caixa da pessoa. None se não há modelo."""
    if not Path(caminho).exists():
        return None
    x1, y1, x2, y2 = pessoa
    melhores = [s for cx1, cy1, cx2, cy2, s in detectar(img, caminho)
                if x1 <= (cx1 + cx2) / 2 <= x2 and y1 <= (cy1 + cy2) / 2 <= y2]
    return round(max(melhores, default=0.0), 3)


CLASSES_COCO = {"person": (0,), "car": (2, 5, 7)}  # carro, ônibus, caminhão/picape


def presente(img: np.ndarray, label: str, caixa: tuple[int, int, int, int], caminho: Path,
             conf: float = 0.15) -> list[tuple[int, int, int, int]]:
    """Caixas ATUAIS de pessoa/carro perto de onde o Frigate viu por último (maior score primeiro); [] se já foi embora.
    O Frigate segue contando o objeto na zona por alguns segundos depois de perdê-lo, então a contagem não basta.
    conf baixa de propósito: nas fotos salvas, calçada vazia dá 0,00 e gente à noite/agachada dá 0,20+."""
    x1, y1, x2, y2 = caixa
    lado = max(x2 - x1, y2 - y1)
    ax, ay = max(x1 - 2 * lado, 0), max(y1 - 2 * lado, 0)
    achados = [(a + ax, b + ay, c + ax, d + ay, s) for a, b, c, d, s in
               detectar(img[ay:y2 + 2 * lado, ax:x2 + 2 * lado], caminho, conf, classes=CLASSES_COCO[label])]
    folga = lado / 2
    perto = [d for d in achados if x1 - folga < (d[0] + d[2]) / 2 < x2 + folga and y1 - folga < (d[1] + d[3]) / 2 < y2 + folga]
    return [d[:4] for d in sorted(perto, key=lambda d: -d[4])]
