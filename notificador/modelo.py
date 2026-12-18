"""Detector de carteiro: YOLOv8 (1 classe) treinado com Correios + negativos (ver modelo/README.md), rodando via
OpenCV DNN (ONNX), sem PyTorch na imagem do notificador. ~0,7 s por imagem na CPU, só em eventos de pessoa."""
from pathlib import Path

import cv2
import numpy as np

_redes: dict = {}  # caminho -> rede carregada (carrega 1x)


def detectar(img: np.ndarray, caminho: Path, conf: float = 0.25, tam: int = 640) -> list[tuple[int, int, int, int, float]]:
    """Caixas (x1, y1, x2, y2, score) de 'carteiro' na imagem. Lista vazia se o modelo não existir."""
    if img is None or img.size == 0 or not Path(caminho).exists():
        return []
    if str(caminho) not in _redes:
        _redes[str(caminho)] = cv2.dnn.readNetFromONNX(str(caminho))
    rede = _redes[str(caminho)]

    # letterbox: redimensiona mantendo a proporção e completa com cinza (como no treino)
    h, w = img.shape[:2]
    r = tam / max(h, w)
    nh, nw = round(h * r), round(w * r)
    tela = np.full((tam, tam, 3), 114, np.uint8)
    tela[:nh, :nw] = cv2.resize(img, (nw, nh))
    rede.setInput(cv2.dnn.blobFromImage(tela, 1 / 255.0, (tam, tam), swapRB=True))
    saida = rede.forward()[0].T  # (8400, 4 + n_classes): cx, cy, w, h, score

    saida = saida[saida[:, 4] >= conf]
    if not len(saida):
        return []
    xywh = [[(cx - bw / 2) / r, (cy - bh / 2) / r, bw / r, bh / r] for cx, cy, bw, bh in saida[:, :4]]
    scores = saida[:, 4].astype(float).tolist()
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
