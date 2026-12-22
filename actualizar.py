#!/usr/bin/env python3
"""Lee las cifras de YouTube y las guarda cifradas en datos.enc.json.

Variables de entorno (secretos del repositorio):
  TRACKER_PASSWORD         contraseña de la página (mínimo 12 caracteres)
  YT_API_KEY               clave de YouTube Data API v3
  YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN_<CLAVE>
                           opcionales: horas de reproducción (YouTube Analytics)
  TRACKER_AJUSTES          opcional: JSON con los objetivos y tareas iniciales
"""
import base64, datetime as dt, json, os, re, sys, urllib.error, urllib.parse, urllib.request
from zoneinfo import ZoneInfo

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

SALIDA = "datos.enc.json"
ITERACIONES = 600_000
SHORT_MAX_S = 180
DATA = "https://www.googleapis.com/youtube/v3/"
ANALYTICS = "https://youtubeanalytics.googleapis.com/v2/reports"


def clave_aes(password, sal, iteraciones):
    return PBKDF2HMAC(hashes.SHA256(), 32, sal, iteraciones).derive(password.encode())


def cifrar(datos, password):
    sal, iv = os.urandom(16), os.urandom(12)
    texto = json.dumps(datos, ensure_ascii=False, separators=(",", ":")).encode()
    cifrado = AESGCM(clave_aes(password, sal, ITERACIONES)).encrypt(iv, texto, None)
    b64 = lambda b: base64.b64encode(b).decode()
    return {"v": 1, "iter": ITERACIONES, "sal": b64(sal), "iv": b64(iv), "datos": b64(cifrado)}


def descifrar(sobre, password):
    b = lambda k: base64.b64decode(sobre[k])
    return json.loads(AESGCM(clave_aes(password, b("sal"), sobre["iter"])).decrypt(b("iv"), b("datos"), None))


def pedir(url, params=None, cabeceras=None, cuerpo=None):
    if params:
        url += "?" + urllib.parse.urlencode(params)
    datos = urllib.parse.urlencode(cuerpo).encode() if cuerpo else None
    try:
        with urllib.request.urlopen(urllib.request.Request(url, datos, cabeceras or {}), timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        # La URL lleva la clave: nunca se escribe en el registro, que es público.
        detalle = e.read().decode(errors="replace")
        try:
            err = json.loads(detalle)["error"]
            detalle = err["message"] if isinstance(err, dict) else err
        except (ValueError, KeyError, TypeError):
            detalle = ""
        raise RuntimeError(f"HTTP {e.code} en {urllib.parse.urlsplit(url).path}: {detalle[:200]}") from None


def data_api(recurso, **params):
    # La clave está restringida a la web del tracker, así que hay que decir de dónde viene la petición.
    web = os.environ.get("TRACKER_WEB")
    return pedir(DATA + recurso, {**params, "key": os.environ["YT_API_KEY"]}, {"Referer": web} if web else None)


def segundos(iso):
    d, h, m, s = (int(x or 0) for x in re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", iso).groups())
    return d * 86400 + h * 3600 + m * 60 + s


def videos_publicos(lista_subidas):
    ids, pagina = [], None
    while True:
        extra = {"pageToken": pagina} if pagina else {}
        r = data_api("playlistItems", part="contentDetails", playlistId=lista_subidas, maxResults=50, **extra)
        ids += [i["contentDetails"]["videoId"] for i in r["items"]]
        pagina = r.get("nextPageToken")
        if not pagina:
            break
    videos = []
    for i in range(0, len(ids), 50):
        r = data_api("videos", part="snippet,contentDetails,statistics,status", id=",".join(ids[i:i + 50]))
        for v in r["items"]:
            if v["status"]["privacyStatus"] != "public" or "duration" not in v["contentDetails"]:
                continue
            videos.append({"id": v["id"], "fecha": v["snippet"]["publishedAt"],
                           "short": segundos(v["contentDetails"]["duration"]) <= SHORT_MAX_S,
                           "vistas": int(v["statistics"].get("viewCount", 0))})
    return videos


def analitica(refresh, desde, hasta):
    """Filas por día: [fecha, 's' | 'l', vistas con interacción, minutos]."""
    token = pedir("https://oauth2.googleapis.com/token", cuerpo={
        "client_id": os.environ["YT_CLIENT_ID"], "client_secret": os.environ["YT_CLIENT_SECRET"],
        "refresh_token": refresh, "grant_type": "refresh_token"})["access_token"]
    r = pedir(ANALYTICS, {"ids": "channel==MINE", "startDate": desde, "endDate": hasta,
                          "dimensions": "day,creatorContentType", "sort": "day",
                          "metrics": "engagedViews,estimatedMinutesWatched"},
              {"Authorization": "Bearer " + token})
    dias = {}
    for dia, tipo, vistas, minutos in r.get("rows") or []:
        fila = dias.setdefault((dia, "s" if tipo.lower() == "shorts" else "l"), [0, 0])
        fila[0] += vistas
        fila[1] += minutos
    return [[d, t, *v] for (d, t), v in sorted(dias.items())]


def main():
    password = os.environ.get("TRACKER_PASSWORD", "")
    if not password or not os.environ.get("YT_API_KEY"):
        print("::notice::Faltan los secretos TRACKER_PASSWORD o YT_API_KEY. Se publica la página sin datos.")
        return
    if len(password) < 12:
        sys.exit("TRACKER_PASSWORD debe tener 12 caracteres o más: el archivo cifrado es público.")

    with open("config.json", encoding="utf-8") as f:
        config = json.load(f)
    antes = {}
    if os.path.exists(SALIDA):
        with open(SALIDA, encoding="utf-8") as f:
            sobre = json.load(f)
        try:
            antes = {c["id"]: c for c in descifrar(sobre, password)["canales"]}
        except InvalidTag:
            sys.exit(f"TRACKER_PASSWORD ha cambiado y no abre {SALIDA}. Recupera la anterior, o borra ese archivo "
                     "para empezar de cero (se pierde el historial).")

    ahora = dt.datetime.now(ZoneInfo(config["zona_horaria"]))
    hoy, canales, fallos = ahora.date().isoformat(), [], []
    for c in config["canales"]:
        previo = antes.get(c["id"], {})
        r = data_api("channels", part="statistics,contentDetails", id=c["id"])
        if not r.get("items"):
            sys.exit(f"YouTube no encuentra el canal {c['nombre']}.")
        canal, est = r["items"][0], r["items"][0]["statistics"]
        videos = videos_publicos(canal["contentDetails"]["relatedPlaylists"]["uploads"])
        suma = lambda short: sum(v["vistas"] for v in videos if v["short"] == short)
        historia = {**previo.get("historia", {}), hoy: [int(est["subscriberCount"]), suma(True), suma(False)]}
        dias, horas_al = previo.get("dias"), previo.get("horas_al")
        refresh = os.environ.get("YT_REFRESH_TOKEN_" + c["clave"])
        if refresh and videos:
            try:
                dias, horas_al = analitica(refresh, min(v["fecha"] for v in videos)[:10], hoy), ahora.isoformat()
            except RuntimeError as e:
                fallos.append(f"{c['nombre']}: no se han podido leer las horas. {e}")
        canales.append({**c, "subs": int(est["subscriberCount"]), "vistas": int(est["viewCount"]),
                        "videos": videos, "historia": historia, "dias": dias, "horas_al": horas_al})

    datos = {"generado": ahora.isoformat(), "api_key": os.environ["YT_API_KEY"],
             "ajustes": json.loads(os.environ.get("TRACKER_AJUSTES") or "{}"), "canales": canales}
    with open(SALIDA, "w", encoding="utf-8") as f:
        json.dump(cifrar(datos, password), f)
    print(f"Datos guardados: {len(canales)} canal(es).")
    for x in fallos:
        print("::warning::" + x)


if __name__ == "__main__":
    main()
