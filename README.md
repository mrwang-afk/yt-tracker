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

## Horas de reproducción automáticas

YouTube solo da las horas al dueño del canal. Sin este paso se pueden escribir a mano con el botón de «Objetivo mensual».

1. En el mismo proyecto de Google Cloud activa *YouTube Analytics API*.
2. Configura la pantalla de consentimiento de Google. Si ofrece el tipo de público *Personal*, elígelo: en modo *Testing* el permiso caduca a los 7 días.
3. Crea un cliente OAuth de tipo *App de escritorio* y descarga su JSON. No lo subas al repositorio.
4. Ejecuta `python3 autorizar.py cliente.json` y elige el canal. El permiso queda copiado en el portapapeles.
5. Añade los secretos `YT_CLIENT_ID`, `YT_CLIENT_SECRET` y `YT_REFRESH_TOKEN_PAPEL`.

## Añadir otro canal

Añade una entrada en `config.json` con otra `clave` y, para las horas, su `YT_REFRESH_TOKEN_<CLAVE>` en los secretos y en `.github/workflows/publicar.yml`.

## Cómo se calcula

- Un vídeo de 3 minutos o menos cuenta como Short.
- YouTube redondea los suscriptores públicos a tres cifras a partir de 1.000.
- Los objetivos y las tareas que edites se guardan en cada navegador, no se sincronizan entre dispositivos.
