; Installeur Windows de suboptimal, l'ingénieur de course IA (fabriqué par Inno Setup sur GitHub).
; Installe dans le dossier de l'utilisateur : aucun droit administrateur demandé.

#ifndef MyVersion
  #define MyVersion "0.2"
#endif
; Édition (edition.py) : la fabrication donne ces quatre valeurs
#ifndef Code
  #define Code "IngenieurCourseIA"
#endif
#ifndef Nom
  #define Nom "suboptimal"
#endif
#ifndef AncienNom
  #define AncienNom "Ingénieur de course IA"
#endif
#ifndef Identifiant
  #define Identifiant "6E2C4B1A-6A55-4C1E-9B7E-2B9F3E1D7A42"
#endif

[Setup]
AppId={{{#Identifiant}}
AppName={#Nom}
AppVersion={#MyVersion}
AppPublisher=setcho200
DefaultDirName={localappdata}\Programs\{#Code}
DefaultGroupName={#Nom}
DisableProgramGroupPage=yes
UsePreviousGroup=no
SetupIconFile=suboptimal.ico
UninstallDisplayIcon={app}\{#Code}.exe
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename={#Code}-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName={#Nom}

[Languages]
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: "bureau"; Description: "Créer un raccourci sur le Bureau"; GroupDescription: "Raccourcis :"

[Files]
Source: "..\dist\{#Code}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

; Les raccourcis au nom d'avant (jusqu'à la V0.10). Le dossier de l'appli et les réglages, eux, ne bougent pas.
[InstallDelete]
Type: files; Name: "{autodesktop}\{#AncienNom}.lnk"
Type: filesandordirs; Name: "{autoprograms}\{#AncienNom}"

[Icons]
Name: "{group}\{#Nom}"; Filename: "{app}\{#Code}.exe"
Name: "{autodesktop}\{#Nom}"; Filename: "{app}\{#Code}.exe"; Tasks: bureau

[Run]
Filename: "{app}\{#Code}.exe"; Description: "Lancer {#Nom}"; Flags: nowait postinstall skipifsilent
; mise à jour automatique (ingenieur/miseajour.py) : l'appli se rouvre toute seule
Filename: "{app}\{#Code}.exe"; Flags: nowait; Check: Relancer

[Code]
function Relancer(): Boolean;
begin
  Result := ExpandConstant('{param:RELANCER|0}') = '1';
end;

// L'appli lance cet installeur puis se ferme : on attend qu'elle soit partie avant de remplacer ses fichiers.
// Encore ouverte après une minute (deuxième fenêtre) : on ne touche à rien.
function InitializeSetup(): Boolean;
var
  I: Integer;
begin
  Result := True;
  if not Relancer() then
    Exit;
  for I := 1 to 120 do
  begin
    if not CheckForMutexes('{#Code}-ouverte') then
      Break;
    Sleep(500);
  end;
  Result := not CheckForMutexes('{#Code}-ouverte');
  Sleep(1000);
end;
