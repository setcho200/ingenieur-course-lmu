; Installeur Windows de l'ingénieur de course IA (fabriqué par Inno Setup sur GitHub).
; Installe dans le dossier de l'utilisateur : aucun droit administrateur demandé.

#ifndef MyVersion
  #define MyVersion "0.2"
#endif
; Édition (edition.py) : la fabrication donne ces trois valeurs
#ifndef Code
  #define Code "IngenieurCourseIA"
#endif
#ifndef Nom
  #define Nom "Ingénieur de course IA"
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

[Icons]
Name: "{group}\{#Nom}"; Filename: "{app}\{#Code}.exe"
Name: "{autodesktop}\{#Nom}"; Filename: "{app}\{#Code}.exe"; Tasks: bureau

[Run]
Filename: "{app}\{#Code}.exe"; Description: "Lancer {#Nom}"; Flags: nowait postinstall skipifsilent
