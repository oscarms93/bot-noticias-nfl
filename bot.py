"""Bot de noticias NFL para Telegram (Blanco 80, 08-12-2026).

Lee las noticias de varias fuentes, se queda con las que pasan el filtro (filtro.json),
traduce el titular al español y las manda a Telegram. Recuerda lo ya enviado en enviados.json.

  python bot.py              -> busca y manda lo nuevo
  python bot.py --simular    -> dice qué mandaría, sin mandar ni guardar
  python bot.py --arrancar   -> marca todo lo actual como visto sin mandarlo (primera vez) y manda un mensaje de prueba

Variables de entorno: TELEGRAM_TOKEN y TELEGRAM_CHAT_ID (en GitHub: secretos del repositorio).
Sin dependencias: solo la biblioteca estándar de Python.
"""
import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

AQUI = Path(__file__).resolve().parent
ENVIADOS = AQUI / "enviados.json"
FUENTES = {
    "ESPN": "https://www.espn.com/espn/rss/nfl/news",
    "PFT": "https://www.nbcsports.com/profootballtalk.rss",
    "CBS": "https://www.cbssports.com/rss/headlines/nfl/",
    "Yahoo": "https://sports.yahoo.com/nfl/rss/",
    "Fox": "https://api.foxsports.com/v2/content/optimized-rss?partnerKey=MB0Wehpmuj2lUhuRhQaafhBjAJqaPU244mlTDK1i&size=30&tags=fs/nfl",
}
MAX_HORAS = 36          # noticias más antiguas no se mandan
MAX_POR_PASADA = 12     # tope por ejecución, para no inundar el móvil
UA = {"User-Agent": "Mozilla/5.0 (bot noticias NFL)"}


def leer(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20).read()


def limpio(t):
    t = html.unescape(re.sub(r"<[^>]+>", " ", t or ""))
    return re.sub(r"\s+", " ", t).strip()


def noticias():
    for fuente, url in FUENTES.items():
        try:
            raiz = ET.fromstring(leer(url))
        except Exception as e:
            print(f"  ✗ {fuente}: {e}")
            continue
        for it in raiz.findall(".//item"):
            titulo = limpio(it.findtext("title"))
            enlace = limpio(it.findtext("link"))
            if not titulo or not enlace:
                continue
            try:
                fecha = parsedate_to_datetime(limpio(it.findtext("pubDate")))
            except Exception:
                fecha = datetime.now(timezone.utc)
            yield {"fuente": fuente, "titulo": titulo, "enlace": enlace, "fecha": fecha,
                   "resumen": limpio(it.findtext("description"))[:400]}


def clasificar(n, filtro):
    texto = f" {n['titulo']} {n['resumen']} ".lower()
    if any(x.lower() in texto for x in filtro["excluir"]):
        return None
    cats = [c for c in filtro["categorias"] if any(p.lower() in texto for p in c["palabras"])]
    # la categoría que sale en el título manda; si no, la primera que aparezca
    tit = n["titulo"].lower()
    cats.sort(key=lambda c: not any(p.lower() in tit for p in c["palabras"]))
    return cats


def palabras(t):
    return {w for w in re.findall(r"[a-záéíóúñü0-9']+", t.lower()) if len(w) > 3}


def parecida(t, vistos):
    a = palabras(t)
    for v in vistos:
        b = set(v.get("p", []))
        if a and b and len(a & b) / len(a | b) >= 0.5:
            return True
    return False


def _google(t):
    u = ("https://translate.googleapis.com/translate_a/single?client=gtx&sl=en&tl=es&dt=t&q="
         + urllib.parse.quote(t))
    return "".join(x[0] for x in json.loads(leer(u))[0] if x[0])


def _mymemory(t):
    u = "https://api.mymemory.translated.net/get?langpair=en|es&q=" + urllib.parse.quote(t[:480])
    d = json.loads(leer(u))
    r = html.unescape(d.get("responseData", {}).get("translatedText") or "")
    if d.get("responseStatus") != 200 or not r or "MYMEMORY WARNING" in r.upper():
        raise ValueError(r or "sin respuesta")
    return r


def traducir(t):
    """Al español. Google (3 intentos con espera) y, si falla, MyMemory. Devuelve None si nadie traduce."""
    if not t or re.search(r"[áéíóúñ¿¡]| tras | de la | del ", t):     # ya está en español (ESPN Deportes)
        return t
    for intento in range(3):
        try:
            r = _google(t)
            if r:
                return r
        except Exception as e:
            print(f"  ✗ Google ({intento + 1}): {e}")
        time.sleep(2 * (intento + 1))
    try:
        return _mymemory(t)
    except Exception as e:
        print(f"  ✗ MyMemory: {e}")
    return None


def telegram(texto):
    token, chat = os.environ["TELEGRAM_TOKEN"], os.environ["TELEGRAM_CHAT_ID"]
    datos = urllib.parse.urlencode({"chat_id": chat, "text": texto, "parse_mode": "HTML",
                                    "disable_web_page_preview": "false"}).encode()
    urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data=datos, timeout=20).read()


def main():
    simular, arrancar = "--simular" in sys.argv, "--arrancar" in sys.argv
    filtro = json.loads((AQUI / "filtro.json").read_text(encoding="utf-8"))
    enviados = json.loads(ENVIADOS.read_text(encoding="utf-8")) if ENVIADOS.exists() else []
    ahora = datetime.now(timezone.utc)
    enviados = [e for e in enviados if datetime.fromisoformat(e["t"]) > ahora - timedelta(days=7)]
    vistos_url = {e["u"] for e in enviados}
    nuevas = []
    for n in sorted(noticias(), key=lambda n: n["fecha"]):
        if n["enlace"] in vistos_url or n["fecha"] < ahora - timedelta(hours=MAX_HORAS):
            continue
        vistos_url.add(n["enlace"])
        cats = clasificar(n, filtro)
        reg = {"u": n["enlace"], "t": ahora.isoformat(), "p": sorted(palabras(n["titulo"]))}
        if not cats or parecida(n["titulo"], [e for e in enviados if e.get("enviada")]):
            enviados.append(reg)        # vista, pero no se manda (no pasa el filtro o ya se mandó otra igual)
            continue
        reg["enviada"] = True
        enviados.append(reg)
        nuevas.append((n, cats))
    print(f"{len(nuevas)} noticias nuevas que pasan el filtro")
    if arrancar:
        if not simular:
            ENVIADOS.write_text(json.dumps(enviados, ensure_ascii=False), encoding="utf-8")
            telegram("🏈 <b>Bot de noticias de Blanco 80 activado.</b>\nTe aviso de lo que pase en la NFL: "
                     "🔥 polémica · 🚑 lesiones · 💼 despidos y fichajes · 💰 dinero · 🏆 récords · ⭐ famosos.")
        print("Arrancado: lo actual queda como visto.")
        return
    for n, cats in nuevas[-MAX_POR_PASADA:]:
        etiqueta = " ".join(c["icono"] for c in cats[:3]) + " " + cats[0]["nombre"]
        es = traducir(n["titulo"])
        resumen = n["resumen"]
        if resumen and resumen.lower() != n["titulo"].lower():
            resumen = traducir(resumen[:300]) if es else None
        else:
            resumen = None
        hora = n["fecha"].astimezone(timezone(timedelta(hours=1))).strftime("%H:%M")
        if es:
            msg = f"{etiqueta} · {n['fuente']} · {hora}\n<b>{html.escape(es)}</b>"
            if resumen:
                msg += f"\n{html.escape(resumen)}"
        else:   # ningún traductor respondió: se avisa en vez de colarlo en inglés sin más
            msg = (f"{etiqueta} · {n['fuente']} · {hora}\n<b>{html.escape(n['titulo'])}</b>"
                   f"\n<i>(sin traducir: el traductor no respondió)</i>")
        msg += f"\n{n['enlace']}"
        es = es or n["titulo"]
        print("→", etiqueta, "|", es)
        if not simular:
            telegram(msg)
            time.sleep(1.2)
    if not simular:
        ENVIADOS.write_text(json.dumps(enviados, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
