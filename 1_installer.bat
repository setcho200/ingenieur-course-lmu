@echo off
cd /d "%~dp0"
chcp 65001 >nul
rem Cherche un Python compatible (3.13, 3.14 ou 3.12).
set PYV=
for %%V in (3.13 3.14 3.12) do (
  if not defined PYV (
    py -%%V --version >nul 2>&1 && set PYV=%%V
  )
)
if not defined PYV (
  echo Aucun Python compatible trouvé. J essaie d installer Python 3.13...
  py install 3.13
  py -3.13 --version >nul 2>&1 && set PYV=3.13
)
if not defined PYV goto pas_python
echo Python %PYV% trouvé.
if not exist .venv\Scripts\python.exe py -%PYV% -m venv .venv
if not exist .venv\Scripts\python.exe goto erreur
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto erreur
.venv\Scripts\python.exe outils\preparer_kitten.py
if errorlevel 1 goto erreur
echo.
echo Installation terminée. Lance maintenant lancer_app.bat
pause
exit /b 0
:pas_python
echo Python est introuvable. Installe Python 3.13 ou 3.14 depuis python.org (voir LISEZMOI).
echo Plus simple : télécharge directement l application IngenieurCourseIA.exe (voir LISEZMOI).
pause
exit /b 1
:erreur
echo L installation a échoué. Copie le message d erreur ci-dessus et envoie-le à Claude.
pause
exit /b 1
