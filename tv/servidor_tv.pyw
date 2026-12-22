"""Entrega o vídeo da câmera da frente SÓ para a TV da sala.

O firewall do Windows está desligado e o Docker esconde o IP de quem acessa, então a conferência do IP
precisa ser feita aqui, fora do contêiner.
"""
import re
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

IP_PC = "192.168.0.114"   # Wi-Fi do PC, a mesma rede da TV
IP_TV = "192.168.0.108"
PORTA = 8090
ORIGEM = "http://127.0.0.1:8091"
CAMINHO = re.compile(r"/frente(_\d+\.ts|\.m3u8)")


def permitido(ip: str, caminho: str) -> bool:
    return ip == IP_TV and CAMINHO.fullmatch(caminho) is not None


class Video(BaseHTTPRequestHandler):
    timeout = 15

    def do_GET(self):
        if not permitido(self.client_address[0], self.path):
            self.send_error(403)
            return
        try:
            with urllib.request.urlopen(ORIGEM + self.path, timeout=5) as r:
                corpo = r.read()
        except OSError:
            self.send_error(503)
            return
        lista = self.path.endswith(".m3u8")
        self.send_response(200)
        self.send_header("Content-Type", "application/vnd.apple.mpegurl" if lista else "video/mp2t")
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-cache" if lista else "max-age=10")
        self.end_headers()
        self.wfile.write(corpo)

    def log_message(self, *_):   # .pyw não tem console: escrever nele derrubaria a resposta
        pass


if __name__ == "__main__":
    assert permitido(IP_TV, "/frente.m3u8") and permitido(IP_TV, "/frente_00012.ts")
    assert not permitido("192.168.0.50", "/frente.m3u8")
    assert not permitido(IP_TV, "/../.env") and not permitido(IP_TV, "/frente.m3u8/../x")
    while True:
        try:
            ThreadingHTTPServer((IP_PC, PORTA), Video).serve_forever()
        except OSError:   # Wi-Fi ainda não conectou (login do Windows): tenta de novo
            time.sleep(15)
