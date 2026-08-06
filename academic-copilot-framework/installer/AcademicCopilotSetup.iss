; Inno Setup script - builds AcademicCopilotSetup.exe
; Requires: Inno Setup 6 (https://jrsoftware.org/isinfo.php)

#define MyAppName "AcademicCopilot"
#define MyAppVersion "1.0.0"

[Setup]
AppId={{8F5A6C9D-ACAD-4EAD-0001}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
DefaultDirName={autopf}\AcademicCopilot
OutputBaseFilename=AcademicCopilotSetup
Compression=lzma
SolidCompression=yes
WizardStyle=modern

[Files]
Source: "dist\AcademicCopilot.exe"; DestDir: "{app}"

[Icons]
Name: "{autoprograms}\AcademicCopilot"; Filename: "{app}\AcademicCopilot.exe"

[Run]
Filename: "{app}\AcademicCopilot.exe"; Description: "启动 AcademicCopilot"; Flags: nowait postinstall skipifsilent
