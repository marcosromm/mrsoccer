"""Publica en Instagram lo que hay en instagram/cola cuando llega su hora.

Uso: python instagram/publicar.py comprobar | publicar
La clave se lee del secreto INSTAGRAM_TOKEN y nunca se imprime.
Cada pieza se anota en instagram/publicado.json ANTES de publicarse, para que
un fallo a medias no pueda subirla dos veces.
"""
import datetime as dt, json, os, pathlib, subprocess, sys, time
import urllib.error, urllib.parse, urllib.request

GRAPH = os.environ.get("GRAPH", "https://graph.facebook.com/v27.0")
WEB = os.environ.get("WEB", "https://marcosromm.github.io/mrsoccer")
TOKEN = os.environ.get("INSTAGRAM_TOKEN", "").strip()
PAUSA = float(os.environ.get("PAUSA", "20"))
RAIZ = pathlib.Path(__file__).resolve().parent
REGISTRO = RAIZ / "publicado.json"
MARGEN = dt.timedelta(hours=12)  # si se retrasa mas, no se publica fuera de su momento


class Fallo(Exception):
    pass


def api(metodo, ruta, **datos):
    cuerpo = urllib.parse.urlencode(datos)
    url = f"{GRAPH}/{ruta}" + (f"?{cuerpo}" if metodo == "GET" and cuerpo else "")
    pet = urllib.request.Request(url, method=metodo, data=cuerpo.encode() if metodo == "POST" else None,
                                 headers={"Authorization": f"Bearer {TOKEN}"})
    try:
        with urllib.request.urlopen(pet, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            err = json.load(e).get("error", {})
            texto = f"{err.get('message', '')} (código {err.get('code')})"
        except ValueError:
            texto = f"HTTP {e.code}"
        raise Fallo(texto.replace(TOKEN, "***")) from None
    except urllib.error.URLError as e:
        raise Fallo(f"sin conexión con Meta: {e.reason}") from None


def cuenta():
    lista = api("GET", "me/assigned_instagram_accounts", fields="id,username").get("data", [])
    if len(lista) != 1:
        raise Fallo(f"la clave da acceso a {len(lista)} cuentas de Instagram y tiene que ser a 1")
    return lista[0]


def esperar(contenedor):
    for _ in range(30):
        estado = api("GET", contenedor, fields="status_code").get("status_code")
        if estado == "FINISHED":
            return
        if estado in ("ERROR", "EXPIRED"):
            raise Fallo(f"Meta no ha podido procesar el archivo ({estado})")
        time.sleep(PAUSA)
    raise Fallo("Meta tarda demasiado en procesar el archivo")


def preparar(ig, pieza):
    urls = [f"{WEB}/instagram/media/{urllib.parse.quote(a)}" for a in pieza["archivos"]]
    pie = pieza["pie"]
    if pieza["tipo"] == "reel":
        extra = {"cover_url": f"{WEB}/instagram/media/{urllib.parse.quote(pieza['portada'])}"} if pieza.get("portada") else {}
        c = api("POST", f"{ig}/media", media_type="REELS", video_url=urls[0], caption=pie, **extra)["id"]
    elif len(urls) == 1:
        c = api("POST", f"{ig}/media", image_url=urls[0], caption=pie)["id"]
    else:
        hijos = [api("POST", f"{ig}/media", image_url=u, is_carousel_item="true")["id"] for u in urls]
        for h in hijos:
            esperar(h)
        c = api("POST", f"{ig}/media", media_type="CAROUSEL", children=",".join(hijos), caption=pie)["id"]
    esperar(c)
    return c


def validar(p):
    if p.get("aprobado") is not True:
        return "no está aprobada"
    if p.get("tipo") not in ("carrusel", "foto", "reel"):
        return "tipo desconocido"
    n = len(p.get("archivos", []))
    if not (n == 1 if p["tipo"] != "carrusel" else 2 <= n <= 10):
        return "número de archivos incorrecto"
    for a in p["archivos"] + ([p["portada"]] if p.get("portada") else []):
        if not (RAIZ / "media" / a).is_file():
            return f"falta el archivo {a}"
        if not a.lower().endswith((".mp4",) if p["tipo"] == "reel" and a == p["archivos"][0] else (".jpg", ".jpeg")):
            return f"formato no válido: {a}"
    if len(p.get("pie", "")) > 2200:
        return "pie de foto demasiado largo"
    if dt.datetime.fromisoformat(p["cuando"]).tzinfo is None:
        return "la hora no lleva zona horaria"
    return None


def leer():
    return json.loads(REGISTRO.read_text("utf-8")) if REGISTRO.exists() else {}


def anotar(reg, clave, **datos):
    reg[clave] = {**reg.get(clave, {}), **datos}
    REGISTRO.write_text(json.dumps(reg, ensure_ascii=False, indent=1) + "\n", "utf-8")
    if os.environ.get("SIN_GIT"):
        return
    git = lambda *a: subprocess.run(["git", *a], check=True)
    git("add", str(REGISTRO))
    git("commit", "-qm", f"Instagram: {clave} {datos.get('estado')}")
    git("pull", "-q", "--rebase")
    git("push", "-q")


def publicar():
    ahora, reg, fallos = dt.datetime.now(dt.timezone.utc), leer(), 0
    toca = []
    for f in sorted((RAIZ / "cola").glob("*.json")):
        if f.stem in reg:
            continue
        p = json.loads(f.read_text("utf-8"))
        motivo = validar(p)
        if motivo:
            print(f"✗ {f.stem}: {motivo}")
            fallos += motivo != "no está aprobada"
            continue
        cuando = dt.datetime.fromisoformat(p["cuando"])
        if cuando > ahora:
            continue
        if ahora - cuando > MARGEN:
            anotar(reg, f.stem, estado="caducada")
            print(f"✗ {f.stem}: se pasó la hora y no se ha publicado")
            fallos += 1
            continue
        toca.append((cuando, f.stem, p))
    if not toca:
        print("Nada que publicar ahora.")
        return fallos
    ig = cuenta()["id"]
    for _, clave, p in sorted(toca, key=lambda x: x[0]):
        try:
            c = preparar(ig, p)
        except Fallo as e:
            print(f"✗ {clave}: {e}. Se reintentará en la próxima pasada.")
            fallos += 1
            continue
        anotar(reg, clave, estado="enviando")
        try:
            media = api("POST", f"{ig}/media_publish", creation_id=c)["id"]
        except Fallo as e:
            anotar(reg, clave, estado="revisar", detalle=str(e))
            print(f"✗ {clave}: {e}. Mira en Instagram si ha salido.")
            fallos += 1
            continue
        anotar(reg, clave, estado="publicada", id=media, fecha=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"))
        print(f"✓ {clave} publicada")
    return fallos


if __name__ == "__main__":
    modo = sys.argv[1] if len(sys.argv) > 1 else "comprobar"
    if not TOKEN:
        print("Todavía no está guardado el secreto INSTAGRAM_TOKEN.")
        sys.exit(1 if modo == "comprobar" else 0)
    try:
        if modo == "comprobar":
            print(f"✓ Conectado con @{cuenta()['username']}. No se ha publicado nada.")
        else:
            sys.exit(1 if publicar() else 0)
    except Fallo as e:
        print(f"✗ {e}")
        sys.exit(1)
