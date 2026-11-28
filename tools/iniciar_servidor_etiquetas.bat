@echo off
rem Servicio de etiquetas Dilan Home. Dejar esta ventana abierta en la PC del local.
cd /d "%~dp0.."
git pull --rebase origin master >nul 2>&1
py tools\servidor_etiquetas.py --ip 192.168.68.50
pause
