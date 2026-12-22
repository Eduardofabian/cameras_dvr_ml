"""Widget do PC: servidor local (só 127.0.0.1) que junta CPU, RAM, GPU, programas, Docker, Frigate e o treino
num JSON e serve o painel (index.html). Abrir: ferramentas/widget/abrir_widget.ps1 (atalho "Monitor PC").
Requer: pip install psutil
"""
import csv
import ctypes
import json
import subprocess
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import psutil

PORTA = 8765
AQUI = Path(__file__).parent
RUNS = AQUI.parent.parent / "modelo" / "runs"
LENTO_MS, ESPERA_LENTO = 2, 30  # processo que demora mais que isso (ms) para responder só é relido a cada 30 s
SEM_JANELA = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# processo -> grupo (prefixo do nome, minúsculo). O resto vira "Outros".
GRUPOS = {
    "Docker / WSL": ("vmmem", "com.docker", "docker desktop", "wslservice", "wslhost", "wsl"),
    "VS Code": ("code",),
    "Chrome": ("chrome",),
    "Apps web (WebView2)": ("msedgewebview2",),  # antes de Edge: é o motor do WhatsApp e outros apps, não o navegador
    "Edge": ("msedge",),
    "CS2 / Steam": ("cs2", "steam"),
    "Discord": ("discord",),
    "Claude": ("claude",),
    "Spotify": ("spotify",),
    "Telegram": ("telegram",),
    "Serviços Windows": ("svchost",),
    "RAM compactada": ("memcompression", "memory compression"),
}

estado: dict = {}
_lentos: dict = {}  # pid -> (cpu, quando reler)
_lidos: set = set()
_trava = threading.Lock()


def grupo(nome: str) -> str:
    nome = nome.lower()
    return next((g for g, prefixos in GRUPOS.items() if nome.startswith(prefixos)), "Outros")


def rodar(*cmd: str) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=15, creationflags=SEM_JANELA).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def ram_privada() -> dict[int, int]:
    """{pid: bytes de RAM só daquele processo}. O rss do psutil inclui páginas compartilhadas, que se repetem em cada
    processo e inflavam a soma dos grupos. Uma única consulta ao Windows traz todos, inclusive os protegidos."""
    tam = ctypes.c_ulong(1 << 20)
    while True:
        buf = ctypes.create_string_buffer(tam.value)
        status = ctypes.windll.ntdll.NtQuerySystemInformation(5, buf, len(buf), ctypes.byref(tam)) & 0xFFFFFFFF
        if status != 0xC0000004:  # buffer pequeno: repete com folga
            break
        tam.value += 1 << 16
    if status:
        raise OSError(f"NtQuerySystemInformation: {status:#x}")
    # SYSTEM_PROCESS_INFORMATION (64 bits): próximo +0, WorkingSetPrivateSize +8, pid +80
    lido, pos = {}, 0
    while True:
        prox = int.from_bytes(buf[pos:pos + 4], "little")
        lido[int.from_bytes(buf[pos + 80:pos + 88], "little")] = int.from_bytes(buf[pos + 8:pos + 16], "little")
        if not prox:
            return lido
        pos += prox


def ler_cpu(proc) -> float:
    """CPU %. Nos processos protegidos (svchost, vmmem...) o Windows nega a consulta rápida e o psutil
    varre o sistema inteiro (~6 ms cada; eram ~200, 2,6 s de CPU por rodada). Esses ficam em cache por 30 s."""
    agora = time.monotonic()
    if proc.pid in _lentos and agora < _lentos[proc.pid][1]:
        return _lentos[proc.pid][0]
    primeira = proc.pid not in _lidos  # a 1ª leitura de CPU é sempre 0: não guardar
    _lidos.add(proc.pid)
    t0 = time.perf_counter()
    cpu = proc.cpu_percent(None)
    if not primeira and (time.perf_counter() - t0) * 1000 > LENTO_MS:
        _lentos[proc.pid] = (cpu, agora + ESPERA_LENTO)
    return cpu


def coletar_rapido(processos: dict):
    """CPU/RAM total e por programa (a cada 2 s). cpu_percent por processo precisa do objeto da rodada anterior."""
    nucleos = psutil.cpu_count()
    uso: dict[str, dict] = {}
    vivos = set()
    privada = ram_privada()
    for p in psutil.process_iter(["name"]):
        if p.pid == 0:  # "System Idle Process": o % dele é CPU livre, não uso
            continue
        vivos.add(p.pid)
        proc = processos.setdefault(p.pid, p)
        try:
            g = grupo(proc.info.get("name") or p.name())
            item = uso.setdefault(g, {"grupo": g, "cpu": 0.0, "ram": 0.0})
            item["ram"] += privada.get(p.pid, 0) / 2**30
            item["cpu"] += ler_cpu(proc) / nucleos
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    for pid in set(processos) - vivos:
        del processos[pid]
        _lentos.pop(pid, None)
        _lidos.discard(pid)

    ram = psutil.virtual_memory()
    bat = psutil.sensors_battery()
    with _trava:
        estado.update(
            hora=time.strftime("%H:%M:%S"),
            cpu=psutil.cpu_percent(None),
            nucleos=nucleos,
            ram={"usado": (ram.total - ram.available) / 2**30, "total": ram.total / 2**30, "pct": ram.percent},
            bateria=None if bat is None else {"pct": bat.percent, "tomada": bat.power_plugged},
            programas=sorted(uso.values(), key=lambda x: -x["ram"])[:9],
        )


def coletar_lento():
    """GPU, Docker, Frigate e treino (a cada 5 s; docker stats leva ~2 s)."""
    gpu = None
    linha = rodar("nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
                  "--format=csv,noheader,nounits").strip()
    if linha:
        nome, util, usada, total, temp = [x.strip() for x in linha.split(",")]
        gpu = {"nome": nome, "uso": float(util), "vram": float(usada), "vram_total": float(total), "temp": float(temp)}

    saida = rodar("docker", "stats", "--no-stream", "--format", "{{.Name}}|{{.CPUPerc}}|{{.MemUsage}}")
    containers = []
    for l in saida.splitlines():
        nome, cpu, mem = l.split("|")
        containers.append({"nome": nome, "cpu": cpu, "ram": mem.split(" / ")[0]})

    try:
        with urllib.request.urlopen("http://127.0.0.1:5000/api/stats", timeout=2) as r:
            f = json.load(r)["cameras"]["frente"]
        frigate = {"fps": f["camera_fps"], "deteccao_fps": f["detection_fps"], "ligada": f["detection_enabled"]}
    except Exception:  # noqa: BLE001
        frigate = None

    treino = None
    csvs = sorted(RUNS.glob("*/results.csv"), key=lambda p: p.stat().st_mtime)  # o treino mais recente
    if csvs and any(c["nome"].startswith("treino") for c in containers):
        with open(csvs[-1], encoding="utf-8") as fh:
            linhas = list(csv.DictReader(fh))
        args = (csvs[-1].parent / "args.yaml").read_text(encoding="utf-8")
        total = next((int(l.split(":")[1]) for l in args.splitlines() if l.startswith("epochs:")), 0)
        u = {k.strip(): v for k, v in linhas[-1].items()} if linhas else None
        treino = {"nome": csvs[-1].parent.name, "total": total, "epoca": int(float(u["epoch"])) if u else 0,
                  "mAP50": float(u["metrics/mAP50(B)"]) if u else 0, "precisao": float(u["metrics/precision(B)"]) if u else 0,
                  "recall": float(u["metrics/recall(B)"]) if u else 0}

    with _trava:
        estado.update(gpu=gpu, docker_ok=bool(saida) or rodar("docker", "info", "--format", "ok").strip() == "ok",
                      containers=containers, frigate=frigate, treino=treino)


def coletar_claude():
    """Uso do Claude Code hoje: soma o 'usage' das respostas nos transcripts locais (~/.claude/projects/*.jsonl).
    ponytail: relê os arquivos do dia a cada minuto; com transcripts enormes, guardar offset por arquivo."""
    hoje = time.strftime("%Y-%m-%d")
    inicio_dia = time.mktime(time.strptime(hoje, "%Y-%m-%d"))
    vistos, total = set(), {"entrada": 0, "saida": 0, "cache": 0, "respostas": 0}
    for arq in (Path.home() / ".claude" / "projects").glob("*/*.jsonl"):
        if arq.stat().st_mtime < inicio_dia:
            continue
        with open(arq, encoding="utf-8", errors="ignore") as fh:
            for linha in fh:
                if '"usage"' not in linha:
                    continue
                try:
                    reg = json.loads(linha)
                except ValueError:
                    continue
                msg = reg.get("message") or {}
                uso, mid = msg.get("usage"), msg.get("id")
                # timestamp vem em UTC; comparar só a data é bom o bastante (erro de ~3 h perto da meia-noite)
                if not uso or mid in vistos or not str(reg.get("timestamp", "")).startswith(hoje):
                    continue
                vistos.add(mid)
                total["entrada"] += uso.get("input_tokens", 0)
                total["saida"] += uso.get("output_tokens", 0)
                total["cache"] += uso.get("cache_read_input_tokens", 0) + uso.get("cache_creation_input_tokens", 0)
                total["respostas"] += 1
    with _trava:
        estado["claude"] = total


def iniciar_coleta():
    threading.Thread(target=laco, args=(coletar_rapido, 2, {}), daemon=True).start()
    threading.Thread(target=laco, args=(coletar_lento, 5), daemon=True).start()
    threading.Thread(target=laco, args=(coletar_claude, 60), daemon=True).start()


def laco(funcao, intervalo, *args):
    while True:
        try:
            funcao(*args)
        except Exception as e:  # noqa: BLE001
            print("erro na coleta:", e)
        time.sleep(intervalo)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/api"):
            with _trava:
                corpo, tipo = json.dumps(estado).encode(), "application/json"
        else:
            corpo, tipo = (AQUI / "index.html").read_bytes(), "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(corpo)

    def log_message(self, *_):  # silencioso
        pass


if __name__ == "__main__":
    iniciar_coleta()
    ThreadingHTTPServer(("127.0.0.1", PORTA), Handler).serve_forever()
