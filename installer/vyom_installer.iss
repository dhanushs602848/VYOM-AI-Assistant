; VYOM – Intelligent AI Voice Assistant Windows Installer Script (Inno Setup 6)
#define MyAppName "VYOM"
#define MyAppFullName "VYOM – Intelligent AI Voice Assistant"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "VYOM AI"
#define MyAppExeName "VYOM.exe"

[Setup]
AppId={{8D4F5C1E-9B2A-4D78-A243-9F1E2A7C5B01}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\VYOM
DefaultGroupName={#MyAppName}
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=VYOM-Setup-v{#MyAppVersion}
SetupIconFile=..\assets\branding\icon.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\{#MyAppExeName}

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"
Name: "startup"; Description: "Launch VYOM in background when Windows starts"; GroupDescription: "Startup:"; Flags: unchecked

[Files]
Source: "..\dist\VYOM\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppFullName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\_internal\assets\branding\icon.ico"
Name: "{userdesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon; IconFilename: "{app}\_internal\assets\branding\icon.ico"

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "VYOM_AI_Assistant"; ValueData: """{app}\{#MyAppExeName}"" --background"; Flags: uninsdeletevalue; Tasks: startup

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch VYOM"; Flags: nowait postinstall skipifsilent
