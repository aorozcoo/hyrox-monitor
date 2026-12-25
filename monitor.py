"""Monitor de boletos HYROX Guadalajara (vivenu).

Vigila las tarjetas "HYROX MEN | Saturday" (y opcionalmente Friday) dentro de
Buy tickets -> Singles -> Open -> Men. Si una deja de decir SOLD OUT, manda una
notificacion push por ntfy. No compra nada.

Uso:
  python monitor.py          # revision normal
  python monitor.py --test   # manda una notificacion de prueba y sale
"""
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import TimeoutError as PWTimeout
from playwright.sync_api import sync_playwright

URL = "https://mexico.hyrox.com/event/hyrox-guadalajara-season-26-27-o0a4q0"
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "").strip()
# Tarjetas a vigilar. Quita "Friday" si solo te sirve el sabado.
WATCH = [w.strip() for w in os.environ.get("WATCH_DAYS", "Saturday,Friday").split(",")]
STATE_FILE = Path("state.json")


def log(msg):
    print(f"[{datetime.now(timezone.utc).isoformat(timespec='seconds')}] {msg}", flush=True)


def notify(title, message, priority="urgent"):
    if not NTFY_TOPIC:
        log("NTFY_TOPIC no configurado; no se envia notificacion")
        return
    req = urllib.request.Request(
        f"https://ntfy.sh/{NTFY_TOPIC}",
        data=message.encode("utf-8"),
        headers={
            "Title": title.encode("utf-8").decode("latin-1", "ignore"),
            "Priority": priority,
            "Tags": "rotating_light",
            "Click": URL,
        },
        method="POST",
    )
    urllib.request.urlopen(req, timeout=20).read()
    log(f"Notificacion enviada: {title}")


def load_state():
    try:
        return json.loads(STATE_FILE.read_text())
    except Exception:
        return {}


def save_state(state):
    STATE_FILE.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")


def click_text(page, text, timeout=20000):
    """Click en el primer elemento VISIBLE con ese texto (pagina e iframes)."""
    import time
    alts = "|".join(re.escape(t) for t in text.split("|"))
    pattern = re.compile(rf"^\s*(?:{alts})\s*$", re.I)
    t0 = time.time()
    while time.time() - t0 < timeout / 1000:
        for frame in page.frames:
            loc = frame.get_by_text(pattern)
            for i in range(loc.count()):
                el = loc.nth(i)
                try:
                    if el.is_visible():
                        el.click(timeout=5000)
                        log(f"Clic en '{text}' OK")
                        return
                except Exception:
                    continue
        page.wait_for_timeout(500)
    raise PWTimeout(f"No encontre '{text}' visible")


def body_text(page):
    parts = []
    for frame in page.frames:
        try:
            parts.append(frame.locator("body").inner_text(timeout=3000))
        except Exception:
            pass
    return "\n".join(parts)


def check():
    """Regresa {dia: True/False/None}. True = disponible, None = no se encontro."""
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(locale="en-US", viewport={"width": 1280, "height": 1600})
        page = ctx.new_page()
        try:
            page.goto(URL, wait_until="networkidle", timeout=60000)
            click_text(page, "Buy tickets|Comprar tickets|Comprar boletos|Comprar entradas")
            click_text(page, "Singles|Individual|Individuales")
            click_text(page, "Open")
            click_text(page, "Men|Hombres|Hombre|Varonil")
            page.wait_for_timeout(3000)
            text = body_text(page)
            Path("last_page.txt").write_text(text)
            page.screenshot(path="last.png", full_page=True)
        except Exception:
            try:
                page.screenshot(path="error.png", full_page=True)
                Path("error_page.txt").write_text(body_text(page))
            except Exception:
                pass
            raise
        finally:
            browser.close()

    results = {}
    # Divide el texto en bloques por cada titulo "HYROX MEN | Dia"
    blocks = re.split(r"(?=HYROX MEN\s*\|)", text)
    for day in WATCH:
        block = next((b for b in blocks if re.match(rf"HYROX MEN\s*\|\s*{day}", b, re.I)), None)
        if block is None:
            results[day] = None
            continue
        # La etiqueta SOLD OUT aparece justo antes del titulo, o sea al final del
        # bloque anterior. Revisamos el bloque previo.
        idx = blocks.index(block)
        prev_tail = blocks[idx - 1][-60:] if idx > 0 else ""
        zone = (prev_tail + " " + block[:80]).upper()
        sold_out = any(w in zone for w in ("SOLD OUT", "AGOTADO"))
        results[day] = not sold_out
    return results


def main():
    if "--test" in sys.argv:
        notify("Prueba HYROX monitor", "Si ves esto, las notificaciones funcionan.", "default")
        return

    state = load_state()
    try:
        results = check()
    except Exception as e:
        log(f"Error al revisar: {e}")
        fails = state.get("consecutive_errors", 0) + 1
        state["consecutive_errors"] = fails
        save_state(state)
        # Avisa si falla 12 veces seguidas (~2 horas) para que no te quedes ciego
        if fails == 12:
            notify("HYROX monitor con fallas", f"Fallo 12 veces seguidas: {e}", "default")
        sys.exit(0)

    state["consecutive_errors"] = 0
    state["last_check"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    log(f"Resultado: {results}")

    for day, available in results.items():
        if available is None:
            log(f"No se encontro la tarjeta de {day}; revisa last_page.txt")
            continue
        was = state.get(day)
        if available:
            # Avisa en cada revision mientras siga abierto (alarma repetida)
            notify(
                f"Hyrox GDL: {day} DISPONIBLE" + ("" if was != "available" else " (sigue abierto)"),
                f"HYROX MEN | {day} ya no esta SOLD OUT. Entra ahora y compra.",
            )
        state[day] = "available" if available else "sold_out"

    save_state(state)


if __name__ == "__main__":
    main()
