#!/usr/bin/env python3
"""Envía por Telegram el resumen diario de la reserva de plaza.

Lo ejecuta GitHub Actions (ver .github/workflows/resumen.yml). Lee `datos.json`, que sube ParkingBot desde
tu PC cada vez que cambian tus reservas o la configuración. No necesita librerías externas.
"""
import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

DATOS, ESTADO = Path("datos.json"), Path("estado.json")
DIAS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
MAX_TARDE_S = 3 * 3600          # si GitHub se retrasa más de 3 h, ese día no se envía
DATOS_VIEJOS_D = 3              # aviso si el PC lleva más de 3 días sin sincronizar


def fd(d):
    return f"{DIAS[d.weekday()]} {d:%d/%m}"


def plaza_txt(p):
    return f"plaza {p}" if p else ""


def construir(datos, ahora, forzar):
    hoy = ahora.date()
    res = sorted((dt.date.fromisoformat(r["fecha"]), str(r.get("plaza") or "")) for r in datos.get("reservas", [])
                 if r.get("fecha"))
    hoy_pl = [p for d, p in res if d == hoy]
    if not hoy_pl:
        primera = "🚫 Sin reserva hoy"
    elif hoy_pl[0]:
        primera = f"🅿️ Plaza {hoy_pl[0]} ✅"
    else:
        primera = "🅿️ Reserva hoy ✅ (plaza sin dato)"
    lineas = [primera, f"Hoy {fd(hoy)}"]                      # la 1.ª línea es la que se ve en la vista previa
    prox = [(d, p) for d, p in res if d > hoy][:5]
    if prox:
        lineas.append("Próximas:")
        lineas += [f"• {fd(d)} → {plaza_txt(p)}" if p else f"• {fd(d)}" for d, p in prox]
    try:
        act = dt.datetime.fromisoformat(datos["actualizado"])
        dias = (ahora - act).days
        if dias >= DATOS_VIEJOS_D:
            lineas.append(f"⚠️ Datos de hace {dias} días: el PC no se ha conectado desde el {act:%d/%m}.")
    except (KeyError, ValueError, TypeError):
        pass
    lineas.append(f"🕒 {ahora:%H:%M}" + ("  (envío de prueba desde GitHub)" if forzar else ""))
    return "\n".join(lineas)


def enviar(texto):
    token, chat = os.environ.get("TG_TOKEN", "").strip(), os.environ.get("TG_CHAT", "").strip()
    if not token or not chat:
        sys.exit("Faltan los secretos TG_TOKEN y/o TG_CHAT (Settings → Secrets and variables → Actions).")
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    datos = urllib.parse.urlencode({"chat_id": chat, "text": texto, "disable_web_page_preview": "true"}).encode()
    ultimo = ""
    for intento in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=datos), timeout=20) as r:
                if json.loads(r.read().decode()).get("ok"):
                    return
        except urllib.error.HTTPError as e:
            ultimo = f"Telegram respondió {e.code}"
            if e.code in (400, 401, 403, 404):          # token o chat incorrectos: no tiene sentido reintentar
                break
        except Exception as e:                           # red
            ultimo = type(e).__name__
        time.sleep(5)
    sys.exit(f"No se pudo enviar el mensaje ({ultimo}).")


def main():
    forzar = os.environ.get("FORZAR", "").strip().lower() == "true"
    if not DATOS.exists():
        sys.exit("Todavía no hay datos.json: pulsa «Sincronizar con GitHub» en ParkingBot.")
    datos = json.loads(DATOS.read_text(encoding="utf-8"))
    ahora = dt.datetime.now(ZoneInfo(datos.get("zona") or "Europe/Madrid"))
    hoy = ahora.date().isoformat()
    estado = json.loads(ESTADO.read_text(encoding="utf-8")) if ESTADO.exists() else {}

    if not forzar:
        if not datos.get("activo"):
            print("Resumen desactivado en ParkingBot.")
            return
        if ahora.isoweekday() not in datos.get("dias", []):
            print("Hoy no es un día marcado.")
            return
        try:
            h, m = (int(x) for x in str(datos["hora"]).split(":")[:2])
        except (KeyError, ValueError):
            sys.exit("La hora del resumen en datos.json no es válida.")
        tarde = (ahora - dt.datetime.combine(ahora.date(), dt.time(h, m), tzinfo=ahora.tzinfo)).total_seconds()
        if tarde < 0:
            print("Aún no es la hora.")
            return
        if tarde > MAX_TARDE_S:
            print("Pasó la hora hace demasiado: hoy no se envía.")
            return
        if estado.get("ultimo") == hoy:
            print("Ya se envió hoy.")
            return

    enviar(construir(datos, ahora, forzar))
    print("Mensaje enviado.")
    if not forzar:
        ESTADO.write_text(json.dumps({"ultimo": hoy}), encoding="utf-8")


if __name__ == "__main__":
    main()
