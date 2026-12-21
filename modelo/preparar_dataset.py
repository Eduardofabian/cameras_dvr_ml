"""Monta o dataset de treino: carteiros (rotulados) + negativos (imagens sem rótulo = "isto não é carteiro").

Negativos vêm de datasets Roboflow com entregadores de outras empresas, coletes amarelos, mochilas de app,
caixas de papelão e câmeras de porta. Os rótulos originais deles (person, box...) são DESCARTADOS:
no nosso modelo só existe a classe 'carteiro', então ali tudo é fundo.

v2: + negativos da PRÓPRIA câmera (snapshots do Frigate: carros e pessoas que NÃO são carteiro, vistos do alto
e à noite; repetidos REPETIR_CAMERA vezes no treino porque são poucos e são exatamente o cenário real)
+ cópias em tons de cinza de parte dos carteiros (a câmera vira infravermelho P&B à noite).

Uso (da pasta portao-correios):  python modelo/preparar_dataset.py ../datasets [frigate/media/clips]
Saída: ../datasets/combinado/{train,valid}.txt + neg/ cinza/  (caminhos já no formato do container: /datasets/...)
ATENÇÃO: só passe a pasta da câmera se nenhuma foto dela for de carteiro (confira antes).
"""
import random
import shutil
import sys
from pathlib import Path

import cv2

BASE = Path(sys.argv[1]).resolve()
CAMERA = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else None
SAIDA = BASE / "combinado"
# máx. de imagens de treino por fonte (validação = máx // 5)
# construction-ppe (Ultralytics, CC BY 4.0): operários com colete refletivo/capacete = farda que NÃO é dos Correios
NEGATIVOS = {"doorbell": 800, "parcel": 250, "pessoa_caixas": 140, "touch": 450, "construction-ppe": 800}
POS = "correios_v2"
EXTRA_POS = "commons_carteiros"  # fotos do Wikimedia Commons pré-rotuladas e revisadas à mão (rotular_commons.py)
SINTETICOS = "sinteticos"  # v5: carteiros colados em fotos da câmera (gerar_sinteticos.py); opcional
FRACAO_CINZA = 0.4
REPETIR_CAMERA = 2  # v4: ~490 fotos da câmera (eram 43 com 5x); mais que isso abafava o resto
random.seed(42)


def no_container(p: Path) -> str:
    return "/datasets/" + p.relative_to(BASE).as_posix()


def main():
    if SAIDA.exists():
        shutil.rmtree(SAIDA)
    listas = {"train": [], "valid": []}

    for split in listas:
        listas[split] += [no_container(p) for p in sorted((BASE / POS / split / "images").glob("*.jpg"))]

    extra = sorted((BASE / EXTRA_POS / "images").glob("*.jpg"))
    random.shuffle(extra)
    corte = int(len(extra) * 0.8)
    listas["train"] += [no_container(p) for p in extra[:corte]]
    listas["valid"] += [no_container(p) for p in extra[corte:]]

    for split in listas:
        listas[split] += [no_container(p) for p in sorted((BASE / SINTETICOS / split / "images").glob("*.jpg"))]

    for nome, maximo in NEGATIVOS.items():
        for split, limite in (("train", maximo), ("valid", maximo // 5)):
            pasta = BASE / nome / split / "images"
            if not pasta.exists():  # layout Ultralytics: images/{train,val}
                pasta = BASE / nome / "images" / ("val" if split == "valid" else split)
            imgs = sorted(pasta.glob("*"))
            escolhidas = random.sample(imgs, min(limite, len(imgs)))
            destino = SAIDA / "neg" / split / "images"  # sem pasta labels -> YOLO trata como fundo
            destino.mkdir(parents=True, exist_ok=True)
            for p in escolhidas:
                novo = destino / f"{nome}_{p.name}"
                shutil.copyfile(p, novo)
                listas[split].append(no_container(novo))

    # carteiros em tons de cinza (simula o infravermelho noturno); rótulo é o mesmo
    for split in listas:
        imgs = sorted((BASE / POS / split / "images").glob("*.jpg"))
        destino = SAIDA / "cinza" / split
        (destino / "images").mkdir(parents=True, exist_ok=True)
        (destino / "labels").mkdir(parents=True, exist_ok=True)
        for p in random.sample(imgs, int(len(imgs) * FRACAO_CINZA)):
            cinza = cv2.cvtColor(cv2.cvtColor(cv2.imread(str(p)), cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
            cv2.imwrite(str(destino / "images" / f"cinza_{p.name}"), cinza)
            shutil.copyfile(BASE / POS / split / "labels" / f"{p.stem}.txt", destino / "labels" / f"cinza_{p.stem}.txt")
            listas[split].append(no_container(destino / "images" / f"cinza_{p.name}"))

    # negativos da própria câmera: 80% treino (repetidos), 20% validação
    if CAMERA:
        fotos = sorted(CAMERA.glob("*-clean.webp"))
        random.shuffle(fotos)
        corte = int(len(fotos) * 0.8)
        for split, grupo, vezes in (("train", fotos[:corte], REPETIR_CAMERA), ("valid", fotos[corte:], 1)):
            destino = SAIDA / "neg" / split / "images"
            destino.mkdir(parents=True, exist_ok=True)
            for p in grupo:
                novo = destino / f"camera_{p.stem}.jpg"
                cv2.imwrite(str(novo), cv2.imread(str(p)))
                listas[split] += [no_container(novo)] * vezes

    for split, linhas in listas.items():
        random.shuffle(linhas)
        (SAIDA / f"{split}.txt").write_text("\n".join(linhas) + "\n", encoding="utf-8")
        pos = sum(POS in l or EXTRA_POS in l or "/cinza/" in l or SINTETICOS in l for l in linhas)
        print(f"{split}: {len(linhas)} imagens ({pos} com carteiro, {len(linhas) - pos} negativas)")


if __name__ == "__main__":
    main()
