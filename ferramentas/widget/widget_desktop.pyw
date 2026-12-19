"""Widget fixo na área de trabalho (estilo os gadgets antigos do Windows): sem borda, sem barra de título,
abre sozinho no login (atalho na pasta Inicializar). Arraste para mover (a posição fica salva).
Clique direito: sempre no topo / abrir painel no navegador / fechar.
Usa a mesma coleta do servidor.py e também sobe o painel web em http://127.0.0.1:8765.
"""
import json
import threading
import tkinter as tk
import webbrowser
from http.server import ThreadingHTTPServer
from pathlib import Path

import servidor as S

POSICAO = Path.home() / ".monitor_pc_widget.json"
LARGURA = 290
FUNDO, CARTAO, TEXTO, FRACO = "#0f1115", "#171a21", "#e6e8ee", "#8a90a0"
OK, ALERTA, PERIGO, AZUL, ROXO = "#3ecf8e", "#f5b84b", "#f2555a", "#7aa2ff", "#c08bff"
FONTE, NEGRITO, PEQUENA = ("Segoe UI", 9), ("Segoe UI Semibold", 9), ("Segoe UI", 8)


def cor(p):
    return PERIGO if p >= 90 else ALERTA if p >= 70 else OK


class Widget:
    def __init__(self):
        self.raiz = tk.Tk()
        self.raiz.overrideredirect(True)          # sem borda/título e fora da barra de tarefas
        self.raiz.attributes("-alpha", 0.97)
        self.raiz.configure(bg=FUNDO)
        x, y = self._posicao_salva()
        self.raiz.geometry(f"{LARGURA}x10+{x}+{y}")
        self.canvas = tk.Canvas(self.raiz, width=LARGURA, bg=FUNDO, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.topo = tk.BooleanVar(value=False)
        menu = tk.Menu(self.raiz, tearoff=0)
        menu.add_checkbutton(label="Sempre no topo", variable=self.topo,
                             command=lambda: self.raiz.attributes("-topmost", self.topo.get()))
        menu.add_command(label="Abrir painel no navegador", command=lambda: webbrowser.open(f"http://127.0.0.1:{S.PORTA}"))
        menu.add_separator()
        menu.add_command(label="Fechar widget", command=self.raiz.destroy)
        self.canvas.bind("<Button-3>", lambda e: menu.tk_popup(e.x_root, e.y_root))
        self.canvas.bind("<Button-1>", self._inicio_arrasto)
        self.canvas.bind("<B1-Motion>", self._arrastar)
        self.canvas.bind("<ButtonRelease-1>", lambda e: self._salvar_posicao())

    # ---- mover e lembrar posição
    def _posicao_salva(self):
        try:
            p = json.loads(POSICAO.read_text())
            return p["x"], p["y"]
        except (OSError, ValueError, KeyError):
            return self.raiz.winfo_screenwidth() - LARGURA - 20, 20

    def _salvar_posicao(self):
        POSICAO.write_text(json.dumps({"x": self.raiz.winfo_x(), "y": self.raiz.winfo_y()}))

    def _inicio_arrasto(self, e):
        self._dx, self._dy = e.x, e.y

    def _arrastar(self, e):
        self.raiz.geometry(f"+{e.x_root - self._dx}+{e.y_root - self._dy}")

    # ---- desenho
    def _barra(self, y, rotulo, pct, texto, detalhe=""):
        c = self.canvas
        c.create_text(12, y, text=rotulo, anchor="w", fill=TEXTO, font=NEGRITO)
        c.create_rectangle(56, y - 3, 222, y + 3, fill="#262a33", width=0)
        c.create_rectangle(56, y - 3, 56 + 166 * min(max(pct, 0), 100) / 100, y + 3, fill=cor(pct), width=0)
        c.create_text(LARGURA - 12, y, text=texto, anchor="e", fill=TEXTO, font=FONTE)
        if detalhe:
            c.create_text(56, y + 13, text=detalhe, anchor="w", fill=FRACO, font=PEQUENA)
            return y + 32
        return y + 22

    def _titulo(self, y, texto, direita=""):
        self.canvas.create_text(12, y, text=texto.upper(), anchor="w", fill=FRACO, font=("Segoe UI Semibold", 7))
        if direita:
            self.canvas.create_text(LARGURA - 12, y, text=direita, anchor="e", fill=FRACO, font=PEQUENA)
        return y + 18

    def _linha(self, y, esq, dir_, cor_dir=FRACO):
        self.canvas.create_text(12, y, text=esq, anchor="w", fill=TEXTO, font=FONTE)
        self.canvas.create_text(LARGURA - 12, y, text=dir_, anchor="e", fill=cor_dir, font=FONTE)
        return y + 17

    def desenhar(self):
        with S._trava:
            e = dict(S.estado)
        c = self.canvas
        c.delete("all")
        y = 16
        energia = ""
        if e.get("bateria"):
            b = e["bateria"]
            energia = f"{'tomada' if b['tomada'] else 'BATERIA'} {b['pct']:.0f}%"
        c.create_text(12, y, text="Monitor PC", anchor="w", fill=TEXTO, font=("Segoe UI Semibold", 10))
        c.create_text(LARGURA - 12, y, text=f"{energia}  {e.get('hora', '...')}", anchor="e", fill=FRACO, font=PEQUENA)
        y += 24

        if e.get("ram"):
            y = self._barra(y, "CPU", e["cpu"], f"{e['cpu']:.0f}%")
            y = self._barra(y, "RAM", e["ram"]["pct"], f"{e['ram']['pct']:.0f}%", f"{e['ram']['usado']:.1f} de {e['ram']['total']:.1f} GB")
        g = e.get("gpu")
        if g:
            v = g["vram"] / g["vram_total"] * 100
            y = self._barra(y, "GPU", g["uso"], f"{g['uso']:.0f}%")
            y = self._barra(y, "VRAM", v, f"{v:.0f}%", f"{g['vram'] / 1024:.1f} de {g['vram_total'] / 1024:.1f} GB")
            y = self._barra(y, "Temp", g["temp"], f"{g['temp']:.0f}°C", "quente: GPU reduzindo velocidade, levante o notebook" if g["temp"] >= 85 else "")

        y += 4
        y = self._titulo(y, "Programas", "CPU      RAM")
        for p in (e.get("programas") or [])[:6]:
            y = self._linha(y, p["grupo"], f"{p['cpu']:4.0f}%   {p['ram']:4.1f} GB")

        y += 4
        f = e.get("frigate")
        y = self._titulo(y, "Portão / Docker",
                         "fora do ar" if not f else f"{f['fps']} fps · detecção {'ligada' if f['ligada'] else 'desligada'}")
        if e.get("docker_ok") is False:
            y = self._linha(y, "Docker parado!", "", PERIGO)
        for k in e.get("containers") or []:
            y = self._linha(y, k["nome"], f"{k['cpu']}   {k['ram']}")

        t = e.get("treino")
        if t and t["total"]:
            y += 4
            y = self._titulo(y, f"Treino {t['nome']}", f"época {t['epoca']}/{t['total']}")
            c.create_rectangle(12, y - 3, LARGURA - 12, y + 3, fill="#262a33", width=0)
            c.create_rectangle(12, y - 3, 12 + (LARGURA - 24) * t["epoca"] / t["total"], y + 3, fill=ROXO, width=0)
            y += 14
            y = self._linha(y, f"mAP50 {t['mAP50']:.1%}", f"P {t['precisao']:.0%} · R {t['recall']:.0%}")

        cl = e.get("claude")
        if cl:
            y += 4
            y = self._titulo(y, "Claude Code hoje", f"{cl['respostas']} respostas")
            y = self._linha(y, f"saída {cl['saida'] / 1000:.0f} mil tokens", f"cache {cl['cache'] / 1e6:.1f} mi")

        y += 6
        c.create_rectangle(0, 0, LARGURA - 1, y - 1, outline="#262a33")
        self.raiz.geometry(f"{LARGURA}x{y}")
        self.raiz.after(2000, self.desenhar)

    def rodar(self):
        self.desenhar()
        self.raiz.mainloop()


if __name__ == "__main__":
    S.iniciar_coleta()
    try:  # painel web também, se ninguém estiver usando a porta
        servidor_web = ThreadingHTTPServer(("127.0.0.1", S.PORTA), S.Handler)
        threading.Thread(target=servidor_web.serve_forever, daemon=True).start()
    except OSError:
        pass
    Widget().rodar()
