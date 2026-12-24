#!/usr/bin/env python3
"""Conecta YouTube Analytics con el tracker. Se ejecuta una vez por canal, en tu ordenador.

Uso: python3 autorizar.py [cliente.json] [CLAVE]
Sin argumentos usa el client_secret*.json más reciente de Descargas y el canal PAPEL.
Abre Google para que elijas el canal, comprueba que es el correcto y copia el secreto al portapapeles.
"""
import glob, http.server, json, os, secrets, subprocess, sys, urllib.error, urllib.parse, urllib.request, webbrowser

CANALES = {"PAPEL": ("UC93QddflrejE3SH_NhsWCZA", "Nada Más Que Papel")}
PERMISO = "https://www.googleapis.com/auth/yt-analytics.readonly"

if len(sys.argv) > 1:
    archivo = sys.argv[1]
else:
    archivos = glob.glob(os.path.expanduser("~/Downloads/client_secret*.json"))
    if not archivos:
        sys.exit("No encuentro el archivo client_secret….json en Descargas. Descárgalo de Google y repite.")
    archivo = max(archivos, key=os.path.getmtime)
clave = sys.argv[2] if len(sys.argv) > 2 else "PAPEL"
canal, nombre = CANALES[clave]
with open(archivo) as f:
    cliente = json.load(f).get("installed")
if not cliente:
    sys.exit("Ese archivo no es de una «App de escritorio» (Desktop app). Crea el cliente con ese tipo y repite.")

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


def pedir(url, token):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"Authorization": "Bearer " + token})) as r:
        return json.load(r)


def comprobar(url, token, api):
    try:
        pedir(url, token)
    except urllib.error.HTTPError as e:
        texto = e.read().decode(errors="replace")
        if "SERVICE_DISABLED" in texto or "accessNotConfigured" in texto:
            sys.exit(f"Falta activar {api} en el mismo proyecto de Google. Actívala, espera un par de minutos y repite.")
        if e.code == 403:
            sys.exit(f"Ese permiso no es del canal {nombre}. Repite y elige ese canal en la ventana de Google.")
        sys.exit(f"{api} ha respondido con el error {e.code}. Repite en unos minutos.")


servidor = http.server.HTTPServer(("127.0.0.1", 0), Recibir)
vuelta = f"http://127.0.0.1:{servidor.server_port}"
webbrowser.open("https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
    "client_id": cliente["client_id"], "redirect_uri": vuelta, "response_type": "code", "scope": PERMISO,
    "access_type": "offline", "prompt": "select_account consent", "state": estado}))
print(f"Se ha abierto Google. Elige el canal {nombre} y acepta…")
while not respuesta:
    servidor.handle_request()
if "code" not in respuesta:
    sys.exit("Google no ha dado permiso: " + respuesta.get("error", "sin motivo"))

cuerpo = urllib.parse.urlencode({
    "code": respuesta["code"], "client_id": cliente["client_id"], "client_secret": cliente["client_secret"],
    "redirect_uri": vuelta, "grant_type": "authorization_code"}).encode()
with urllib.request.urlopen("https://oauth2.googleapis.com/token", cuerpo) as r:
    token = json.load(r)

comprobar("https://youtubeanalytics.googleapis.com/v2/reports?" + urllib.parse.urlencode({
    "ids": "channel==" + canal, "startDate": "2026-12-01", "endDate": "2026-12-31", "metrics": "views"}),
    token["access_token"], "YouTube Analytics API")
comprobar("https://youtubereporting.googleapis.com/v1/jobs", token["access_token"], "YouTube Reporting API")

secreto = json.dumps({"client_id": cliente["client_id"], "client_secret": cliente["client_secret"],
                      "refresh_token": token["refresh_token"]})
try:
    subprocess.run(["pbcopy"], input=secreto.encode(), check=True)
    print(f"Todo correcto. El secreto está copiado: pégalo en GitHub como YT_ANALYTICS_{clave}.")
except (OSError, subprocess.CalledProcessError):
    print(f"Todo correcto. Guarda esto en GitHub como YT_ANALYTICS_{clave} y no lo compartas:\n{secreto}")
