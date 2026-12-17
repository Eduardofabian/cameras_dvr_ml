"""Testa o bot do Telegram.

    python ferramentas/02_testar_telegram.py --descobrir-chat   # mande "oi" pro bot antes
    python ferramentas/02_testar_telegram.py                    # manda mensagem de teste

Requer: pip install requests
"""
import argparse

import requests

from _env import carregar_env


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--descobrir-chat", action="store_true")
    a = p.parse_args()
    env = carregar_env()
    token = env.get("TELEGRAM_TOKEN")
    if not token:
        raise SystemExit("TELEGRAM_TOKEN vazio no .env (crie o bot com @BotFather -> /newbot)")
    base = f"https://api.telegram.org/bot{token}"

    if a.descobrir_chat:
        updates = requests.get(f"{base}/getUpdates", timeout=10).json().get("result", [])
        chats = {u["message"]["chat"]["id"]: u["message"]["chat"].get("first_name") for u in updates if "message" in u}
        if not chats:
            print("Nenhuma mensagem. Mande 'oi' pro seu bot no Telegram e rode de novo.")
        for cid, nome in chats.items():
            print(f"TELEGRAM_CHAT_ID={cid}   ({nome})")
        return

    r = requests.post(
        f"{base}/sendMessage",
        data={"chat_id": env.get("TELEGRAM_CHAT_ID"), "text": "✅ Teste do notificador do portão"},
        timeout=10,
    )
    print("OK, chegou?" if r.ok else f"Falhou {r.status_code}: {r.text}")


if __name__ == "__main__":
    main()
