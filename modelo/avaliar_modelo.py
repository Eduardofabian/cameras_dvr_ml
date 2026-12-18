"""Testa o modelo ONNX fora do Docker: carteiros da validação (deve dar alto) vs. fotos da SUA câmera (deve dar baixo).
Uso: python modelo/avaliar_modelo.py [modelo/carteiro.onnx]
"""
import sys
from pathlib import Path

import cv2

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "notificador"))
from modelo import detectar  # noqa: E402

onnx = Path(sys.argv[1]) if len(sys.argv) > 1 else RAIZ / "modelo" / "carteiro.onnx"
positivos = sorted((RAIZ.parent / "datasets" / "correios_v2" / "valid" / "images").glob("*.jpg"))[:60]
camera = sorted((RAIZ / "frigate" / "media" / "clips").glob("*-clean.webp"))


def maior_score(p: Path) -> float:
    img = cv2.imread(str(p))
    return max((d[4] for d in detectar(img, onnx)), default=0.0)


for nome, arquivos, alvo in (("carteiros (validação)", positivos, "alto"), ("sua câmera (pessoas/carros)", camera, "baixo")):
    scores = [maior_score(p) for p in arquivos]
    acima = sum(s >= 0.5 for s in scores)
    print(f"{nome}: {len(scores)} imagens, {acima} com score >= 0.5 (esperado {alvo})")
    if alvo == "baixo":
        for p, s in zip(arquivos, scores):
            if s >= 0.5:
                print(f"   FALSO POSITIVO {s:.2f}: {p.name}")
