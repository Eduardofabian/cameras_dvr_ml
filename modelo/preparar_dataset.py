"""Monta o dataset de treino: carteiros (rotulados) + negativos (imagens sem rótulo = "isto não é carteiro").

Negativos vêm de datasets Roboflow com entregadores de outras empresas, coletes amarelos, mochilas de app,
caixas de papelão e câmeras de porta. Os rótulos originais deles (person, box...) são DESCARTADOS:
no nosso modelo só existe a classe 'carteiro', então ali tudo é fundo.

Uso (da pasta portao-correios):  python modelo/preparar_dataset.py ../datasets
Saída: ../datasets/combinado/{train,valid}.txt + neg/<split>/  (caminhos já no formato do container: /datasets/...)
"""
import random
import shutil
import sys
from pathlib import Path

BASE = Path(sys.argv[1]).resolve()
SAIDA = BASE / "combinado"
NEGATIVOS = {"doorbell": 800, "parcel": 250, "pessoa_caixas": 140, "touch": 450}  # máx. de imagens de treino
POS = "correios_v2"
random.seed(42)


def no_container(p: Path) -> str:
    return "/datasets/" + p.relative_to(BASE).as_posix()


def main():
    if SAIDA.exists():
        shutil.rmtree(SAIDA)
    listas = {"train": [], "valid": []}

    for split in listas:
        listas[split] += [no_container(p) for p in sorted((BASE / POS / split / "images").glob("*.jpg"))]

    for nome, maximo in NEGATIVOS.items():
        for split, limite in (("train", maximo), ("valid", maximo // 5)):
            imgs = sorted((BASE / nome / split / "images").glob("*"))
            escolhidas = random.sample(imgs, min(limite, len(imgs)))
            destino = SAIDA / "neg" / split / "images"  # sem pasta labels -> YOLO trata como fundo
            destino.mkdir(parents=True, exist_ok=True)
            for p in escolhidas:
                novo = destino / f"{nome}_{p.name}"
                shutil.copyfile(p, novo)
                listas[split].append(no_container(novo))

    for split, linhas in listas.items():
        random.shuffle(linhas)
        (SAIDA / f"{split}.txt").write_text("\n".join(linhas) + "\n", encoding="utf-8")
        pos = sum(POS in l for l in linhas)
        print(f"{split}: {len(linhas)} imagens ({pos} com carteiro, {len(linhas) - pos} negativas)")


if __name__ == "__main__":
    main()
