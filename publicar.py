#!/usr/bin/env python3
"""Publicador de TBS Destilados (@tbsdestilados) en Instagram (API Graph, inicio de sesión de Facebook).
Copia adaptada de ed-publicador (Economía & Democracia).

Recorre cola/<pieza>/post.json y publica las que ya tengan su hora.
Solo usa la biblioteca estándar de Python.

post.json:
{
  "tipo": "reel" | "imagen" | "carrusel" | "historia",
  "caption": "texto...",
  "archivos": ["video.mp4"]            # o ["1.jpg","2.jpg",...] para carrusel
  "publicar_en": "2026-12-06T18:30:00-05:00",   # opcional; sin esto sale ya
  "portada_ms": 1500                    # opcional, solo reels: milisegundo de la portada
}
"tipo": "historia" publica una historia de imagen (1080x1920, JPEG, un solo archivo, sin caption ni stickers),
igual que ed-publicador. Las leyendas legales van dentro de la imagen; post.json debe traer
"leyendas_en_imagen": true para confirmarlo, porque una historia no tiene caption que revisar.
Al publicar escribe cola/<pieza>/publicado.json y borra los archivos de medios.
"""
import datetime as dt
import json
import os
import pathlib
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API = os.environ.get("GRAPH_VERSION", "v25.0")
GRAPH = f"https://graph.facebook.com/{API}"
RUPLOAD = f"https://rupload.facebook.com/ig-api-upload/{API}"
TOKEN = os.environ["IG_TOKEN"]
IG_ID = os.environ["IG_USER_ID"]
REPO = os.environ["GITHUB_REPOSITORY"]
RAMA = os.environ.get("GITHUB_REF_NAME", "main")
RAIZ = pathlib.Path(__file__).resolve().parent
COLA = RAIZ / "cola"
# Publicidad de licores en Colombia (Ley 30 de 1986 art. 16 y Ley 124 de 1994): sin estas frases la pieza no sale.
LEYENDAS = [
    "El exceso de alcohol es perjudicial para la salud",
    "Prohíbase el expendio de bebidas embriagantes a menores de edad",
]


def llamar(metodo, url, datos=None, headers=None, cuerpo=None):
    h = {"Authorization": f"Bearer {TOKEN}"}
    h.update(headers or {})
    if datos is not None:
        cuerpo = urllib.parse.urlencode(datos).encode()
        h["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=cuerpo, headers=h, method=metodo)
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        detalle = e.read().decode(errors="replace")
        raise RuntimeError(f"{metodo} {url.split('?')[0]} -> {e.code}: {detalle}") from None


def url_publica(ruta):
    rel = ruta.relative_to(RAIZ).as_posix()
    return f"https://raw.githubusercontent.com/{REPO}/{RAMA}/{urllib.parse.quote(rel)}"


def esperar_contenedor(cid, limite=600):
    t0 = time.time()
    while True:
        st = llamar("GET", f"{GRAPH}/{cid}?fields=status_code,status")
        code = st.get("status_code")
        print(f"   contenedor {cid}: {code}")
        if code == "FINISHED":
            return
        if code in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram rechazó el medio: {st}")
        if time.time() - t0 > limite:
            raise RuntimeError(f"Tiempo agotado esperando el contenedor {cid}: {st}")
        time.sleep(10)


def contenedor_reel(video, caption, portada_ms=None):
    datos = {"media_type": "REELS", "upload_type": "resumable", "caption": caption, "share_to_feed": "true"}
    if portada_ms is not None:
        datos["thumb_offset"] = str(portada_ms)
    cid = llamar("POST", f"{GRAPH}/{IG_ID}/media", datos)["id"]
    cuerpo = video.read_bytes()
    llamar("POST", f"{RUPLOAD}/{cid}", headers={
        "Authorization": f"OAuth {TOKEN}", "offset": "0", "file_size": str(len(cuerpo)),
        "Content-Type": "application/octet-stream"}, cuerpo=cuerpo)
    return cid


def contenedor_imagen(img, caption=None, en_carrusel=False, historia=False):
    datos = {"image_url": url_publica(img)}
    if historia:
        datos["media_type"] = "STORIES"
    elif en_carrusel:
        datos["is_carousel_item"] = "true"
    else:
        datos["caption"] = caption
    return llamar("POST", f"{GRAPH}/{IG_ID}/media", datos)["id"]


def publicar(pieza):
    post = json.loads((pieza / "post.json").read_text(encoding="utf-8"))
    tipo, caption = post["tipo"], post.get("caption", "")
    if tipo == "historia":
        if not post.get("leyendas_en_imagen") and not post.get("sin_alcohol"):
            raise RuntimeError('Historia sin "leyendas_en_imagen": true; confirme que la imagen lleva las leyendas legales')
        if len(post["archivos"]) != 1:
            raise RuntimeError("Una historia lleva un solo archivo")
    else:
        faltan = [l for l in LEYENDAS if l.lower() not in caption.lower()]
        if faltan and not post.get("sin_alcohol"):
            raise RuntimeError(f"Al caption le faltan las leyendas legales: {faltan}")
    archivos = [pieza / a for a in post["archivos"]]
    for a in archivos:
        if not a.exists():
            raise RuntimeError(f"Falta el archivo {a.name}")
    if tipo == "historia":
        cid = contenedor_imagen(archivos[0], historia=True)
    elif tipo == "reel":
        cid = contenedor_reel(archivos[0], caption, post.get("portada_ms"))
    elif tipo == "imagen":
        cid = contenedor_imagen(archivos[0], caption)
    elif tipo == "carrusel":
        if not 2 <= len(archivos) <= 10:
            raise RuntimeError("Un carrusel lleva de 2 a 10 imágenes")
        hijos = [contenedor_imagen(a, en_carrusel=True) for a in archivos]
        for h in hijos:
            esperar_contenedor(h)
        cid = llamar("POST", f"{GRAPH}/{IG_ID}/media", {
            "media_type": "CAROUSEL", "children": ",".join(hijos), "caption": caption})["id"]
    else:
        raise RuntimeError(f"Tipo desconocido: {tipo}")
    esperar_contenedor(cid)
    media_id = llamar("POST", f"{GRAPH}/{IG_ID}/media_publish", {"creation_id": cid})["id"]
    info = llamar("GET", f"{GRAPH}/{media_id}?fields=permalink,timestamp")
    return {"media_id": media_id, **info}


def agregar_regla_fuente(post, permalink, nombre):
    """Si post.json trae "dm_fuente", deja lista la regla del bot de palabra clave para esa publicación."""
    import re
    mensaje = post.get("dm_fuente")
    m = re.search(r"/(?:reel|p|tv)/([^/?#]+)", permalink or "")
    if not mensaje or not m:
        return
    ruta = RAIZ / "fuente.json"
    cfg = json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else {"modo": "prueba", "reglas": []}
    if any(r["codigo"] == m.group(1) for r in cfg["reglas"]):
        return
    cfg["reglas"].append({"codigo": m.group(1), "tema": post.get("tema", nombre),
                          "palabra": post.get("palabra_clave", "CATÁLOGO"), "mensaje": mensaje})
    ruta.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def vencida(post, ahora):
    cuando = post.get("publicar_en")
    return not cuando or dt.datetime.fromisoformat(cuando) <= ahora


def main():
    ahora = dt.datetime.now(dt.timezone.utc)
    fallos = 0
    for pieza in sorted(p for p in COLA.glob("*") if (p / "post.json").exists()):
        if (pieza / "publicado.json").exists() or (pieza / "error.json").exists():
            continue
        post = json.loads((pieza / "post.json").read_text(encoding="utf-8"))
        if not vencida(post, ahora):
            print(f"· {pieza.name}: programada para {post['publicar_en']}")
            continue
        print(f"→ Publicando {pieza.name} ({post['tipo']})")
        try:
            res = publicar(pieza)
            (pieza / "publicado.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
            for a in post["archivos"]:
                (pieza / a).unlink(missing_ok=True)
            agregar_regla_fuente(post, res.get("permalink"), pieza.name)
            print(f"   ✓ {res.get('permalink')}")
        except Exception as e:  # una pieza fallida no frena las demás
            fallos += 1
            (pieza / "error.json").write_text(json.dumps({"error": str(e), "cuando": ahora.isoformat()},
                                                         ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"   ✗ {e}")
    sys.exit(1 if fallos else 0)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "verificar":
        print(json.dumps(llamar("GET", f"{GRAPH}/me?fields=id,name"), ensure_ascii=False))
        print(json.dumps(llamar("GET", f"{GRAPH}/{IG_ID}?fields=username,followers_count,media_count"), ensure_ascii=False))
        print(json.dumps(llamar("GET", f"{GRAPH}/{IG_ID}/content_publishing_limit?fields=config,quota_usage"), ensure_ascii=False))
    else:
        main()
