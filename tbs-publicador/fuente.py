#!/usr/bin/env python3
"""Bot de palabra clave de TBS Destilados (copia del bot de FUENTE de E&D).

Revisa los comentarios de las publicaciones que tienen regla en fuente.json.
Si alguien comenta la palabra clave (por defecto CATÁLOGO), le manda por DM el mensaje de esa
publicación (respuesta privada de Instagram: una por comentario, hasta 7 días después).

fuente.json:
{
  "modo": "prueba" | "activo",       # en prueba solo registra a quién le escribiría
  "reglas": [
    {"codigo": "Dgjc5BVxNkf", "tema": "...", "palabra": "CATÁLOGO", "mensaje": "Hola {nombre}, ..."}
  ]
}
Registro: fuente_registro.json (ids de comentarios ya atendidos + resultado).
"""
import datetime as dt
import json
import os
import pathlib
import re
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

API = os.environ.get("GRAPH_VERSION", "v25.0")
GRAPH = f"https://graph.facebook.com/{API}"
TOKEN = os.environ["IG_TOKEN"]
IG_ID = os.environ["IG_USER_ID"]
PAGE_ID = os.environ["FB_PAGE_ID"]
RAIZ = pathlib.Path(__file__).resolve().parent
CONFIG = RAIZ / "fuente.json"
REGISTRO = RAIZ / "fuente_registro.json"
PLAZO = dt.timedelta(days=7) - dt.timedelta(hours=1)  # margen antes del límite de Meta


def llamar(metodo, url, datos=None, token=TOKEN):
    h = {"Authorization": f"Bearer {token}"}
    cuerpo = None
    if datos is not None:
        cuerpo = json.dumps(datos).encode()
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=cuerpo, headers=h, method=metodo)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{metodo} {url.split('?')[0]} -> {e.code}: {e.read().decode(errors='replace')}") from None


def todas(url, token=TOKEN, maximo=500):
    out = []
    while url and len(out) < maximo:
        r = llamar("GET", url, token=token)
        out += r.get("data", [])
        url = r.get("paging", {}).get("next")
    return out


def normal(s):
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


def pide(texto, palabra):
    return re.search(rf"(?<![a-z0-9]){re.escape(normal(palabra))}(?![a-z0-9])", normal(texto)) is not None


def codigo(permalink):
    m = re.search(r"/(?:reel|p|tv)/([^/?#]+)", permalink or "")
    return m.group(1) if m else None


def main():
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    reglas = {r["codigo"]: r for r in cfg.get("reglas", []) if r.get("codigo")}
    por_caption = [r for r in cfg.get("reglas", []) if not r.get("codigo") and r.get("caption_contiene")]
    modo = cfg.get("modo", "prueba")
    reg = json.loads(REGISTRO.read_text(encoding="utf-8")) if REGISTRO.exists() else {}
    ahora = dt.datetime.now(dt.timezone.utc)
    if not reglas and not por_caption:
        print("Sin reglas en fuente.json")
        return

    mio = llamar("GET", f"{GRAPH}/{IG_ID}?fields=username")["username"]
    page_token = llamar("GET", f"{GRAPH}/{PAGE_ID}?fields=access_token")["access_token"]
    medios = todas(f"{GRAPH}/{IG_ID}/media?fields=id,permalink,timestamp,caption&limit=50", maximo=100)
    errores = 0
    for m in medios:
        cod = codigo(m.get("permalink"))
        regla = reglas.get(cod)
        if not regla:  # reglas preparadas antes de publicar: se reconocen por una frase del caption
            regla = next((r for r in por_caption if normal(r["caption_contiene"]) in normal(m.get("caption"))), None)
            if regla:
                regla = {**regla, "codigo": cod}
        if not regla:
            continue
        comentarios = todas(f"{GRAPH}/{m['id']}/comments?fields=id,text,username,timestamp&limit=50")
        nuevos = 0
        for c in comentarios:
            cid = c["id"]
            previo = reg.get(cid, {})
            intentos = previo.get("intentos", 1 if previo.get("estado") == "error" else 0)
            if (previo and (previo.get("estado") != "error" or intentos >= 12)) \
                    or c.get("username") == mio or not pide(c.get("text"), regla.get("palabra", "CATÁLOGO")):
                continue  # ya atendido, o error reintentado 12 veces (~1 hora)
            cuando = dt.datetime.strptime(c["timestamp"], "%Y-%m-%dT%H:%M:%S%z")
            base = {"post": regla["codigo"], "usuario": c.get("username"), "comentario": c.get("text"),
                    "fecha_comentario": c["timestamp"], "revisado": ahora.isoformat()}
            if ahora - cuando > PLAZO:
                reg[cid] = {**base, "estado": "fuera_de_plazo"}
                continue
            texto = regla["mensaje"].replace("{nombre}", f"@{c.get('username')}" if c.get("username") else "")
            nuevos += 1
            if modo != "activo":
                reg[cid] = {**base, "estado": "prueba_no_enviado"}
                print(f"  [prueba] le escribiría a @{c.get('username')} ({regla['codigo']})")
                continue
            cuerpo_dm = {"recipient": {"comment_id": cid}, "message": {"text": texto}}
            try:
                try:
                    llamar("POST", f"{GRAPH}/{IG_ID}/messages", cuerpo_dm, token=page_token)
                except Exception as e1:  # respaldo: envío por la página de Facebook vinculada
                    print(f"  · vía IG falló ({str(e1)[:120]}); intento vía página")
                    llamar("POST", f"{GRAPH}/{PAGE_ID}/messages", cuerpo_dm, token=page_token)
                reg[cid] = {**base, "estado": "enviado"}
                print(f"  ✓ DM a @{c.get('username')} ({regla['codigo']})")
            except Exception as e:
                errores += 1
                reg[cid] = {**base, "estado": "error", "intentos": intentos + 1, "error": str(e)[:500]}
                print(f"  ✗ @{c.get('username')}: {e}")
        print(f"· {regla['codigo']} ({regla.get('tema', '')}): {len(comentarios)} comentarios, {nuevos} pidieron la palabra clave")
    REGISTRO.write_text(json.dumps(reg, ensure_ascii=False, indent=2), encoding="utf-8")
    sys.exit(1 if errores else 0)


if __name__ == "__main__":
    main()
