"use strict";

const $ = id => document.getElementById(id);
const REFRESCO_CANAL = 60_000, REFRESCO_VIDEOS = 5 * 60_000;
const CAMBIO_YPP = "2027-02-01"; // blog.youtube: el nivel de anuncios pasa a 8.000 h o 20 M de Shorts
const TAREAS = ["Publicar los Shorts de hoy", "Fijar un comentario con pregunta en cada Short",
  "Enlazar cada Short con su vídeo largo", "Responder a los comentarios", "Elegir el tema del próximo vídeo"];

let datos, actual, clavesHechas, vivo = { ok: false };

/* ---------- utilidades ---------- */
const num = (n, dec = 0) => n.toLocaleString("es-ES", { maximumFractionDigits: dec, useGrouping: "always" });
const horas = n => num(n, n < 100 ? 1 : 0) + " h";
const dosCifras = n => String(n).padStart(2, "0");
const fecha = (d = new Date()) => `${d.getFullYear()}-${dosCifras(d.getMonth() + 1)}-${dosCifras(d.getDate())}`;
const haceDias = n => { const d = new Date(); d.setDate(d.getDate() - n); return fecha(d); };
const suma = (lista, f) => lista.reduce((t, x) => t + f(x), 0);
function el(tag, props = {}, ...hijos) {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...hijos);
  return e;
}
const guardar = (k, v) => localStorage.setItem("tracker:" + k, JSON.stringify(v));
function leer(k) {
  try { return JSON.parse(localStorage.getItem("tracker:" + k)); } catch { return null; }
}

/* ---------- contraseña ---------- */
async function abrir(sobre, password) {
  const bytes = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
  const base = await crypto.subtle.importKey("raw", new TextEncoder().encode(password), "PBKDF2", false, ["deriveKey"]);
  const llave = await crypto.subtle.deriveKey({ name: "PBKDF2", hash: "SHA-256", salt: bytes(sobre.sal), iterations: sobre.iter },
    base, { name: "AES-GCM", length: 256 }, false, ["decrypt"]);
  const claro = await crypto.subtle.decrypt({ name: "AES-GCM", iv: bytes(sobre.iv) }, llave, bytes(sobre.datos));
  return JSON.parse(new TextDecoder().decode(claro));
}

async function descargar() {
  const r = await fetch("datos.enc.json", { cache: "no-cache" });
  if (r.status === 404) return null;
  if (!r.ok) throw new Error("HTTP " + r.status);
  return r.json();
}

async function iniciar() {
  let sobre;
  try { sobre = await descargar(); } catch {
    $("entrada").hidden = false;
    $("error-clave").textContent = "No se han podido descargar los datos. Recarga la página.";
    return;
  }
  if (!sobre) {
    $("entrada").hidden = $("sin-datos").hidden = false;
    $("form-clave").hidden = true;
    return;
  }
  const guardada = leer("clave");
  if (guardada) {
    try { return mostrar(await abrir(sobre, guardada), guardada); } catch { localStorage.removeItem("tracker:clave"); }
  }
  $("entrada").hidden = false;
  $("clave").focus();
  $("form-clave").addEventListener("submit", async ev => {
    ev.preventDefault();
    $("error-clave").textContent = "";
    const password = $("clave").value;
    try {
      const d = await abrir(sobre, password);
      if ($("recordar").checked) guardar("clave", password);
      mostrar(d, password);
    } catch { $("error-clave").textContent = "Esa contraseña no abre los datos. Prueba otra vez."; }
  });
}

/* ---------- datos ---------- */
function prepararCanal(c) {
  c.vistasCanal = c.vistas;
  c.recuento = short => suma(c.videos.filter(v => v.short === short), v => v.vistas);
  c.minutos = (tipo, desde = "") => c.dias ? suma(c.dias.filter(d => d[1] === tipo && d[0] >= desde), d => d[3]) / 60 : null;
}

function ajustesDe(c) {
  const propios = leer("ajustes:" + c.id);
  return propios || { objetivos: datos.ajustes.objetivos?.[c.clave] || {}, horas: null };
}

/* Horas por tipo: YouTube Analytics si está conectado; si no, las que se escriban a mano. */
function horasDe(c) {
  if (c.dias) return { s: c.minutos("s"), l: c.minutos("l") };
  return ajustesDe(c).horas;
}

/* Cifras con las que empezó el mes: la última foto del mes anterior, o cero si el canal ha empezado este mes. */
function inicioDeMes(c) {
  const dia1 = fecha().slice(0, 8) + "01", fotos = Object.keys(c.historia).sort();
  const previa = fotos.filter(f => f < dia1).pop();
  if (previa) return { cifras: c.historia[previa] };
  if (c.videos.every(v => fecha(new Date(v.fecha)) >= dia1)) return { cifras: [0, 0, 0] };
  return { cifras: c.historia[fotos[0]], desde: fotos[0] };
}

async function pedirYT(recurso, params) {
  const r = await fetch(`https://www.googleapis.com/youtube/v3/${recurso}?` + new URLSearchParams({ ...params, key: datos.api_key }));
  if (!r.ok) throw new Error("HTTP " + r.status);
  return (await r.json()).items || [];
}

async function refrescarCanales() {
  if (document.hidden) return;
  try {
    for (const i of await pedirYT("channels", { part: "statistics", id: datos.canales.map(c => c.id).join() })) {
      const c = datos.canales.find(x => x.id === i.id);
      c.subs = +i.statistics.subscriberCount;
      c.vistasCanal = +i.statistics.viewCount;
    }
    vivo = { ok: true, hora: new Date() };
  } catch { vivo.ok = false; }
  pintar();
}

async function refrescarVideos() {
  if (document.hidden) return;
  const videos = new Map(datos.canales.flatMap(c => c.videos).map(v => [v.id, v])), ids = [...videos.keys()];
  try {
    for (let i = 0; i < ids.length; i += 50)
      for (const v of await pedirYT("videos", { part: "statistics", id: ids.slice(i, i + 50).join() }))
        if (v.statistics.viewCount) videos.get(v.id).vistas = +v.statistics.viewCount;
  } catch { return; } // el estado en directo ya lo indica refrescarCanales
  pintar();
}

/* ---------- pintar ---------- */
function reparto(destino, s, l, formato) {
  const total = s + l, parte = n => total ? num(100 * n / total) + " %" : "";
  const barra = el("div", { className: "reparto" });
  for (const [n, clase] of [[s, "s"], [l, "l"]])
    if (n) { const i = el("i", { className: clase }); i.style.flex = `${n} 0 0`; barra.append(i); }
  const leyenda = el("div", { className: "leyenda" });
  for (const [nombre, n, clase] of [["Shorts", s, "s"], ["Vídeos largos", l, "l"]])
    leyenda.append(el("i", { className: clase }), el("span", { textContent: nombre }),
      el("b", { textContent: formato(n) }), el("small", { textContent: parte(n) }));
  destino.replaceChildren(...(total ? [barra] : []), leyenda);
}

function fila(nombre, valor, meta, clase, formato, ritmo) {
  const pct = Math.max(0, 100 * (valor ?? 0) / meta), hecho = pct >= 100;
  const cifras = el("span");
  if (valor == null) cifras.append(`sin datos, de ${formato(meta)}`);
  else cifras.append(el("b", { textContent: formato(valor) }), ` de ${formato(meta)} `,
    el("span", hecho ? { className: "hecho", textContent: "✓ conseguido" } : { textContent: `(${pct > 0 && pct < .1 ? "<0,1" : num(Math.floor(pct * 10) / 10, pct < 10 ? 1 : 0)} %)` }));
  const barra = el("div", { className: "barra" }), relleno = el("i", { className: clase });
  barra.setAttribute("role", "progressbar");
  barra.setAttribute("aria-label", nombre);
  barra.setAttribute("aria-valuenow", Math.min(100, Math.floor(pct)));
  relleno.style.width = Math.min(100, pct) + "%";
  if (pct > 0) { relleno.style.minWidth = "3px"; }
  barra.append(relleno);
  if (ritmo && !hecho) {
    const marca = el("u", { title: `Para ir al día: ${formato(meta * ritmo)}` });
    marca.style.left = `calc(${100 * ritmo}% - 2px)`;
    barra.append(marca);
  }
  return el("div", { className: "fila" }, el("div", { className: "fila-t" }, el("span", { textContent: nombre }), cifras), barra);
}

function pintarMes(c) {
  const hoy = new Date(), mes = hoy.toLocaleDateString("es-ES", { month: "long" });
  const diasMes = new Date(hoy.getFullYear(), hoy.getMonth() + 1, 0).getDate(), ritmo = hoy.getDate() / diasMes;
  $("t-mes").textContent = `Objetivo mensual: ${mes}`;
  const { objetivos } = ajustesDe(c), { cifras: [subs0, s0, l0], desde } = inicioDeMes(c);
  const dia1 = fecha().slice(0, 8) + "01", empezoEsteMes = c.videos.every(v => fecha(new Date(v.fecha)) >= dia1);
  let horasMes = null;
  if (c.dias) horasMes = c.minutos("s", dia1) + c.minutos("l", dia1);
  else if (empezoEsteMes && horasDe(c)) horasMes = horasDe(c).s + horasDe(c).l;
  const filas = [
    ["Suscriptores nuevos", c.subs - subs0, objetivos.subs, "c", num],
    ["Visitas de Shorts", c.recuento(true) - s0, objetivos.shorts, "s", num],
    ["Visitas de vídeos largos", c.recuento(false) - l0, objetivos.largos, "l", num],
    ["Horas de reproducción", horasMes, objetivos.horas, "c", horas],
  ].filter(f => f[2] > 0);
  $("objetivos").replaceChildren(...filas.map(f => fila(...f, ritmo)));
  const quedan = diasMes - hoy.getDate();
  $("editar").textContent = filas.length ? "Cambiar objetivo" : "Fijar objetivo";
  $("mes-nota").textContent = !filas.length ? "Todavía no has fijado el objetivo de este mes. Elige cuántos suscriptores, visitas u horas quieres sumar y aquí verás una barra para cada uno."
    : `La marca vertical señala dónde deberías ir hoy. ${quedan === 0 ? "Hoy es el último día" : quedan === 1 ? "Queda 1 día" : `Quedan ${quedan} días`} de ${mes}.`
      + (desde ? ` Se cuenta desde el ${new Date(desde + "T12:00").toLocaleDateString("es-ES", { day: "numeric", month: "long" })}, el primer día con datos.` : "");
}

function pintarNiveles(c) {
  const h = horasDe(c), desde90 = haceDias(90);
  const horasAno = c.dias ? c.minutos("l", haceDias(365)) : h?.l ?? null;
  const shorts90 = c.dias ? suma(c.dias.filter(d => d[1] === "s" && d[0] >= desde90), d => d[2])
    : suma(c.videos.filter(v => v.short && v.fecha >= desde90), v => v.vistas);
  const recientes = c.videos.filter(v => v.fecha >= desde90).length;
  const nivel = (titulo, texto, subs, hs, sh, extra = []) => el("div", { className: "nivel" },
    el("h3", { textContent: titulo }), el("p", { textContent: texto }),
    fila("Suscriptores", c.subs, subs, "c", num), ...extra,
    el("p", { className: "una", textContent: "Y una de estas dos:" }),
    fila("Horas de vídeos largos, 12 meses", horasAno, hs, "l", horas),
    fila("Visitas de Shorts, 90 días", shorts90, sh, "s", num));
  $("niveles").replaceChildren(
    nivel("Primer nivel", "Membresías, Super Chat y tienda", 500, 3000, 3e6,
      [fila("Vídeos públicos, 90 días", recientes, 3, "c", num)]),
    nivel("Nivel completo", "Ingresos por anuncios y YouTube Premium", 1000, 8000, 20e6));
  $("mon-nota").textContent = (fecha() < CAMBIO_YPP
    ? "El nivel completo usa los requisitos que entran en vigor el 1 de febrero de 2027. Hasta entonces bastan 4.000 h o 10 millones de visitas de Shorts. " : "")
    + "Las horas de Shorts no cuentan para la monetización. YouTube Studio muestra la cifra oficial, que descuenta los anuncios y los vídeos privados.";
}

function pintarRendimiento(c) {
  $("rendimiento").hidden = !c.retencion;
  if (!c.retencion) return;
  const desde = haceDias(28), dias = Object.entries(c.ctr?.dias || {}).filter(([d]) => d >= desde).map(([, v]) => v);
  // YouTube no aclara si el CTR viene de 0 a 1 o de 0 a 100: un valor mayor que 1 solo puede ser un porcentaje.
  const escala = c.ctr?.max > 1 ? 1 : 100;
  const minSeg = s => s < 60 ? num(s) + " s" : `${Math.floor(s / 60)}:${dosCifras(Math.floor(s % 60))} min`;
  $("ren-filas").replaceChildren(...[["Shorts", "s", 0], ["Vídeos largos", "l", 2]].map(([nombre, tipo, k]) => {
    const r = c.retencion[tipo], imp = suma(dias, d => d[k]);
    const th = el("th", { scope: "row" }, el("i", { className: tipo }), nombre);
    return el("tr", {}, th, ...[r ? num(r[0], 1) + " %" : "–", r ? minSeg(r[1]) : "–", dias.length ? num(imp) : "–",
      imp ? num(escala * suma(dias, d => d[k + 1]) / imp, 1) + " %" : "–"].map(t => el("td", { textContent: t })));
  }));
  $("ren-nota").textContent = dias.length ? "El CTR es el porcentaje de veces que alguien ve la miniatura y hace clic."
    : "YouTube prepara el CTR en informes diarios. Los primeros tardan unos días en llegar.";
}

function pintarTareas() {
  const lista = leer("tareas") || (datos.ajustes.tareas || TAREAS), hoy = fecha();
  const marcadas = leer("hechas"), hechas = new Set(marcadas?.dia === hoy ? marcadas.tareas : []);
  clavesHechas = hoy;
  const guardarHechas = () => guardar("hechas", { dia: hoy, tareas: [...hechas] });
  const cuenta = () => { $("tareas-cuenta").textContent = `${lista.filter(t => hechas.has(t)).length} de ${lista.length}`; };
  $("tareas").replaceChildren(...lista.map(t => {
    const caja = el("input", { type: "checkbox", checked: hechas.has(t) });
    caja.addEventListener("change", () => { caja.checked ? hechas.add(t) : hechas.delete(t); guardarHechas(); cuenta(); });
    const quitar = el("button", { type: "button", textContent: "×", title: "Quitar" });
    quitar.setAttribute("aria-label", `Quitar «${t}»`);
    quitar.addEventListener("click", () => { hechas.delete(t); guardarHechas(); guardar("tareas", lista.filter(x => x !== t)); pintarTareas(); });
    return el("li", {}, el("label", {}, caja, el("span", { textContent: t })), quitar);
  }));
  cuenta();
}

function pintar() {
  const c = actual;
  document.title = `${num(c.subs)} subs · ${c.nombre}`;
  $("nombre").textContent = c.nombre;
  $("logo").src = c.logo;
  $("subs").textContent = num(c.subs);
  $("subs").classList.toggle("largo", c.subs > 9999);
  $("estado").classList.toggle("vivo", vivo.ok);
  const hm = d => d.toLocaleTimeString("es-ES", { hour: "2-digit", minute: "2-digit" });
  const generado = new Date(datos.generado);
  $("estado-texto").textContent = vivo.ok ? `En directo, actualizado a las ${hm(vivo.hora)}`
    : `Sin conexión en directo. Datos del ${generado.toLocaleDateString("es-ES", { day: "numeric", month: "long" })}, ${hm(generado)}`;

  const s = c.recuento(true), l = c.recuento(false);
  $("vistas").textContent = num(Math.max(c.vistasCanal, s + l));
  reparto($("vistas-reparto"), s, l, num);

  const h = horasDe(c);
  $("horas").textContent = h ? horas(h.s + h.l) : "Sin datos";
  if (h) reparto($("horas-reparto"), h.s, h.l, horas); else $("horas-reparto").replaceChildren();
  $("horas-nota").textContent = c.dias ? `YouTube publica las horas con unos 2 días de retraso. Última lectura: ${new Date(c.horas_al).toLocaleDateString("es-ES", { day: "numeric", month: "long" })}.`
    : h ? "Escritas a mano desde «Objetivo mensual»." : "Escríbelas con el botón de «Objetivo mensual».";
  pintarMes(c);
  pintarRendimiento(c);
  pintarNiveles(c);
  if (clavesHechas !== fecha()) pintarTareas();
}

function pintarCanales() {
  const otros = datos.canales.length > 1 ? datos.canales : [];
  $("canales").replaceChildren(...otros.map(c => {
    const b = el("button", { type: "button", textContent: c.nombre });
    if (c === actual) b.setAttribute("aria-current", "true");
    b.addEventListener("click", () => { actual = c; guardar("canal", c.id); pintarCanales(); pintar(); });
    return b;
  }));
}

/* ---------- objetivos ---------- */
function editar() {
  const a = ajustesDe(actual);
  const campo = (id, texto, valor, paso = "1") => el("label", { textContent: texto },
    el("input", { id, type: "number", min: "0", step: paso, value: valor ?? "" }));
  $("campos").replaceChildren(
    campo("o-subs", "Suscriptores nuevos", a.objetivos.subs), campo("o-shorts", "Visitas de Shorts", a.objetivos.shorts),
    campo("o-largos", "Visitas de vídeos largos", a.objetivos.largos), campo("o-horas", "Horas de reproducción", a.objetivos.horas));
  if (!actual.dias) $("campos").append(el("h3", { textContent: "Horas acumuladas del canal" }),
    campo("h-s", "Horas de Shorts (YouTube Studio)", a.horas?.s, "any"), campo("h-l", "Horas de vídeos largos (YouTube Studio)", a.horas?.l, "any"));
  $("ajustes").returnValue = "";
  $("ajustes").showModal();
}

function guardarAjustes() {
  if ($("ajustes").returnValue !== "si") return;
  const v = id => $(id) && $(id).value !== "" ? +$(id).value : null;
  const s = v("h-s"), l = v("h-l");
  guardar("ajustes:" + actual.id, {
    objetivos: { subs: v("o-subs"), shorts: v("o-shorts"), largos: v("o-largos"), horas: v("o-horas") },
    horas: s == null && l == null ? null : { s: s ?? 0, l: l ?? 0 },
  });
  pintar();
}

/* ---------- arranque ---------- */
function usar(d) {
  datos = d;
  datos.ajustes ||= {};
  datos.canales.forEach(prepararCanal);
  actual = datos.canales.find(c => c.id === (actual?.id || leer("canal"))) || datos.canales[0];
}

function mostrar(d, password) {
  usar(d);
  $("entrada").hidden = true;
  $("panel").hidden = false;
  pintarCanales();
  pintar();
  refrescarCanales();
  refrescarVideos();
  setInterval(refrescarCanales, REFRESCO_CANAL);
  setInterval(refrescarVideos, REFRESCO_VIDEOS);
  // El archivo cifrado cambia cada 3 horas: trae los vídeos nuevos y las horas.
  setInterval(async () => {
    try { const s = await descargar(); if (s) { usar(await abrir(s, password)); pintarCanales(); refrescarCanales(); refrescarVideos(); } } catch { /* se reintenta en el siguiente ciclo */ }
  }, 30 * 60_000);
  document.addEventListener("visibilitychange", () => { refrescarCanales(); refrescarVideos(); });
  $("editar").addEventListener("click", editar);
  $("ajustes").addEventListener("close", guardarAjustes);
  $("nueva-tarea").addEventListener("submit", ev => {
    ev.preventDefault();
    const t = $("tarea-texto").value.trim(), lista = leer("tareas") || (datos.ajustes.tareas || TAREAS);
    if (t && !lista.includes(t)) guardar("tareas", [...lista, t]);
    $("tarea-texto").value = "";
    pintarTareas();
  });
  $("salir").addEventListener("click", () => { localStorage.removeItem("tracker:clave"); location.reload(); });
}

iniciar();
