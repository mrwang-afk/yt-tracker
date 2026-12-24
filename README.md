# Tracker de canales de YouTube

Página con suscriptores en directo, visitas y horas separadas por Shorts y vídeos largos, objetivos del mes, camino a la monetización y tareas del día.

El repositorio es público. Las cifras se guardan cifradas (AES-256-GCM) en `datos.enc.json` y solo se abren con la contraseña.

## Puesta en marcha

1. **Settings > Pages > Source:** GitHub Actions.
2. **Clave de YouTube.** En [Google Cloud](https://console.cloud.google.com/) crea un proyecto, activa *YouTube Data API v3* y crea una clave de API. Restríngela a esa API y al sitio web `https://<usuario>.github.io/*`.
3. **Settings > Secrets and variables > Actions**, añade:

| Secreto | Qué es |
|---|---|
| `TRACKER_PASSWORD` | La contraseña de la página, de 12 caracteres o más. Si la cambias hay que borrar `datos.enc.json` y se pierde el historial. |
| `YT_API_KEY` | La clave del paso 2. |
| `TRACKER_AJUSTES` | Opcional. Objetivos iniciales: `{"objetivos":{"PAPEL":{"subs":0,"shorts":0,"largos":0,"horas":0}},"tareas":["..."]}` |

4. **Actions > Actualizar y publicar > Run workflow.** Después se ejecuta sola cada 3 horas.

## Horas, retención y CTR automáticos

YouTube solo da estas cifras al dueño del canal. Sin este paso las horas se pueden escribir a mano con el botón de «Objetivo mensual».

1. Con la cuenta de Google del canal, crea un proyecto en [modo Personal](https://console.cloud.google.com/auth/overview/personal) con un cliente *Desktop app* y descarga su JSON. No lo subas al repositorio. En modo Personal el permiso no caduca a los 7 días.
2. [Activa en ese mismo proyecto](https://console.cloud.google.com/flows/enableapi?apiid=youtubeanalytics.googleapis.com,youtubereporting.googleapis.com) *YouTube Analytics API* y *YouTube Reporting API*.
3. Ejecuta `python3 autorizar.py`, elige el canal y pega el resultado como secreto `YT_ANALYTICS_PAPEL`.

Si Google responde `client_user_mismatch`, has aceptado con una cuenta distinta de la que creó el cliente. Si el programa no encuentra el archivo, pásale su ruta: `python3 autorizar.py ruta/al/cliente.json`.

La API no da el dato «se quedaron viendo / deslizaron» de los Shorts: solo está en YouTube Studio.

## Añadir otro canal

Añade una entrada en `config.json` con otra `clave` y, para las horas, su línea en `autorizar.py` y su `YT_ANALYTICS_<CLAVE>` en los secretos y en `.github/workflows/publicar.yml`.

## Cómo se calcula

- Un vídeo de 3 minutos o menos cuenta como Short.
- YouTube redondea los suscriptores públicos a tres cifras a partir de 1.000.
- Los objetivos y las tareas que edites se guardan en cada navegador, no se sincronizan entre dispositivos.
