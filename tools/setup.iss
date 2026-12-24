; The Windows installer. It is only for you, so it needs no administrator. tools/build.py runs it.
#define Name "FNTD Looter 2"

[Setup]
AppId={{683C8025-5ABD-4FAE-86CD-812DF87C30E6}
AppName={#Name}
AppVersion={#Version}
AppVerName={#Name}
AppPublisher=legomaster188
AppPublisherURL=https://github.com/legomaster188/fntd-looter
AppSupportURL=https://github.com/legomaster188/fntd-looter
AppUpdatesURL=https://github.com/legomaster188/fntd-looter/releases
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
VersionInfoProductTextVersion={#Version}
VersionInfoDescription={#Name} Setup
VersionInfoCopyright=legomaster188, github.com/legomaster188/fntd-looter
VersionInfoOriginalFileName=FNTD-Looter-2-Setup.exe
; 20 MB bigger than it could be, but this way virus scanners can look inside. The app is 64-bit, so its installer can be, too
UseSetupLdr=x64
Compression=zip/9
SolidCompression=no
InternalCompressLevel=none
OutputDir=..\dist
OutputBaseFilename=FNTD-Looter-2-Setup

[Tasks]
Name: desktop; Description: "Put an icon on the desktop"

[InstallDelete]
; 2.0.1 had its parts there
Type: filesandordirs; Name: "{app}\_internal"

[Files]
; first the parts, in a folder with the version in its name, then the exe that uses them: whatever happens in between, the one
; that is there still works
Source: "..\build\folder\{#Name}\_internal-{#Version}\*"; DestDir: "{app}\_internal-{#Version}"; Flags: recursesubdirs ignoreversion
Source: "..\build\folder\{#Name}\{#Name}.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#Name}"; Filename: "{app}\{#Name}.exe"
Name: "{autodesktop}\{#Name}"; Filename: "{app}\{#Name}.exe"; Tasks: desktop; Check: not Updating

[Run]
Filename: "{app}\{#Name}.exe"; Description: "Start {#Name}"; Flags: nowait postinstall skipifsilent
Filename: "{app}\{#Name}.exe"; Parameters: "--updated"; Flags: nowait; Check: Updating

[Code]
function Updating: Boolean;
begin
  Result := ExpandConstant('{param:update|0}') = '1';
end;

{ The app starts this by itself to get a newer version. It closes when the file it names with /here is there: that has to stay
  so in every version. Closing takes a moment, and its files a bit longer. }
function InitializeSetup: Boolean;
var
  Tries: Integer;
begin
  if Updating then SaveStringToFile(ExpandConstant('{param:here|}'), '', False);
  Tries := 0;
  while Updating and CheckForMutexes('{#Name}') and (Tries < 150) do
  begin
    Sleep(200);
    Tries := Tries + 1;
  end;
  if Updating then Sleep(1000);
  Result := True;
end;

{ The parts of the versions before }
procedure CurStepChanged(CurStep: TSetupStep);
var
  Found: TFindRec;
begin
  if (CurStep = ssPostInstall) and FindFirst(ExpandConstant('{app}\_internal-*'), Found) then
  try
    repeat
      if Found.Name <> '_internal-{#Version}' then
        DelTree(ExpandConstant('{app}\') + Found.Name, True, True, True);
    until not FindNext(Found);
  finally
    FindClose(Found);
  end;
end;
