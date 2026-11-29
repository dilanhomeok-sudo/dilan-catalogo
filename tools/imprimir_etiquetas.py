"""Imprime etiquetas Dilan Home 50x25 mm en la TSC TTP-244CE (TSPL).

Se puede mandar por red (TCP 9100, impresora con IP) o por el spooler de Windows (USB).

Uso:
  python imprimir_etiquetas.py items.json [--ip 192.168.68.50] [--fecha 15/10/2026] [--preview carpeta]
                                          [--estilo bloque|linea] [--excluir SKU1,SKU2] [--no-print]
  python imprimir_etiquetas.py calibrar [--ip 192.168.68.50]

items.json: [{"sku":"ECO-0020","nombre":"FUNDAS 50X50 + RELLENO","efectivo":15500,"lista":18600,"copias":3}, ...]
  - "lista" es opcional: si falta = efectivo x 1,2 redondeado a $100.
Sin --ip se usa el spooler de Windows (--printer, por defecto "TSC TTP-244CE").

Diseño v2:
  - Nombre arriba; si no entra en una línea se parte en dos en lugar de achicarse.
  - LISTA secundario en una línea.
  - EFECTIVO protagonista: "bloque" (franja negra, precio en blanco; default) o "linea" (recuadro con borde).
  - SKU (negrita) y fecha abajo, más chicos.
  - Tipografía Bahnschrift (Windows); si no está, Arial Narrow; si no, Arial.
"""
import argparse, datetime, json, os, socket, sys
from PIL import Image, ImageDraw, ImageFont

# Etiqueta 50x25 mm a 203 dpi (8 puntos/mm). La TSC TTP-244CE de Dilan Home imprime desde ~4,5 mm
# adentro del borde izquierdo y ~1,5 mm abajo del borde superior (medido con calibración), y esa
# franja no se puede alcanzar. Por eso se diseña solo en el área imprimible, que queda centrada:
W, H = 328, 172  # ~41 x 21,5 mm  (NO tocar sin recalibrar)

WIN = r"C:\Windows\Fonts"
_CANDIDATAS = {
    # peso: lista de (archivo, variación) en orden de preferencia
    "bold": [("bahnschrift.ttf", b"Bold"), ("ARIALNB.TTF", None), ("arialbd.ttf", None),
             ("/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-Bold.ttf", None)],
    "semi": [("bahnschrift.ttf", b"SemiBold"), ("ARIALN.TTF", None), ("arial.ttf", None),
             ("/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed.ttf", None)],
}
_cache = {}


def font(peso, size):
    key = (peso, size)
    if key in _cache:
        return _cache[key]
    for archivo, var in _CANDIDATAS[peso]:
        ruta = archivo if os.path.isabs(archivo) else os.path.join(WIN, archivo)
        if not os.path.exists(ruta):
            continue
        f = ImageFont.truetype(ruta, size)
        if var:
            try:
                f.set_variation_by_name(var)
            except Exception:
                pass
        _cache[key] = f
        return f
    f = ImageFont.load_default(size)
    _cache[key] = f
    return f


def miles(n):
    return f"{int(n):,}".replace(",", ".")


def fit(d, text, max_w, size, peso="bold", min_size=12):
    while size > min_size and d.textlength(text, font=font(peso, size)) > max_w:
        size -= 1
    return font(peso, size)


def partir(nombre):
    """Divide el nombre en dos líneas lo más parejas posible (por palabras)."""
    pal = nombre.split()
    if len(pal) < 2:
        return [nombre]
    mejor = None
    for i in range(1, len(pal)):
        a, b = " ".join(pal[:i]), " ".join(pal[i:])
        dif = abs(len(a) - len(b))
        if mejor is None or dif < mejor[0]:
            mejor = (dif, [a, b])
    return mejor[1]


def render(item, fecha, estilo="bloque"):
    S = 4  # se dibuja a 4x y se reduce: bordes más limpios
    big = Image.new("L", (W * S, H * S), 255)
    d = ImageDraw.Draw(big)
    efectivo = int(item["efectivo"])
    lista = int(item.get("lista") or round(efectivo * 1.2 / 100) * 100)
    M = 4 * S                 # margen lateral
    maxw = W * S - 2 * M

    # --- Nombre (zona 0..44) ---
    nombre = " ".join(item["nombre"].upper().split())
    f1 = font("bold", 26 * S)
    if d.textlength(nombre, font=f1) <= maxw:
        d.text((W * S / 2, 21 * S), nombre, font=f1, fill=0, anchor="mm")
    else:
        lineas = partir(nombre)
        if len(lineas) == 1:
            d.text((W * S / 2, 21 * S), nombre, font=fit(d, nombre, maxw, 26 * S), fill=0, anchor="mm")
        else:
            size = 21 * S
            while size > 14 * S and max(d.textlength(l, font=font("bold", size)) for l in lineas) > maxw:
                size -= S
            f2 = font("bold", size)
            d.text((W * S / 2, 11 * S), lineas[0], font=f2, fill=0, anchor="mm")
            d.text((W * S / 2, 33 * S), lineas[1], font=f2, fill=0, anchor="mm")

    # --- LISTA (zona 46..70) ---
    cy = 58 * S
    fl = font("semi", 15 * S)
    d.text((M + 2 * S, cy), "LISTA", font=fl, fill=0, anchor="lm")
    txt_l = f"$ {miles(lista)}"
    d.text((W * S - M - 2 * S, cy), txt_l, font=fit(d, txt_l, maxw - 70 * S, 28 * S, "semi"), fill=0, anchor="rm")

    # --- EFECTIVO (zona 72..140) ---
    y0, y1 = 72 * S, 140 * S
    if estilo == "linea":
        d.rounded_rectangle([M, y0, W * S - M, y1], radius=6 * S, outline=0, width=4 * S)
        tinta = 0
    else:
        d.rounded_rectangle([M, y0, W * S - M, y1], radius=6 * S, fill=0)
        tinta = 255
    ecy = (y0 + y1) / 2
    fe = font("bold", 13 * S)
    d.text((M + 7 * S, y0 + 12 * S), "EFECTIVO", font=fe, fill=tinta, anchor="lm")
    txt_e = f"${miles(efectivo)}"
    # Precio: lo más grande que entre a lo ancho y en el alto libre debajo de "EFECTIVO" (incluye el "$")
    top, bot = y0 + 20 * S, y1 - 4 * S
    size = 54 * S
    while size > 20 * S:
        fp = font("bold", size)
        l, t, r, b = d.textbbox((0, 0), txt_e, font=fp, anchor="ls")
        if r - l <= maxw - 14 * S and b - t <= bot - top:
            break
        size -= S
    d.text((W * S / 2 - (l + r) / 2, bot - b), txt_e, font=fp, fill=tinta, anchor="ls")

    # --- SKU + fecha (zona 144..172) ---
    by = 157 * S
    d.text((M + 2 * S, by), item["sku"].upper(), font=fit(d, item["sku"].upper(), 190 * S, 20 * S, "bold"),
           fill=0, anchor="lm")
    d.text((W * S - M - 2 * S, by), fecha, font=font("semi", 17 * S), fill=0, anchor="rm")

    # Reducir y umbral alto: los trazos quedan más gruesos/firmes en térmica
    small = big.resize((W, H), Image.LANCZOS)
    return small.point(lambda v: 255 if v > 170 else 0).convert("1", dither=Image.NONE)


def calibracion():
    """Marco + regla en mm para medir cuánto se corre la impresión sobre la etiqueta real."""
    img = Image.new("1", (W, H), 1)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W - 1, H - 1], outline=0, width=3)
    f = font("bold", 18)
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
    d.text((W / 2, H / 2), "CALIBRACION 50x25", font=font("bold", 24), fill=0, anchor="mm")
    return img

PUERTO_TSC = 9100  # puerto RAW de la TSC por red


# Corrimiento en puntos (8 por mm). Por red, medido con la etiqueta de calibración (29/11/2026): el marco quedaba
# a 2 mm del borde izquierdo y 8 mm del derecho, 0,5 mm del borde de arriba y 3 mm del de abajo -> +3 mm y +1,25 mm
# lo dejan centrado. Por el spooler de Windows (USB) la calibración es otra: 48 puntos en X.
OFFSET_RED = (24, 10)
OFFSET_SPOOLER = (48, 0)
XOFF = int(os.environ["TSPL_XOFF"]) if "TSPL_XOFF" in os.environ else None  # puntos; negativo = a la izquierda
YOFF = int(os.environ["TSPL_YOFF"]) if "TSPL_YOFF" in os.environ else None


def tspl(img, copias, red=True):
    wb = W // 8
    base = OFFSET_RED if red else OFFSET_SPOOLER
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
    ap.add_argument("--estilo", choices=["bloque", "linea"], default="bloque")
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
        img = render(it, fecha, a.estilo)
        img.save(os.path.join(prev, f"{it['sku']}.png"))
        n = int(it.get("copias", 1))
        if not a.no_print:
            enviar(tspl(img, n, bool(a.ip)), a.ip, a.printer)
        total += n
        print(f"{it['sku']}: {n} copias {'(solo vista previa)' if a.no_print else 'enviadas'}")
    print("Total:", total)


if __name__ == "__main__":
    sys.exit(main())
