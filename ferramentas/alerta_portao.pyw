"""Alerta no PC: pessoa parada no portão por ~10 s.

Escuta frigate/portao/person (quantas pessoas estão na zona portao) no MQTT local.
O Frigate só conta a pessoa na zona depois de loitering_time (3 s), então
3 s + ESPERA (7 s) = ~10 s parada. Mostra janela por cima de tudo, com foto e bipe.

Rodar:  pythonw ferramentas/alerta_portao.pyw        (teste: python ... --teste)
Precisa: pip install paho-mqtt ; mosquitto publicado em 127.0.0.1:1883
"""
import sys, time, urllib.request, webbrowser, winsound
import tkinter as tk
import paho.mqtt.client as mqtt

ESPERA = 7  # s depois de o Frigate contar a pessoa na zona
AO_VIVO = "http://localhost:5000/api/frente?bbox=1&zones=1&fps=5"
FOTO = "http://localhost:5000/api/frente/latest.png?bbox=1&h=300"

estado = {"desde": None, "alertado": False}


def ao_receber(c, u, msg):
    try:
        n = int(msg.payload)
    except ValueError:
        return
    if n > 0 and estado["desde"] is None:
        estado["desde"] = time.time()
    elif n == 0:
        estado.update(desde=None, alertado=False)


def alertar(raiz):
    win = tk.Toplevel(raiz, bg="#b00020")
    win.title("Portão")
    win.attributes("-topmost", True)
    tk.Label(win, text="🚶 Pessoa parada no portão", fg="white", bg="#b00020",
             font=("Segoe UI", 16, "bold")).pack(padx=16, pady=(12, 4))
    tk.Label(win, text=time.strftime("%H:%M:%S"), fg="white", bg="#b00020").pack()
    try:
        img = tk.PhotoImage(data=urllib.request.urlopen(FOTO, timeout=3).read())
        rot = tk.Label(win, image=img, bg="#b00020"); rot.image = img; rot.pack(padx=12, pady=8)
    except Exception:
        pass  # sem foto, o aviso ainda serve
    botoes = tk.Frame(win, bg="#b00020"); botoes.pack(pady=(0, 12))
    tk.Button(botoes, text="Abrir ao vivo", command=lambda: (webbrowser.open(AO_VIVO), win.destroy())).pack(side="left", padx=6)
    tk.Button(botoes, text="OK", width=8, command=win.destroy).pack(side="left", padx=6)
    win.after(120_000, win.destroy)
    for f in (880, 1175, 880):
        winsound.Beep(f, 180)


def checar(raiz):
    d = estado["desde"]
    if d and not estado["alertado"] and time.time() - d >= ESPERA:
        estado["alertado"] = True
        alertar(raiz)
    raiz.after(500, checar, raiz)


def main():
    raiz = tk.Tk(); raiz.withdraw()
    if "--teste" in sys.argv:
        alertar(raiz); raiz.after(15_000, raiz.destroy); raiz.mainloop(); return
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    c.on_message = ao_receber
    c.on_connect = lambda c, u, f, rc, p: c.subscribe("frigate/portao/person")
    c.connect_async("127.0.0.1")  # reconecta sozinho se o Docker reiniciar
    c.loop_start()
    checar(raiz)
    raiz.mainloop()


if __name__ == "__main__":
    main()
