#!/usr/bin/env python3
"""Da permiso de lectura a las horas de reproducción de un canal. Se ejecuta una vez por canal, en tu ordenador.

Uso: python3 autorizar.py cliente.json
cliente.json es el archivo del cliente OAuth "App de escritorio" descargado de Google Cloud.
En la ventana de Google hay que elegir el canal. El resultado se copia al portapapeles (Mac), no se muestra.
"""
import http.server, json, secrets, subprocess, sys, urllib.parse, urllib.request, webbrowser

PERMISO = "https://www.googleapis.com/auth/yt-analytics.readonly"

if len(sys.argv) != 2:
    sys.exit(__doc__)
with open(sys.argv[1]) as f:
    cliente = json.load(f)["installed"]

estado, respuesta = secrets.token_urlsafe(24), {}


class Recibir(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query))
        if q.get("state") == estado:
            respuesta.update(q)
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write("Listo. Vuelve al Terminal.".encode())

    def log_message(self, *_):
        pass


servidor = http.server.HTTPServer(("127.0.0.1", 0), Recibir)
vuelta = f"http://127.0.0.1:{servidor.server_port}"
webbrowser.open("https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
    "client_id": cliente["client_id"], "redirect_uri": vuelta, "response_type": "code", "scope": PERMISO,
    "access_type": "offline", "prompt": "consent", "state": estado}))
print("Acepta en la ventana del navegador…")
while not respuesta:
    servidor.handle_request()
if "code" not in respuesta:
    sys.exit("Google no ha dado permiso: " + respuesta.get("error", "sin motivo"))

cuerpo = urllib.parse.urlencode({
    "code": respuesta["code"], "client_id": cliente["client_id"], "client_secret": cliente["client_secret"],
    "redirect_uri": vuelta, "grant_type": "authorization_code"}).encode()
with urllib.request.urlopen("https://oauth2.googleapis.com/token", cuerpo) as r:
    token = json.load(r)["refresh_token"]
try:
    subprocess.run(["pbcopy"], input=token.encode(), check=True)
    print("Copiado al portapapeles. Pégalo en GitHub como secreto YT_REFRESH_TOKEN_PAPEL.")
except (OSError, subprocess.CalledProcessError):
    print("Guárdalo en GitHub como secreto YT_REFRESH_TOKEN_PAPEL y no lo compartas:\n" + token)
