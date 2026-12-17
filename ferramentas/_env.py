"""Lê o .env da raiz do projeto sem depender de python-dotenv."""
import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def carregar_env(caminho: Path = RAIZ / ".env") -> dict[str, str]:
    if not caminho.exists():
        raise SystemExit(f"Não achei {caminho}. Rode: copy .env.example .env  e preencha.")
    valores = {}
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, valor = linha.split("=", 1)
        valores[chave.strip()] = valor.split(" #")[0].strip()
    os.environ.update(valores)
    return valores


def url_rtsp(env: dict[str, str], subtype: int = 1, canal: str | None = None) -> str:
    return (
        f"rtsp://{env['FRIGATE_RTSP_USER']}:{env['FRIGATE_RTSP_PASSWORD']}@{env['FRIGATE_DVR_IP']}:554"
        f"/cam/realmonitor?channel={canal or env.get('FRIGATE_CANAL', '1')}&subtype={subtype}"
    )
