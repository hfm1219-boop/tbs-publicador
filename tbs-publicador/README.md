# tbs-publicador

Publica en Instagram (@tbsdestilados) lo que Claude deja en `cola/`. Es una copia de `ed-publicador` (Economía & Democracia) con tres cambios: los ids de la cuenta van como variables y no en el código, el caption debe llevar las leyendas legales de licores, y el bot responde a la palabra CATÁLOGO en lugar de FUENTE.

## Cómo funciona
1. Claude crea `cola/<fecha>_<tema>/` con `post.json` y el medio (MP4 para reels, JPG para imagen o carrusel).
2. GitHub Actions corre cada 10 minutos (y al subir una pieza). Si `publicar_en` ya pasó, publica.
3. Deja `publicado.json` con el enlace, o `error.json` con el motivo, y borra el medio del repositorio.
4. Después revisa los comentarios: a quien escriba la palabra clave de una publicación le manda por DM el mensaje de su regla en `fuente.json`.

## post.json
```json
{
  "tipo": "reel",
  "caption": "Texto... El exceso de alcohol es perjudicial para la salud. Prohíbase el expendio de bebidas embriagantes a menores de edad.",
  "archivos": ["reel.mp4"],
  "publicar_en": "2026-12-10T14:30:00-05:00",
  "portada_ms": 1500,
  "dm_fuente": "Hola {nombre}, este es nuestro WhatsApp de pedidos: https://wa.me/57XXXXXXXXXX",
  "palabra_clave": "CATÁLOGO"
}
```
- `tipo`: `reel`, `imagen` o `carrusel` (2 a 10 imágenes). Sin `publicar_en` sale en la siguiente corrida.
- Si el caption no trae las dos leyendas legales, la pieza no se publica y queda un `error.json`. Solo una pieza sin ninguna referencia a alcohol puede llevar `"sin_alcohol": true`.
- `dm_fuente` es opcional: si está, al publicar se crea la regla del bot para esa publicación.

## Configuración (una vez, la hace Humberto)
- Al crear el repositorio, mover `MOVER_A_github_workflows_publicar.yml` a `.github/workflows/publicar.yml` (desde la carpeta local no se pudo escribir `.github`).
- Secreto `IG_TOKEN` (Settings → Secrets and variables → Actions → Secrets): token del usuario del sistema `tbs-publicador` del portafolio de TBS en Meta.
- Variables `IG_USER_ID` y `FB_PAGE_ID` (misma pantalla, pestaña Variables).
- Probar: Actions → "Publicar en Instagram" → Run workflow → modo `verificar`.

## Notas
- Si el repositorio es público, una pieza en cola se puede ver aquí hasta que se publique. El token nunca aparece. Las imágenes tienen que estar en una URL pública porque Instagram las descarga desde `raw.githubusercontent.com`.
- Los reels se suben directo a Meta (subida reanudable).
- `fuente.json` arranca en `"modo": "prueba"`: el bot solo registra a quién le escribiría. Pasarlo a `"activo"` es decisión de Humberto.
- Para reintentar una pieza con error, borra su `error.json`.
