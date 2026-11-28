"""Servicio de etiquetas de Dilan Home: imprime en la TSC por red desde cualquier equipo de la wifi del local.

Se deja corriendo en una PC del local que esté siempre prendida (ver tools/LEEME_etiquetas.md).
  - POST /imprimir  {"sku","nombre","efectivo","copias"}  -> arma la etiqueta 50x25 y la manda a la TSC (IP:9100)
  - GET  /estado                                          -> dice si la impresora responde
  - GET  /                                                -> el catálogo (index.html), para abrirlo desde el celular y
                                                             imprimir sin que el navegador bloquee el pedido (mezcla http/https)

Uso:  py tools/servidor_etiquetas.py [--ip 192.168.68.50] [--puerto 8765]
Solo atiende equipos de la red local (192.168.x.x, 10.x.x.x, 172.16-31.x.x) y la propia PC.
"""
import argparse, datetime, ipaddress, json, os, socket, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import imprimir_etiquetas as etq  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ESTATICOS = {  # lo único que se sirve del repo
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/logo.webp": ("logo.webp", "image/webp"),
    "/tiendanube.json": ("tiendanube.json", "application/json; charset=utf-8"),
}
MAX_COPIAS = 200
MAX_BODY = 4096
IMPRESORA_IP = os.environ.get("ETQ_IP", "192.168.68.50")
candado = threading.Lock()  # un trabajo por vez, para que no se mezclen los de dos celulares


def ip_local():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))  # no manda nada; solo elige la placa de red
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def impresora_responde(ip, timeout=2):
    try:
        socket.create_connection((ip, etq.PUERTO_TSC), timeout=timeout).close()
        return True
    except OSError:
        return False


def validar(d):
    sku = str(d.get("sku", "")).strip().upper()
    nombre = " ".join(str(d.get("nombre", "")).upper().split())
    try:
        efectivo = int(round(float(d.get("efectivo"))))
        copias = int(d.get("copias", 1))
    except (TypeError, ValueError):
        raise ValueError("Datos inválidos.")
    if not sku or len(sku) > 30:
        raise ValueError("Falta el SKU.")
    if not nombre or len(nombre) > 60:
        raise ValueError("Falta el nombre de la etiqueta.")
    if efectivo <= 0:
        raise ValueError("El producto no tiene precio.")
    if not 1 <= copias <= MAX_COPIAS:
        raise ValueError(f"La cantidad tiene que estar entre 1 y {MAX_COPIAS}.")
    return {"sku": sku, "nombre": nombre, "efectivo": efectivo, "copias": copias}


class Handler(BaseHTTPRequestHandler):
    server_version = "EtiquetasDilan"

    def log_message(self, fmt, *args):
        print(f"[{datetime.datetime.now():%H:%M:%S}] {self.client_address[0]} {fmt % args}")

    def _cors(self):
        # El catálogo de GitHub Pages (https) puede llamar a 127.0.0.1 desde la misma PC del servicio.
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Private-Network", "true")

    def _json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self._cors()
        self.end_headers()
        self.wfile.write(body)

    def _permitido(self):
        try:
            ip = ipaddress.ip_address(self.client_address[0])
        except ValueError:
            return False
        return ip.is_private or ip.is_loopback

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_GET(self):
        if not self._permitido():
            return self._json(403, {"ok": False, "error": "Solo se imprime desde la red del local."})
        ruta = self.path.split("?")[0]
        if ruta == "/estado":
            return self._json(200, {"ok": True, "impresora": self.server.ip, "conectada": impresora_responde(self.server.ip)})
        if ruta in ESTATICOS:
            nombre, tipo = ESTATICOS[ruta]
            try:
                with open(os.path.join(RAIZ, nombre), "rb") as f:
                    datos = f.read()
            except OSError:
                return self._json(404, {"ok": False, "error": f"No está {nombre} junto al servicio."})
            self.send_response(200)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(datos)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(datos)
            return
        self._json(404, {"ok": False, "error": "No existe."})

    def do_POST(self):
        if not self._permitido():
            return self._json(403, {"ok": False, "error": "Solo se imprime desde la red del local."})
        if self.path.split("?")[0] != "/imprimir":
            return self._json(404, {"ok": False, "error": "No existe."})
        try:
            largo = int(self.headers.get("Content-Length", "0"))
            if not 0 < largo <= MAX_BODY:
                raise ValueError("Pedido inválido.")
            item = validar(json.loads(self.rfile.read(largo).decode("utf-8")))
        except (ValueError, UnicodeDecodeError) as e:
            return self._json(400, {"ok": False, "error": str(e) or "Pedido inválido."})
        hoy = datetime.date.today()
        img = etq.render(item, f"{hoy.day}/{hoy.month}/{hoy.year}")
        try:
            with candado:
                etq.send_tcp(self.server.ip, etq.tspl(img, item["copias"]))
        except OSError as e:
            print(f"  ! no se pudo hablar con la impresora {self.server.ip}: {e}")
            return self._json(502, {"ok": False, "error": f"No responde la impresora ({self.server.ip}). Revisá que esté prendida y conectada a la red."})
        print(f"  imprimió {item['copias']} x {item['sku']} ({item['nombre']})")
        self._json(200, {"ok": True, "copias": item["copias"]})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ip", default=IMPRESORA_IP, help="IP de la TSC en la red")
    ap.add_argument("--puerto", type=int, default=8765)
    a = ap.parse_args()
    srv = ThreadingHTTPServer(("0.0.0.0", a.puerto), Handler)
    srv.ip = a.ip
    print(f"Servicio de etiquetas Dilan Home -> impresora {a.ip}:{etq.PUERTO_TSC} "
          f"({'responde' if impresora_responde(a.ip) else 'NO responde por ahora'})")
    print(f"Desde cualquier celular o PC de la wifi del local abrí:  http://{ip_local()}:{a.puerto}/")
    print("Dejá esta ventana abierta. Ctrl+C para cerrar.")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
