"""Imprime etiquetas Dilan Home 50x25 mm en la TSC TTP-244CE (TSPL).

Se puede mandar por red (TCP 9100, impresora con IP) o por el spooler de Windows (USB).

Uso:
  python imprimir_etiquetas.py items.json [--ip 192.168.68.50] [--fecha 15/10/2026] [--preview carpeta] [--no-print]
  python imprimir_etiquetas.py calibrar [--ip 192.168.68.50]

items.json: [{"sku":"ECO-0020","nombre":"FUNDAS 50X50 + RELLENO","efectivo":15500,"lista":18600,"copias":3}, ...]
  - "lista" es opcional: si falta = efectivo x 1,2 redondeado a $100.
Sin --ip se usa el spooler de Windows (--printer, por defecto "TSC TTP-244CE").
"""
import argparse, datetime, json, os, socket, sys
from PIL import Image, ImageDraw, ImageFont

# Etiqueta 50x25 mm a 203 dpi (8 puntos/mm). La TSC TTP-244CE de Dilan Home imprime desde ~4,5 mm
# adentro del borde izquierdo y ~1,5 mm abajo del borde superior (medido con calibración), y esa
# franja no se puede alcanzar. Por eso se diseña solo en el área imprimible, que queda centrada:
W, H = 328, 172  # ~41 x 21,5 mm

PUERTO_TSC = 9100  # puerto RAW de la TSC por red
FUENTES = [
    r"C:\Windows\Fonts\arialbd.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]
FONT = next((f for f in FUENTES if os.path.exists(f)), FUENTES[0])


def miles(n):
    return f"{int(n):,}".replace(",", ".")


def fit(draw, text, max_w, size, min_size=14):
    while size > min_size:
        f = ImageFont.truetype(FONT, size)
        if draw.textlength(text, font=f) <= max_w:
            return f
        size -= 1
    return ImageFont.truetype(FONT, min_size)


def partir(draw, texto, max_w, size):
    """Parte el texto en dos renglones por el espacio más cercano al medio."""
    palabras = texto.split(" ")
    if len(palabras) < 2:
        return [texto]
    mejor, dif = None, None
    for i in range(1, len(palabras)):
        a, b = " ".join(palabras[:i]), " ".join(palabras[i:])
        d = abs(len(a) - len(b))
        if dif is None or d < dif:
            mejor, dif = [a, b], d
    return mejor


def render(item, fecha):
    img = Image.new("1", (W, H), 1)
    d = ImageDraw.Draw(img)
    efectivo = int(item["efectivo"])
    lista = int(item.get("lista") or round(efectivo * 1.2 / 100) * 100)
    maxw = W - 8

    def centered(text, cy, size, min_size=14):
        f = fit(d, text, maxw, size, min_size)
        d.text((W / 2, cy), text, font=f, fill=0, anchor="mm")

    nombre = " ".join(item["nombre"].upper().split())
    f1 = fit(d, nombre, maxw, 30, 22)
    if d.textlength(nombre, font=f1) <= maxw:
        d.text((W / 2, 17), nombre, font=f1, fill=0, anchor="mm")  # entra en una línea
    else:
        for texto, cy in zip(partir(d, nombre, maxw, 21), (9, 29)):  # dos renglones
            centered(texto, cy, 21)
    centered(f"LISTA $ {miles(lista)}", 62, 46)
    centered(f"EFECTIVO ${miles(efectivo)}", 109, 46)
    f = fit(d, item["sku"], 170, 34)
    d.text((6, 153), item["sku"], font=f, fill=0, anchor="lm")
    f = fit(d, fecha, 140, 26)
    d.text((W - 6, 153), fecha, font=f, fill=0, anchor="rm")
    return img


def calibracion():
    """Marco + regla en mm para medir cuánto se corre la impresión sobre la etiqueta real."""
    img = Image.new("1", (W, H), 1)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W - 1, H - 1], outline=0, width=3)
    f = ImageFont.truetype(FONT, 18)
    for mm in range(0, 51, 5):
        x = mm * 8
        d.line([x, 0, x, 30 if mm % 10 == 0 else 18], fill=0, width=2)
        d.line([x, H - 1, x, H - 31 if mm % 10 == 0 else H - 19], fill=0, width=2)
        if 0 < mm < 50:
            d.text((x, 40), str(mm), font=f, fill=0, anchor="mm")
    for mm in range(0, 26, 5):
        y = mm * 8
        d.line([0, y, 30 if mm % 10 == 0 else 18, y], fill=0, width=2)
        d.line([W - 1, y, W - 31 if mm % 10 == 0 else W - 19, y], fill=0, width=2)
        if 0 < mm < 25:
            d.text((60, y), str(mm), font=f, fill=0, anchor="mm")
    d.text((W / 2, H / 2), "CALIBRACION 50x25", font=ImageFont.truetype(FONT, 24), fill=0, anchor="mm")
    return img


# Corrimiento en puntos (8 por mm). Por red, medido con la etiqueta de calibración (29/11/2026): el marco quedaba
# a 2 mm del borde izquierdo y 8 mm del derecho, 0,5 mm del borde de arriba y 3 mm del de abajo -> +3 mm y +1,25 mm
# lo dejan centrado. Por el spooler de Windows el área ya estaba calibrada, así que ahí sigue en 0.
OFFSET_RED = (24, 10)
XOFF = int(os.environ["TSPL_XOFF"]) if "TSPL_XOFF" in os.environ else None  # puntos; negativo = a la izquierda
YOFF = int(os.environ["TSPL_YOFF"]) if "TSPL_YOFF" in os.environ else None


def tspl(img, copias, red=True):
    wb = W // 8
    base = OFFSET_RED if red else (0, 0)
    x = base[0] if XOFF is None else XOFF
    y = base[1] if YOFF is None else YOFF
    data = img.tobytes()  # 1 = blanco, 0 = negro (lo que espera BITMAP modo 0)
    head = (f"SIZE 50 mm,25 mm\r\nGAP 3 mm,0 mm\r\nDIRECTION 1\r\nREFERENCE 0,0\r\nSHIFT 0\r\nCLS\r\n"
            f"BITMAP {x},{y},{wb},{H},0,").encode()
    return head + data + f"\r\nPRINT {copias},1\r\n".encode()


def send_tcp(ip, payload, puerto=PUERTO_TSC, timeout=5):
    """Manda el trabajo TSPL directo a la impresora por red (puerto RAW 9100)."""
    with socket.create_connection((ip, puerto), timeout=timeout) as s:
        s.sendall(payload)
        s.shutdown(socket.SHUT_WR)


def send_raw(printer, payload):
    """Manda el trabajo TSPL por el spooler de Windows (impresora USB instalada)."""
    import win32print
    h = win32print.OpenPrinter(printer)
    try:
        win32print.StartDocPrinter(h, 1, ("Etiqueta Dilan", None, "RAW"))
        win32print.StartPagePrinter(h)
        win32print.WritePrinter(h, payload)
        win32print.EndPagePrinter(h)
        win32print.EndDocPrinter(h)
    finally:
        win32print.ClosePrinter(h)


def enviar(payload, ip=None, printer="TSC TTP-244CE"):
    if ip:
        send_tcp(ip, payload)
    else:
        send_raw(printer, payload)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("items")
    ap.add_argument("--fecha", default=None)
    ap.add_argument("--preview", default=None)
    ap.add_argument("--ip", default=os.environ.get("ETQ_IP"), help="IP de la TSC en la red (si falta, usa el spooler de Windows)")
    ap.add_argument("--printer", default="TSC TTP-244CE")
    ap.add_argument("--no-print", action="store_true")
    ap.add_argument("--excluir", default="", help="SKUs a saltear, separados por coma")
    a = ap.parse_args()
    excluir = {s.strip().upper() for s in a.excluir.split(",") if s.strip()}
    if a.items == "calibrar":
        img = calibracion()
        img.save("calibracion.png")
        enviar(tspl(img, 1, bool(a.ip)), a.ip, a.printer)
        return print("Etiqueta de calibración enviada")
    hoy = datetime.date.today()
    fecha = a.fecha or f"{hoy.day}/{hoy.month}/{hoy.year}"
    prev = a.preview or os.path.dirname(os.path.abspath(a.items))
    os.makedirs(prev, exist_ok=True)
    total = 0
    for it in json.load(open(a.items, encoding="utf-8-sig")):
        if it["sku"].upper() in excluir:
            print(f"{it['sku']}: excluido")
            continue
        img = render(it, fecha)
        img.save(os.path.join(prev, f"{it['sku']}.png"))
        n = int(it.get("copias", 1))
        if not a.no_print:
            enviar(tspl(img, n, bool(a.ip)), a.ip, a.printer)
        total += n
        print(f"{it['sku']}: {n} copias {'(solo vista previa)' if a.no_print else 'enviadas'}")
    print("Total:", total)


if __name__ == "__main__":
    sys.exit(main())
