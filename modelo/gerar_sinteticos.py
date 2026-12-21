"""Cola carteiros do dataset em fotos da PRÓPRIA câmera, nas posições e tamanhos em que pessoas reais aparecem.
Serve enquanto não há foto real do carteiro neste ângulo.

Uso: python modelo/gerar_sinteticos.py ../datasets eventos.json pasta_clips n_treino n_valid
Saída: ../datasets/sinteticos/{train,valid}/{images,labels}
Carteiro de train vem só do train original (e valid do valid), pra validação não ver recorte repetido.
ponytail: recorte com GrabCut (sem baixar modelo de segmentação); se a borda ficar ruim demais, usar YOLO-seg.
"""
import json
import random
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np

BASE, EVENTOS, CLIPS = Path(sys.argv[1]).resolve(), Path(sys.argv[2]), Path(sys.argv[3])
N = {"train": int(sys.argv[4]), "valid": int(sys.argv[5])}
random.seed(42)


def recortar_carteiro(img_path: Path, rotulo: Path):
    """(recorte BGR, máscara 0..1) do maior carteiro da foto, ou None se o recorte não prestar."""
    img = cv2.imread(str(img_path))
    linhas = [list(map(float, l.split()))[1:5] for l in rotulo.read_text().splitlines() if len(l.split()) == 5]
    if img is None or not linhas:
        return None
    H, W = img.shape[:2]
    cx, cy, w, h = max(linhas, key=lambda b: b[2] * b[3])
    x1, y1, x2, y2 = int((cx - w / 2) * W), int((cy - h / 2) * H), int((cx + w / 2) * W), int((cy + h / 2) * H)
    if min(x1, y1) < 2 or x2 > W - 2 or y2 > H - 2:  # cortado pela borda
        return None
    bw, bh = x2 - x1, y2 - y1
    if bh < 90 or not 1.7 <= bh / max(bw, 1) <= 4.5:  # só corpo inteiro, em pé
        return None
    if bh > 220:  # na câmera a pessoa tem ~100 px; GrabCut em foto grande leva minutos
        esc = 220 / bh
        img = cv2.resize(img, None, fx=esc, fy=esc, interpolation=cv2.INTER_AREA)
        H, W = img.shape[:2]
        x1, y1, x2, y2 = (int(v * esc) for v in (x1, y1, x2, y2))
        bw, bh = x2 - x1, y2 - y1
    m = int(bh * 0.12)
    ax, ay = max(x1 - m, 0), max(y1 - m, 0)
    area = img[ay:min(y2 + m, H), ax:min(x2 + m, W)]
    masc = np.zeros(area.shape[:2], np.uint8)
    try:
        cv2.grabCut(area, masc, (x1 - ax, y1 - ay, bw, bh), np.zeros((1, 65)), np.zeros((1, 65)), 5, cv2.GC_INIT_WITH_RECT)
    except cv2.error:
        return None
    fg = np.isin(masc, (1, 3)).astype(np.uint8)
    n, comp, st, _ = cv2.connectedComponentsWithStats(fg)
    if n < 2:
        return None
    k = 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))
    x, y, mw, mh, a = st[k]
    cheio = a / (mw * mh)
    if mh < 0.88 * bh or not 0.35 <= cheio <= 0.8:  # perdeu cabeça/pernas, ou levou o fundo junto
        return None
    return area[y:y + mh, x:x + mw], (comp[y:y + mh, x:x + mw] == k).astype(np.float32)


def colar(fundo, recorte, masc, pe_x, pe_y, altura):
    H, W = fundo.shape[:2]
    h = int(altura)
    w = max(int(recorte.shape[1] * h / recorte.shape[0]), 4)
    x, y = int(pe_x - w / 2), int(pe_y - h)
    if x < 0 or y < 0 or x + w > W or y + h > H:
        return None
    r = cv2.resize(recorte, (w, h), interpolation=cv2.INTER_AREA).astype(np.float32)
    m = cv2.GaussianBlur(cv2.resize(masc, (w, h), interpolation=cv2.INTER_AREA), (3, 3), 0)[..., None]
    roi = fundo[y:y + h, x:x + w].astype(np.float32)
    ganho = np.clip(roi.mean() / max(r[m[..., 0] > .5].mean(), 1), 0.6, 1.4) ** 0.5  # meia correção de luz
    if fundo.std(axis=2).mean() < 4:  # cena em infravermelho: carteiro também fica P&B
        r = np.repeat(cv2.cvtColor(r, cv2.COLOR_BGR2GRAY)[..., None], 3, axis=2)
    saida = fundo.copy()
    saida[y:y + h, x:x + w] = np.clip(np.clip(r * ganho * random.uniform(.9, 1.1), 0, 255) * m + roi * (1 - m), 0, 255)
    return saida, ((x + w / 2) / W, (y + h / 2) / H, w / W, h / H)


def main():
    eventos = json.load(open(EVENTOS, encoding="utf-8-sig"))
    holdout = {p.name for p in (BASE / "holdout_camera").iterdir()}
    fundos, lugares = [], []
    for e in eventos:
        f = CLIPS / f"frente-{e['id']}-clean.webp"
        if e["label"] == "car" and f.exists() and f.name not in holdout:
            fundos.append(f)
        elif e["label"] == "person":
            x, y, w, h = e["data"]["box"]
            if h / max(w, 1e-6) > 1.0 and h > .10:  # em pé (caixa relativa; a imagem é 1,47x mais larga)
                lugares.append((x + w / 2, y + h, h))
    random.shuffle(fundos)
    corte = int(len(fundos) * .85)
    grupos = {"train": fundos[:corte], "valid": fundos[corte:]}

    saida = BASE / "sinteticos"
    if saida.exists():
        shutil.rmtree(saida)
    for split, n in N.items():
        origem = BASE / "correios_v2" / split
        recortes = [r for p in sorted((origem / "images").glob("*.jpg"))
                    if (r := recortar_carteiro(p, origem / "labels" / f"{p.stem}.txt"))]
        print(f"{split}: {len(recortes)} recortes bons, {len(grupos[split])} fundos, {len(lugares)} posições")
        (saida / split / "images").mkdir(parents=True)
        (saida / split / "labels").mkdir(parents=True)
        feitos = 0
        for _ in range(n * 20):
            if feitos == n:
                break
            fundo = cv2.imread(str(random.choice(grupos[split])))
            rec, masc = random.choice(recortes)
            if random.random() < .5:
                rec, masc = rec[:, ::-1], masc[:, ::-1]
            px, py, ph = random.choice(lugares)
            H, W = fundo.shape[:2]
            r = colar(fundo, rec, masc, px * W, py * H, ph * H * random.uniform(.95, 1.1))
            if not r:
                continue
            img, caixa = r
            cv2.imwrite(str(saida / split / "images" / f"sint_{feitos:04d}.jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 88])
            (saida / split / "labels" / f"sint_{feitos:04d}.txt").write_text("0 " + " ".join(f"{v:.6f}" for v in caixa))
            feitos += 1
        assert feitos == n, f"{split}: só {feitos} de {n}"


if __name__ == "__main__":
    main()
