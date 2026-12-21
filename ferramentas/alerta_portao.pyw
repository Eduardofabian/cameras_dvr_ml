"""Alerta no PC: janela por cima de tudo, com foto e bipe, quando tem alguém no portão.

Quem decide é o notificador (o mesmo aviso e a mesma foto do Telegram): ele publica em portao/alerta no MQTT local.
Antes esta janela tinha regra própria (contagem da zona) e mostrava foto vazia de quem já tinha saído.

Rodar:  pythonw ferramentas/alerta_portao.pyw        (teste: python ... --teste)
Precisa: pip install paho-mqtt ; mosquitto publicado em 127.0.0.1:1883
"""
import json, queue, sys, webbrowser, winsound
import tkinter as tk
import paho.mqtt.client as mqtt

AO_VIVO = "http://localhost:5000/api/frente?bbox=1&zones=1&fps=5&height=960"

avisos = queue.Queue()  # o MQTT roda em outra thread; o tkinter só pode ser mexido na principal


def ao_receber(c, u, msg):
    try:
        avisos.put(json.loads(msg.payload))
    except ValueError:
        pass


def alertar(raiz, aviso):
    titulo, _, hora = aviso["texto"].partition("\n")
    win = tk.Toplevel(raiz, bg="#b00020")
    win.title("Portão")
    win.attributes("-topmost", True)
    tk.Label(win, text=titulo, fg="white", bg="#b00020",
             font=("Segoe UI", 16, "bold")).pack(padx=16, pady=(12, 4))
    tk.Label(win, text=hora, fg="white", bg="#b00020").pack()
    try:
        img = tk.PhotoImage(data=aviso["foto"])
        rot = tk.Label(win, image=img, bg="#b00020"); rot.image = img; rot.pack(padx=12, pady=8)
    except Exception:
        pass  # sem foto, o aviso ainda serve
    botoes = tk.Frame(win, bg="#b00020"); botoes.pack(pady=(0, 12))
    tk.Button(botoes, text="Abrir ao vivo", command=lambda: (webbrowser.open(AO_VIVO), win.destroy())).pack(side="left", padx=6)
    tk.Button(botoes, text="OK", width=8, command=win.destroy).pack(side="left", padx=6)
    win.after(120_000, win.destroy)
    win.update()  # desenha antes do bipe, que trava a janela por meio segundo
    for f in (880, 1175, 880):
        winsound.Beep(f, 180)


def checar(raiz):
    while not avisos.empty():
        alertar(raiz, avisos.get())
    raiz.after(200, checar, raiz)


def main():
    raiz = tk.Tk(); raiz.withdraw()
    if "--teste" in sys.argv:
        alertar(raiz, {"texto": "TESTE do aviso\nsem foto"}); raiz.after(15_000, raiz.destroy); raiz.mainloop(); return
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    c.on_message = ao_receber
    c.on_connect = lambda c, u, f, rc, p: c.subscribe("portao/alerta")
    c.connect_async("127.0.0.1")  # reconecta sozinho se o Docker reiniciar
    c.loop_start()
    checar(raiz)
    raiz.mainloop()


if __name__ == "__main__":
    main()
