#!/usr/bin/env python3
"""Lector de @tbsdestilados: deja en estado/cuenta.json lo que hay en la cuenta para que Claude lo lea.

Solo lectura. No publica, no responde y no manda mensajes.
Guarda: datos del perfil, las últimas 50 publicaciones con sus métricas públicas,
los comentarios de los últimos 30 días y, si el token tiene el permiso, las métricas privadas
(alcance, guardados, compartidos, vistas). Si Meta rechaza alguna parte, la anota en "errores"
y sigue con lo demás.

Corre dentro del flujo de GitHub Actions del publicador, con el mismo token.
Para no gastar cuota ni llenar el historial de commits, lee como máximo una vez por hora
(salvo con: python3 leer.py --forzar).
Solo usa la biblioteca estándar de Python.
"""
import datetime as dt
import json
import os
import pathlib
import sys
import urllib.error
import urllib.parse
import urllib.request

API = os.environ.get("GRAPH_VERSION", "v25.0")
GRAPH = f"https://graph.facebook.com/{API}"
TOKEN = os.environ["IG_TOKEN"]
IG_ID = os.environ["IG_USER_ID"]
RAIZ = pathlib.Path(__file__).resolve().parent
SALIDA = RAIZ / "estado" / "cuenta.json"
CADA = dt.timedelta(minutes=55)
DIAS_COMENTARIOS = 30
# Métricas privadas por publicación. Se prueban en orden; si Meta rechaza una lista, se intenta la siguiente.
METRICAS = {
    "REELS": ["views,reach,saved,shares,total_interactions", "reach,saved,shares"],
    "FEED": ["views,reach,saved,shares,total_interactions", "reach,saved,shares"],
}


def llamar(ruta, params=None):
    q = dict(params or {})
    url = f"{GRAPH}/{ruta}?{urllib.parse.urlencode(q)}" if q else f"{GRAPH}/{ruta}"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {TOKEN}"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"GET {ruta} -> {e.code}: {e.read().decode(errors='replace')[:300]}") from None


def paginar(ruta, params, limite):
    datos, res = [], llamar(ruta, params)
    while True:
        datos += res.get("data", [])
        sig = res.get("paging", {}).get("next")
        if len(datos) >= limite or not sig:
            return datos[:limite]
        req = urllib.request.Request(sig, headers={"Authorization": f"Bearer {TOKEN}"})
        with urllib.request.urlopen(req, timeout=60) as r:
            res = json.loads(r.read() or b"{}")


def metricas_privadas(m, errores):
    tipo = "REELS" if m.get("media_product_type") == "REELS" else "FEED"
    ultimo = None
    for lista in METRICAS[tipo]:
        try:
            res = llamar(f"{m['id']}/insights", {"metric": lista})
            return {x["name"]: (x.get("values") or [{}])[0].get("value") for x in res.get("data", [])}
        except RuntimeError as e:
            ultimo = str(e)
    errores.append(f"métricas de {m.get('permalink', m['id'])}: {ultimo}")
    return None


def leer():
    ahora = dt.datetime.now(dt.timezone.utc)
    errores = []
    perfil = llamar(IG_ID, {"fields": "username,name,biography,website,followers_count,follows_count,media_count"})
    pubs = paginar(f"{IG_ID}/media", {
        "fields": "id,caption,media_type,media_product_type,permalink,timestamp,like_count,comments_count",
        "limit": 50}, 50)
    desde = ahora - dt.timedelta(days=DIAS_COMENTARIOS)
    sin_permiso_metricas = False
    for m in pubs:
        if not sin_permiso_metricas:
            m["metricas"] = metricas_privadas(m, errores)
            if m["metricas"] is None and "permission" in errores[-1].lower():
                sin_permiso_metricas = True  # no insistir en cada publicación
        fecha = dt.datetime.fromisoformat(m["timestamp"].replace("+0000", "+00:00"))
        if fecha >= desde and m.get("comments_count"):
            try:
                m["comentarios"] = paginar(f"{m['id']}/comments",
                                           {"fields": "id,text,timestamp,username,like_count", "limit": 50}, 200)
            except RuntimeError as e:
                errores.append(f"comentarios de {m.get('permalink', m['id'])}: {e}")
    return {
        "actualizado": ahora.isoformat(timespec="seconds"),
        "perfil": perfil,
        "publicaciones": pubs,
        "errores": errores,
    }


def main():
    forzar = "--forzar" in sys.argv
    if SALIDA.exists() and not forzar:
        previo = json.loads(SALIDA.read_text(encoding="utf-8"))
        hace = dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(previo["actualizado"])
        if hace < CADA:
            print(f"· Lectura reciente (hace {int(hace.total_seconds() // 60)} min). Nada que hacer.")
            return
    estado = leer()
    SALIDA.parent.mkdir(exist_ok=True)
    SALIDA.write_text(json.dumps(estado, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    p = estado["perfil"]
    print(f"✓ @{p.get('username')}: {p.get('followers_count')} seguidores, "
          f"{len(estado['publicaciones'])} publicaciones leídas, {len(estado['errores'])} avisos")
    for e in estado["errores"]:
        print(f"   ! {e}")


if __name__ == "__main__":
    main()
