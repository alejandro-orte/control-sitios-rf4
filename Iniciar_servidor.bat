@echo off
title Lanzador Dashboard Streamlit + Ngrok
color 0A

:: Trabajar siempre desde la carpeta de este archivo (donde esta app.py)
cd /d "%~dp0"

echo =======================================================
echo     Iniciando Dashboard de Streamlit y Tunel Ngrok
echo =======================================================
echo.

echo [1/2] Iniciando servidor local de Streamlit...
start cmd /k "streamlit run app.py"

echo.
echo Esperando 3 segundos a que el servidor local este listo...
timeout /t 3 /nobreak >nul

echo.
echo [2/2] Conectando tunel estatico en Ngrok con seguridad...
echo.
echo URL Publica: https://dislike-freebee-barcode.ngrok-free.dev
echo.

:: Comando de inicio de Ngrok con autenticación básica (usuario y contraseña para tu equipo)
ngrok http --domain=dislike-freebee-barcode.ngrok-free.dev --basic-auth="centro:centro2026" 8501

pause