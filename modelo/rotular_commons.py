"""Pré-rotula fotos do Commons: pessoa (detector COCO) + tronco amarelo (cor.py) => candidato a 'carteiro'.
Gera <saida>/images, <saida>/labels (YOLO) e revisao.jpg (folha com as caixas) para conferência MANUAL:
apague de images/ e labels/ o que não for carteiro dos Correios antes de treinar.

Roda no container do ultralytics (precisa de ultralytics + cv2):
docker run --rm --gpus all -v <datasets>:/datasets -v <portao-correios>:/p ultralytics/ultralytics:latest \
  python /p/modelo/rotular_commons.py /datasets/commons_correios /datasets/commons_carteiros
"""
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np
from ultralytics import YOLO

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "notificador"))
from cor import caixa_tronco, proporcao_amarelo, recortar  # noqa: E402

ENTRADA, SAIDA = Path(sys.argv[1]), Path(sys.argv[2])
MIN_AMARELO = 0.15  # mais frouxo que no notificador: aqui um humano revisa depois
MIN_ALTURA = 0.15   # pessoa ocupando pelo menos 15% da altura da foto (evita gente minúscula ao fundo)

if SAIDA.exists():
    shutil.rmtree(SAIDA)
(SAIDA / "images").mkdir(parents=True)
(SAIDA / "labels").mkdir(parents=True)

modelo = YOLO("yolov8s.pt")
miniaturas = []
for p in sorted(ENTRADA.glob("*.jpg")):
    img = cv2.imread(str(p))
    if img is None:
        continue
    h, w = img.shape[:2]
    linhas, desenho = [], img.copy()
    for b in modelo(img, classes=[0], conf=0.4, verbose=False)[0].boxes.xyxy.cpu().numpy().astype(int):
        x1, y1, x2, y2 = b
        if (y2 - y1) / h < MIN_ALTURA:
            continue
        amarelo = proporcao_amarelo(recortar(img, caixa_tronco((x1, y1, x2, y2), 0.15, 0.6)), 18, 35, 110, 110)
        if amarelo < MIN_AMARELO:
            continue
        linhas.append(f"0 {(x1 + x2) / 2 / w:.6f} {(y1 + y2) / 2 / h:.6f} {(x2 - x1) / w:.6f} {(y2 - y1) / h:.6f}")
        cv2.rectangle(desenho, (x1, y1), (x2, y2), (0, 0, 255), max(2, w // 200))
    if linhas:
        shutil.copyfile(p, SAIDA / "images" / p.name)
        (SAIDA / "labels" / f"{p.stem}.txt").write_text("\n".join(linhas) + "\n")
        m = cv2.resize(desenho, (300, int(300 * h / w)))[:300]
        m = cv2.copyMakeBorder(m, 0, 300 - m.shape[0], 0, 0, cv2.BORDER_CONSTANT)
        cv2.putText(m, str(len(miniaturas)), (5, 25), 0, 0.8, (0, 255, 255), 2)
        miniaturas.append(m)
        print(len(miniaturas) - 1, p.name)

if miniaturas:
    miniaturas += [np.zeros_like(miniaturas[0])] * (-len(miniaturas) % 6)
    cv2.imwrite(str(SAIDA / "revisao.jpg"), np.vstack([np.hstack(miniaturas[i:i + 6]) for i in range(0, len(miniaturas), 6)]))
print(f"{len(miniaturas)} candidatos de {len(list(ENTRADA.glob('*.jpg')))} fotos")
