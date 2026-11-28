# Imprimir etiquetas desde cualquier celular o PC de la wifi

Un navegador no puede hablar directo con la impresora (no abre conexiones por red a un puerto como el 9100).
Por eso hay un servicio chico (`servidor_etiquetas.py`) en una PC del local que recibe el pedido y lo manda a la TSC por red.

```
celular / PC  ──wifi──>  PC del local (servicio, puerto 8765)  ──red──>  TSC 192.168.68.50:9100
```

## Puesta en marcha (una sola vez)
1. **PC del servicio**: una que esté siempre prendida en el local (la de las etiquetas sirve). Necesita Python con `pillow` (`py -m pip install pillow`).
2. En el router, **reservar la IP** de esa PC (para que su dirección no cambie), igual que la 192.168.68.50 de la impresora.
3. Comprobar que la PC ve la impresora: en PowerShell `Test-NetConnection 192.168.68.50 -Port 9100` → `TcpTestSucceeded : True`.
4. Abrir el puerto en el firewall de Windows (PowerShell como administrador, una vez):
   `netsh advfirewall firewall add rule name="Etiquetas Dilan" dir=in action=allow protocol=TCP localport=8765 profile=private`
5. Doble clic en `tools\iniciar_servidor_etiquetas.bat`. La ventana muestra la dirección, algo así: `http://192.168.68.XX:8765/`.
   Para que arranque solo con la PC, poner un acceso directo al `.bat` en `shell:startup`.

## Uso
- En el celular o la PC, **conectada a la wifi del local**, abrir esa dirección (`http://192.168.68.XX:8765/`). Es el mismo catálogo.
- Abrir el producto → **Imprimir etiqueta** → nombre, cantidad → **Imprimir**.
- Guardá esa dirección en favoritos / pantalla de inicio del celular.

## Cosas a saber
- Para **WhatsApp / compartir presupuesto** usá el catálogo normal de GitHub Pages (https). En la dirección del local (http) el navegador
  no deja usar el menú de compartir ni copiar la imagen.
- El catálogo del local sale del repo clonado en la PC: el `.bat` hace `git pull` al iniciar para traer lo último.
- Solo atiende equipos de la red local. Si la TSC no responde, el catálogo avisa "No responde la impresora".
- Sin el servicio andando no se imprime desde ningún equipo.
- Sin `--ip` los scripts (`imprimir_etiquetas.py`, skill etiquetar-mercadería) siguen usando el spooler de Windows (USB).
  Con `--ip 192.168.68.50` mandan directo por red.
- Si se corre `servidor_etiquetas.py` en la PC que ya tenía un servicio viejo en el puerto 8765, cerrar ese antes.
