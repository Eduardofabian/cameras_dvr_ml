"""Calibra o filtro de amarelo com imagens reais.

Modo 1 — imagens soltas (fotos, recortes):
    python ferramentas/03_calibrar_amarelo.py fotos/*.jpg

Modo 2 — capturas reais gravadas pelo notificador (o que importa de verdade):
    python ferramentas/03_calibrar_amarelo.py --capturas dados/bronze/capturas
    -> lista cada evento com a % de amarelo. Marque quais eram Correios e escolha
       um LIMIAR entre o maior valor de "não-Correios" e o menor de "Correios".

Requer: pip install opencv-python
"""
import argparse
import glob
import json
import sys
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "notificador"))
from cor import caixa_tronco, proporcao_amarelo, proporcao_azul, recortar  # noqa: E402

FAIXA = dict(h_min=18, h_max=35, s_min=110, v_min=110)  # mesmos padrões do config.py
TRONCO = (0.20, 0.70)


def modo_imagens(padroes):
    arquivos = [f for p in padroes for f in glob.glob(p)]
    print(f"{'arquivo':45} {'amarelo':>8} {'azul':>6}")
    for f in sorted(arquivos):
        img = cv2.imread(f)
        if img is None:
            continue
        print(f"{Path(f).name:45} {proporcao_amarelo(img, **FAIXA):>7.1%} {proporcao_azul(img):>6.1%}")


def modo_capturas(pasta: Path):
    jsonl = pasta / "capturas.jsonl"
    if not jsonl.exists():
        raise SystemExit(f"Sem {jsonl}. Rode o sistema alguns dias com FILTRO_COR=true (NOTIFICAR pode ficar false).")
    print(f"{'ts':20} {'label':7} {'modo':9} {'amarelo':>8} {'azul':>6}  arquivo")
    for linha in jsonl.read_text(encoding="utf-8").splitlines():
        r = json.loads(linha)
        if r.get("amarelo") is None:
            # recalcula a partir do frame salvo (útil se rodou com FILTRO_COR=false)
            frame = cv2.imread(str(pasta / r["ts"][:10] / f"{r['arquivo']}_frame.jpg"))
            if frame is None:
                continue
            caixa = tuple(r["caixa"])
            if r["label"] == "person":
                caixa = caixa_tronco(caixa, *TRONCO)
            regiao = recortar(frame, caixa)
            r["amarelo"] = proporcao_amarelo(regiao, **FAIXA)
            r["azul"] = proporcao_azul(regiao)
            r["modo"] = "recalc"
        azul = f"{r['azul']:>6.1%}" if r.get("azul") is not None else "     -"
        print(f"{r['ts']:20} {r['label']:7} {r.get('modo', ''):9} {r['amarelo']:>7.1%} {azul}  {r['arquivo']}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("imagens", nargs="*")
    p.add_argument("--capturas", type=Path)
    a = p.parse_args()
    if a.capturas:
        modo_capturas(a.capturas)
    elif a.imagens:
        modo_imagens(a.imagens)
    else:
        p.print_help()


if __name__ == "__main__":
    main()
