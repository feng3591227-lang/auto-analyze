@echo off
cd /d %~dp0
if exist .venv\Scripts\activate.bat call .venv\Scripts\activate.bat
waitress-serve --listen=127.0.0.1:5000 wsgi:app
