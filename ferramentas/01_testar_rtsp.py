"""Testa se o PC enxerga o stream RTSP do DVR Intelbras e salva um frame por canal.

Uso (na raiz do projeto, com .env preenchido):
    python ferramentas/01_testar_rtsp.py                 # canal do .env
    python ferramentas/01_testar_rtsp.py --canais 1-4    # varre canais pra achar a câmera do portão
    python ferramentas/01_testar_rtsp.py --subtype 0     # stream principal

Requer: pip install opencv-python
Saída: ferramentas/saida/canal_N.jpg  (abra e veja qual canal mostra o portão)
"""
import argparse
import os
import time
from pathlib import Path

os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")
import cv2  # noqa: E402

from _env import carregar_env, url_rtsp  # noqa: E402

SAIDA = Path(__file__).parent / "saida"


def testar(env, canal: str, subtype: int) -> bool:
    url = url_rtsp(env, subtype, canal)
    seguro = url.replace(env["FRIGATE_RTSP_PASSWORD"], "****")
    print(f"\n[canal {canal}] {seguro}")
    t0 = time.time()
    cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
    ok, frame = cap.read()
    cap.release()
    if not ok or frame is None:
        print(f"  FALHOU ({time.time() - t0:.1f}s)")
        return False
    SAIDA.mkdir(exist_ok=True)
    destino = SAIDA / f"canal_{canal}_sub{subtype}.jpg"
    cv2.imwrite(str(destino), frame)
    h, w = frame.shape[:2]
    print(f"  OK  {w}x{h}  ({time.time() - t0:.1f}s)  -> {destino}")
    return True


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--canais", help="ex: 1-4 ou 1,3")
    p.add_argument("--subtype", type=int, default=1)
    a = p.parse_args()
    env = carregar_env()

    if a.canais and "-" in a.canais:
        ini, fim = a.canais.split("-")
        canais = [str(c) for c in range(int(ini), int(fim) + 1)]
    elif a.canais:
        canais = a.canais.split(",")
    else:
        canais = [env.get("FRIGATE_CANAL", "1")]

    # ponytail: para na 1ª falha. Senha errada em N canais = N logins falhos = conta do NVR travada ~30 min.
    # Se um canal específico estiver offline, rode de novo pulando ele (ex: --canais 2,3,4).
    resultados = {}
    for c in canais:
        resultados[c] = testar(env, c, a.subtype)
        if not resultados[c]:
            print("  Parando a varredura para não travar a conta do NVR. Confira usuário/senha antes de repetir.")
            break
    print("\nResumo:", {c: "OK" if r else "falhou" for c, r in resultados.items()})
    if not any(resultados.values()):
        print(
            "\nNada funcionou. Verifique: IP do DVR (ping), usuário/senha, RTSP habilitado no DVR\n"
            "(menu Rede > Conexão/RTSP, porta 554) e caracteres especiais na senha (URL-encode)."
        )


if __name__ == "__main__":
    main()
