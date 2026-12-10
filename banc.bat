@echo off
cd /d "%~dp0"
chcp 65001 >nul
rem Banc d essai de l IA : python lancer_banc.py --aide pour les options (--sec = gratuit, --boucle 3 = ameliorer)
.venv\Scripts\python.exe lancer_banc.py %*
pause
