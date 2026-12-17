"""Heurística de cor: proporção de pixels amarelos (farda / carro dos Correios)."""
import cv2
import numpy as np


def proporcao_amarelo(img_bgr: np.ndarray, h_min: int, h_max: int, s_min: int, v_min: int) -> float:
    """Fração (0-1) de pixels dentro da faixa HSV de amarelo."""
    if img_bgr is None or img_bgr.size == 0:
        return 0.0
    hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)
    mascara = cv2.inRange(hsv, (h_min, s_min, v_min), (h_max, 255, 255))
    return float(cv2.countNonZero(mascara)) / float(mascara.size)


def proporcao_azul(img_bgr: np.ndarray, h_min: int = 100, h_max: int = 130, s_min: int = 80, v_min: int = 40) -> float:
    """Fração de pixels azuis (peito/ombro da farda dos Correios)."""
    return proporcao_amarelo(img_bgr, h_min, h_max, s_min, v_min)


def saturacao_media(img_bgr: np.ndarray) -> float:
    hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)
    return float(hsv[..., 1].mean())


def eh_infravermelho(img_bgr: np.ndarray, sat_max: float) -> bool:
    """Câmera em modo noturno/IR = imagem praticamente sem saturação."""
    return saturacao_media(img_bgr) < sat_max


def recortar(img: np.ndarray, caixa: tuple[int, int, int, int]) -> np.ndarray:
    x1, y1, x2, y2 = caixa
    h, w = img.shape[:2]
    x1, x2 = max(0, x1), min(w, x2)
    y1, y2 = max(0, y1), min(h, y2)
    if x2 <= x1 or y2 <= y1:
        return np.empty((0, 0, 3), dtype=np.uint8)
    return img[y1:y2, x1:x2]


def caixa_tronco(caixa: tuple[int, int, int, int], topo: float, base: float) -> tuple[int, int, int, int]:
    """Faixa do tronco (camisa) dentro da caixa da pessoa, cortando 15% das laterais."""
    x1, y1, x2, y2 = caixa
    alt, larg = y2 - y1, x2 - x1
    return (
        int(x1 + 0.15 * larg),
        int(y1 + topo * alt),
        int(x2 - 0.15 * larg),
        int(y1 + base * alt),
    )
