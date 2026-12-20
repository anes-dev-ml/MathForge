#ifndef AppVersion
  #error AppVersion must be supplied by the build script
#endif
#define AppName "MathForge"
[Setup]
AppId={{D70D311B-EBD4-43FF-8E9E-DC8926B42D58}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=MathForge
DefaultDirName={localappdata}\Programs\MathForge
DefaultGroupName=MathForge
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist\release
OutputBaseFilename=MathForge-{#AppVersion}-windows-x64-setup
SetupIconFile=..\src\mathforge\assets\mathforge.ico
UninstallDisplayIcon={app}\MathForge.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked
[Files]
Source: "..\dist\MathForge\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{group}\MathForge"; Filename: "{app}\MathForge.exe"
Name: "{autodesktop}\MathForge"; Filename: "{app}\MathForge.exe"; Tasks: desktopicon
[Run]
Filename: "{app}\MathForge.exe"; Description: "Launch MathForge"; Flags: nowait postinstall skipifsilent
