"""Baixa fotos de categorias do Wikimedia Commons (licenças livres), devagar (1 pedido/s, regra do Wikimedia).
Grava creditos.csv (arquivo, autor, licença, página) para atribuição.

Uso: python modelo/coletar_commons.py <pasta_saida> "Category:X" ["Category:Y" ...] [--profundidade 2] [--listar]
"""
import argparse
import csv
import re
import time
from pathlib import Path

import requests

API = "https://commons.wikimedia.org/w/api.php"
S = requests.Session()
S.headers["User-Agent"] = "dataset-collector/1.0 (personal, non-commercial research)"
LICENCAS_OK = re.compile(r"^(cc0|cc[- ]by(-sa)?([- ][\d.]+)?|public domain|pd\b|attribution)", re.I)


def pedir(params, tentativas=5):
    for i in range(tentativas):
        time.sleep(1.0)
        r = S.get(API, params={**params, "format": "json"}, timeout=30)
        if r.status_code == 429 or "too many requests" in r.text[:300].lower():
            time.sleep(30 * (i + 1))
            continue
        r.raise_for_status()
        return r.json()
    raise RuntimeError("Wikimedia segue limitando; tente mais tarde")


def membros(cat, tipo):
    out, cont = [], {}
    while True:
        j = pedir({"action": "query", "list": "categorymembers", "cmtitle": cat, "cmtype": tipo, "cmlimit": 500, **cont})
        out += [m["title"] for m in j["query"]["categorymembers"]]
        if "continue" not in j:
            return out
        cont = j["continue"]


def arquivos_recursivo(cat, prof, vistos):
    if cat in vistos:
        return []
    vistos.add(cat)
    fs = [f for f in membros(cat, "file") if f.lower().endswith((".jpg", ".jpeg", ".png"))]
    if prof > 0:
        for sub in membros(cat, "subcat"):
            fs += arquivos_recursivo(sub, prof - 1, vistos)
    return fs


def info(titulos):
    j = pedir({"action": "query", "prop": "imageinfo", "titles": "|".join(titulos), "iiprop": "url|extmetadata",
               "iiurlwidth": 1280})
    for p in j["query"]["pages"].values():
        ii = (p.get("imageinfo") or [{}])[0]
        meta = ii.get("extmetadata", {})
        yield {"titulo": p["title"], "url": ii.get("thumburl") or ii.get("url"), "pagina": ii.get("descriptionurl"),
               "licenca": meta.get("LicenseShortName", {}).get("value", ""),
               "autor": re.sub("<[^>]+>", "", meta.get("Artist", {}).get("value", "")).strip()}


def main():
    a = argparse.ArgumentParser()
    a.add_argument("saida")
    a.add_argument("categorias", nargs="+")
    a.add_argument("--profundidade", type=int, default=2)
    a.add_argument("--listar", action="store_true")
    args = a.parse_args()

    vistos, titulos = set(), []
    for c in args.categorias:
        fs = arquivos_recursivo(c, args.profundidade, vistos)
        print(f"{c}: {len(fs)} imagens")
        titulos += fs
    titulos = list(dict.fromkeys(titulos))
    print(f"total sem repetição: {len(titulos)}")
    if args.listar:
        return

    saida = Path(args.saida)
    saida.mkdir(parents=True, exist_ok=True)
    creditos = saida / "creditos.csv"
    ja = {r["arquivo"] for r in csv.DictReader(open(creditos, encoding="utf-8"))} if creditos.exists() else set()
    with open(creditos, "a", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, ["arquivo", "autor", "licenca", "pagina"])
        if not ja:
            w.writeheader()
        baixadas = recusadas = 0
        for i in range(0, len(titulos), 40):
            for m in info(titulos[i:i + 40]):
                nome = re.sub(r"[^\w.-]", "_", m["titulo"].split(":", 1)[1])[:120]
                nome = Path(nome).stem + ".jpg"
                if nome in ja or not m["url"]:
                    continue
                if not LICENCAS_OK.match(m["licenca"]):
                    recusadas += 1
                    continue
                time.sleep(1.0)
                r = S.get(m["url"], timeout=60)
                if r.status_code != 200:
                    continue
                (saida / nome).write_bytes(r.content)
                w.writerow({"arquivo": nome, "autor": m["autor"][:200], "licenca": m["licenca"], "pagina": m["pagina"]})
                fh.flush()
                baixadas += 1
        print(f"baixadas {baixadas}, recusadas por licença {recusadas}")


if __name__ == "__main__":
    main()
