"""Agente del computador (mismo de «resumen junior», sirve para cualquier app que lea la rama «datos»).

Qué hace: cuando alguien pulsa «🔄 Actualizar datos desde el computador» en la app, este
programa (que debe estar abierto en tu computador) toma los archivos más recientes de tus
carpetas y los sube a GitHub, a una rama aparte llamada «datos» (así no reinicia la app).
La app los lee de ahí y los muestra.

Uso:
    python agente_pc.py            queda escuchando las solicitudes de la app
    python agente_pc.py --ahora    sube los archivos ya, sin esperar una solicitud
Solo usa la librería estándar de Python (no hay que instalar nada más).
"""
import base64
import datetime
import glob
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

AQUI = Path(__file__).resolve().parent
CONFIG = AQUI / "agente_config.json"
ESTADO = AQUI / ".agente_estado.json"
RUTA = "datos_publicados"

EJEMPLO = {
    "repo": "TU_USUARIO/TU_REPOSITORIO",
    "token": "github_pat_PEGA_AQUI_TU_TOKEN",
    "rama": "datos",
    "api": "https://api.github.com",
    "intervalo_segundos": 20,
    "modo": "archivos",
    "proyecto": "MODERNIZACION_2026",
    "region": "R4",
    "archivos": {
        "rf": r"C:\Users\TU_USUARIO\Documents\exports\rf*.xls",
        "baseline": r"C:\Users\TU_USUARIO\Documents\exports\BaseLine*.xls",
        "concepto": r"C:\Users\TU_USUARIO\Documents\exports\concepto_tss*.xls",
        "crono": r"C:\Users\TU_USUARIO\Documents\exports\Crono_centro*.xlsx",
        "sitios": r"C:\Users\TU_USUARIO\Documents\exports\sitios*.csv",
    },
}


def log(*a):
    print(datetime.datetime.now().strftime("%H:%M:%S"), *a, flush=True)


def cargar_config():
    if not CONFIG.exists():
        CONFIG.write_text(json.dumps(EJEMPLO, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Creé el archivo {CONFIG.name}. Ábrelo, pon tu repositorio, tu token y las "
              "rutas de tus archivos, y vuelve a ejecutar el agente.")
        sys.exit(1)
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    if "TU_USUARIO" in cfg.get("repo", "") or "PEGA_AQUI" in cfg.get("token", ""):
        print(f"Falta completar {CONFIG.name} (repositorio y token).")
        sys.exit(1)
    return cfg


class GitHub:
    def __init__(self, cfg):
        self.cfg = cfg
        self.base = f"{cfg.get('api', 'https://api.github.com')}/repos/{cfg['repo']}"

    def _pedir(self, metodo, ruta, cuerpo=None, crudo=False, ref=True):
        url = f"{self.base}/{ruta}".rstrip("/")
        if ref and metodo == "GET" and ruta.startswith("contents/"):
            url += f"?ref={self.cfg['rama']}"
        datos = json.dumps(cuerpo).encode("utf-8") if cuerpo is not None else None
        req = urllib.request.Request(url, data=datos, method=metodo, headers={
            "Authorization": f"Bearer {self.cfg['token']}",
            "Accept": "application/vnd.github.raw+json" if crudo else "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "agente-pc",
            "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise RuntimeError(f"GitHub respondió {e.code}: {e.read()[:200]!r}") from e

    def leer(self, ruta):
        return self._pedir("GET", f"contents/{ruta}", crudo=True)

    def escribir(self, ruta, datos: bytes, mensaje):
        actual = self._pedir("GET", f"contents/{ruta}")
        cuerpo = {"message": mensaje, "content": base64.b64encode(datos).decode(),
                  "branch": self.cfg["rama"]}
        if actual:
            cuerpo["sha"] = json.loads(actual).get("sha")
        self._pedir("PUT", f"contents/{ruta}", cuerpo)

    def asegurar_rama(self):
        if self._pedir("GET", f"git/ref/heads/{self.cfg['rama']}", ref=False):
            return
        info = self._pedir("GET", "", ref=False)
        if info is None:
            raise RuntimeError(f"GitHub no encuentra el repositorio «{self.cfg['repo']}». Revisa «repo» en "
                               "agente_config.json y que el token tenga acceso a ese repositorio.")
        base = json.loads(info).get("default_branch", "main")
        ref = self._pedir("GET", f"git/ref/heads/{base}", ref=False)
        if ref is None:
            raise RuntimeError(f"No encontré la rama «{base}» en «{self.cfg['repo']}».")
        sha = json.loads(ref)["object"]["sha"]
        self._pedir("POST", "git/refs", {"ref": f"refs/heads/{self.cfg['rama']}", "sha": sha})
        log(f"Creé la rama «{self.cfg['rama']}» en GitHub.")


def estado():
    try:
        return json.loads(ESTADO.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def guardar_estado(e):
    ESTADO.write_text(json.dumps(e), encoding="utf-8")


def mas_reciente(patron):
    # Se ignoran los temporales que crea Excel mientras el archivo está abierto (~$nombre.xlsx)
    patron = os.path.expandvars(patron)
    if not os.path.isabs(patron):  # ruta relativa: se busca desde la carpeta del agente
        patron = str(AQUI / patron)
    archivos = [f for f in glob.glob(patron)
                if os.path.isfile(f) and not os.path.basename(f).startswith("~$")]
    return max(archivos, key=os.path.getmtime) if archivos else None


def subir_archivos(gh, cfg, solicitud_id):
    gh.asegurar_rama()
    try:
        meta = json.loads(gh.leer(f"{RUTA}/meta.json") or b"{}")
    except Exception:  # noqa: BLE001
        meta = {}
    meta.setdefault("archivos", {})
    meta.setdefault("versiones", {})
    meta["origen"] = {}
    meta.setdefault("subidos", {})
    for clave, patron in cfg.get("archivos", {}).items():
        if clave == "sitios" and meta.get("sitios_manual"):
            log("  · sitios: la lista se administra desde la app (pegando nombres); no la reemplazo con el archivo del PC.")
            continue
        ruta = mas_reciente(patron)
        if not ruta:
            log(f"  · {clave}: no encontré archivos con «{patron}»")
            continue
        datos = Path(ruta).read_bytes()
        huella = hashlib.sha1(datos).hexdigest()[:10]
        guardado = f"{clave}{Path(ruta).suffix.lower() or '.dat'}"
        mod = datetime.datetime.fromtimestamp(os.path.getmtime(ruta)).strftime("%d/%m/%Y %H:%M")
        meta["origen"][clave] = {"archivo": os.path.basename(ruta), "modificado": mod}
        if meta["versiones"].get(clave) == huella and meta["archivos"].get(clave) == guardado:
            log(f"  · {clave}: sin cambios ({os.path.basename(ruta)}, {mod})")
            continue
        log(f"  · {clave}: subiendo {os.path.basename(ruta)} ({len(datos) / 1e6:.1f} MB)…")
        gh.escribir(f"{RUTA}/{guardado}", datos, f"Actualización: {guardado}")
        meta["subidos"][clave] = datetime.datetime.now().strftime("%d/%m/%Y %H:%M")
        meta["archivos"][clave] = guardado
        meta["versiones"][clave] = huella
    for k in ("modo", "proyecto", "region"):
        if cfg.get(k):
            meta[k] = cfg[k]
    meta["publicado"] = datetime.datetime.now().strftime("%d/%m/%Y %H:%M")
    if solicitud_id:
        meta["solicitud"] = solicitud_id
    gh.escribir(f"{RUTA}/meta.json", json.dumps(meta, ensure_ascii=False, indent=1).encode("utf-8"),
                "Datos publicados")
    log("Listo: datos publicados.")


def main():
    cfg = cargar_config()
    gh = GitHub(cfg)
    if "--ahora" in sys.argv:
        subir_archivos(gh, cfg, None)
        return
    log(f"Agente listo. Esperando solicitudes de la app (cada {cfg.get('intervalo_segundos', 20)} s). "
        "Deja esta ventana abierta; Ctrl+C para cerrar.")
    est = estado()
    while True:
        try:
            crudo = gh.leer(f"{RUTA}/solicitud.json")
            sid = json.loads(crudo).get("id") if crudo else None
            if sid and sid != est.get("ultimo"):
                log(f"Solicitud {sid}: subiendo los archivos más recientes…")
                subir_archivos(gh, cfg, sid)
                est["ultimo"] = sid
                guardar_estado(est)
        except KeyboardInterrupt:
            raise
        except Exception as e:  # noqa: BLE001
            log(f"Aviso: {e} (reintento)")
        if "--una-vez" in sys.argv:
            return
        time.sleep(int(cfg.get("intervalo_segundos", 20)))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nAgente cerrado.")
