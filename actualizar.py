#!/usr/bin/env python3
"""Lee las cifras de YouTube y las guarda cifradas en datos.enc.json.

Variables de entorno (secretos del repositorio):
  TRACKER_PASSWORD         contraseña de la página (mínimo 12 caracteres)
  YT_API_KEY               clave de YouTube Data API v3
  YT_ANALYTICS_<CLAVE>     opcional: permiso que genera autorizar.py (horas, retención y CTR)
  TRACKER_AJUSTES          opcional: JSON con los objetivos y tareas iniciales
"""
import base64, csv, datetime as dt, io, json, os, re, sys, urllib.error, urllib.parse, urllib.request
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
REPORTING = "https://youtubereporting.googleapis.com/v1/"
INFORME_CTR = "channel_reach_basic_a1"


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


def pedir(url, params=None, cabeceras=None, cuerpo=None, json_cuerpo=None):
    if params:
        url += "?" + urllib.parse.urlencode(params)
    datos, cabeceras = urllib.parse.urlencode(cuerpo).encode() if cuerpo else None, dict(cabeceras or {})
    if json_cuerpo:
        datos, cabeceras["Content-Type"] = json.dumps(json_cuerpo).encode(), "application/json"
    return json.loads(descargar(url, cabeceras, datos))


def descargar(url, cabeceras, datos=None):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, datos, cabeceras), timeout=60) as r:
            return r.read().decode()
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


def permiso(secreto):
    """Cabecera de autorización a partir del secreto que genera autorizar.py."""
    try:
        datos = {k: json.loads(secreto)[k] for k in ("client_id", "client_secret", "refresh_token")}
    except (ValueError, KeyError, TypeError):
        raise RuntimeError("El secreto YT_ANALYTICS no es el que copia autorizar.py.") from None
    token = pedir("https://oauth2.googleapis.com/token", cuerpo={**datos, "grant_type": "refresh_token"})["access_token"]
    return {"Authorization": "Bearer " + token}


def tipo_corto(tipo):
    return "s" if tipo.lower() == "shorts" else "l"


def horas_por_dia(canal, auth, desde, hasta):
    """Filas por día: [fecha, 's' | 'l', vistas con interacción, minutos]."""
    r = pedir(ANALYTICS, {"ids": "channel==" + canal, "startDate": desde, "endDate": hasta,
                          "dimensions": "day,creatorContentType", "sort": "day",
                          "metrics": "engagedViews,estimatedMinutesWatched"}, auth)
    dias = {}
    for dia, tipo, vistas, minutos in r.get("rows") or []:
        fila = dias.setdefault((dia, tipo_corto(tipo)), [0, 0])
        fila[0] += vistas
        fila[1] += minutos
    return [[d, t, *v] for (d, t), v in sorted(dias.items())]


def retencion(canal, auth, desde, hasta):
    """{'s' | 'l': [% medio visto, duración media en segundos]}"""
    r = pedir(ANALYTICS, {"ids": "channel==" + canal, "startDate": desde, "endDate": hasta,
                          "dimensions": "creatorContentType",
                          "metrics": "averageViewPercentage,averageViewDuration"}, auth)
    return {tipo_corto(tipo): [pct, seg] for tipo, pct, seg in r.get("rows") or []
            if tipo.lower() in ("shorts", "video_on_demand", "videoondemand")}


def miniaturas(auth, previo, cortos):
    """Impresiones y CTR de las miniaturas. YouTube solo los da en informes diarios que hay que encargar antes.

    'dias' guarda por fecha [impresiones Shorts, impresiones × CTR Shorts, impresiones largos, impresiones × CTR largos].
    """
    encargos = pedir(REPORTING + "jobs", cabeceras=auth).get("jobs", [])
    encargo = next((e for e in encargos if e["reportTypeId"] == INFORME_CTR), None) or \
        pedir(REPORTING + "jobs", cabeceras=auth, json_cuerpo={"reportTypeId": INFORME_CTR, "name": "yt-tracker"})
    estado = {"dias": dict(previo["dias"]), "hasta": previo["hasta"], "max": previo["max"]} if previo \
        else {"dias": {}, "hasta": None, "max": 0}
    informes, pagina = [], None
    while True:
        params = {k: v for k, v in (("createdAfter", estado["hasta"]), ("pageToken", pagina)) if v}
        r = pedir(REPORTING + f"jobs/{encargo['id']}/reports", params, auth)
        informes += r.get("reports", [])
        pagina = r.get("nextPageToken")
        if not pagina:
            break
    for informe in sorted(informes, key=lambda x: x["createTime"]):
        dias = {}
        for f in csv.DictReader(io.StringIO(descargar(informe["downloadUrl"], auth))):
            n, ctr = int(f["video_thumbnail_impressions"]), float(f["video_thumbnail_impressions_ctr"] or 0)
            fila = dias.setdefault(f"{f['date'][:4]}-{f['date'][4:6]}-{f['date'][6:]}", [0, 0, 0, 0])
            k = 0 if f["video_id"] in cortos else 2
            fila[k] += n
            fila[k + 1] += n * ctr
            estado["max"] = max(estado["max"], ctr)
        estado["dias"].update(dias)  # un informe corregido sustituye al anterior del mismo día
        estado["hasta"] = informe["createTime"]
    return estado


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
        privado = {k: previo.get(k) for k in ("dias", "horas_al", "retencion", "ctr")}
        secreto = os.environ.get("YT_ANALYTICS_" + c["clave"])
        if secreto and videos:
            try:
                auth, hace28 = permiso(secreto), (ahora.date() - dt.timedelta(28)).isoformat()
                privado["dias"] = horas_por_dia(c["id"], auth, min(v["fecha"] for v in videos)[:10], hoy)
                privado["horas_al"] = ahora.isoformat()
                privado["retencion"] = retencion(c["id"], auth, hace28, hoy)
                privado["ctr"] = miniaturas(auth, privado["ctr"], {v["id"] for v in videos if v["short"]})
                print(f"{c['nombre']}: Analytics leído. Filas de horas: {len(privado['dias'])}. "
                      f"Días con CTR: {len(privado['ctr']['dias'])}.")
            except RuntimeError as e:
                fallos.append(f"{c['nombre']}: no se han podido leer todos los datos de Analytics. {e}")
        canales.append({**c, "subs": int(est["subscriberCount"]), "vistas": int(est["viewCount"]),
                        "videos": videos, "historia": historia, **privado})

    datos = {"generado": ahora.isoformat(), "api_key": os.environ["YT_API_KEY"],
             "ajustes": json.loads(os.environ.get("TRACKER_AJUSTES") or "{}"), "canales": canales}
    with open(SALIDA, "w", encoding="utf-8") as f:
        json.dump(cifrar(datos, password), f)
    print(f"Datos guardados: {len(canales)} canal(es).")
    for x in fallos:
        print("::warning::" + x)


if __name__ == "__main__":
    main()
