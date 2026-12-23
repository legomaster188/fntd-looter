; The Windows installer. It is only for you, so it needs no administrator. tools/build.py runs it.
#define Name "FNTD Looter 2"

[Setup]
AppId={{683C8025-5ABD-4FAE-86CD-812DF87C30E6}
AppName={#Name}
AppVersion={#Version}
AppVerName={#Name}
AppPublisherURL=https://github.com/legomaster188/fntd-looter
AppMutex={#Name}
PrivilegesRequired=lowest
DefaultDirName={autopf}\{#Name}
DisableProgramGroupPage=yes
DisableReadyPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern
SetupIconFile=..\assets\icon.ico
UninstallDisplayName={#Name}
UninstallDisplayIcon={app}\{#Name}.exe
VersionInfoVersion={#Version}
Compression=lzma2/max
SolidCompression=yes
OutputDir=..\dist
OutputBaseFilename=FNTD-Looter-2-Setup

[Tasks]
Name: desktop; Description: "Put an icon on the desktop"

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\build\folder\{#Name}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\{#Name}"; Filename: "{app}\{#Name}.exe"
Name: "{autodesktop}\{#Name}"; Filename: "{app}\{#Name}.exe"; Tasks: desktop

[Run]
Filename: "{app}\{#Name}.exe"; Description: "Start {#Name}"; Flags: nowait postinstall skipifsilent
