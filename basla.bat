@echo off
chcp 65001 >nul
cd /d "%~dp0"

rem Oyun acikken hizli baslatma: pythonw kullan (terminal penceresi acilmaz).
rem Terminal/launcher kapaninca program da kapanmasin diye baslatilir
rem ve terminal yoksa arka planda calisir. Cikis icin F10 (ya da gorev yoneticisi).

where pythonw >nul 2>nul
if %errorlevel%==0 (
    start "" pythonw main.py
) else (
    start "" python main.py
)
