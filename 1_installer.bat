@echo off
cd /d "%~dp0"
chcp 65001 >nul
py -3.13 --version >nul 2>&1
if errorlevel 1 goto pas_python
if not exist .venv\Scripts\python.exe py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto erreur
echo.
echo Installation terminée. Lance maintenant lancer_app.bat
pause
exit /b 0
:pas_python
echo Python 3.13 est introuvable. Installe-le depuis python.org : voir LISEZMOI, étape 1.
pause
exit /b 1
:erreur
echo L installation a échoué. Copie le message d erreur ci-dessus et envoie-le à Claude.
pause
exit /b 1
