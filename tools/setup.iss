; The Windows installer. It is only for you, so it needs no administrator. tools/build.py runs it.
#define Name "FNTD Looter 2"
; what looter/updates.py calls the exe of the version before
#define Before Name + ".before-update.exe"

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
; Inno would try to close whoever has the exe open. One that has just been started has no window yet that could be closed, and then
; it gives up at once. It ends by itself, and the exe comes last
CloseApplications=no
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
; 20 MB bigger than it could be, but this way virus scanners can look inside. The app is 64-bit, so its installer can be, too.
; Level 6 and not 9: packed with 9, the setup of 2.1 was a trojan to Microsoft's scanner on VirusTotal. That one guesses
UseSetupLdr=x64
Compression=zip/6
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
Source: "..\build\folder\{#Name}\{#Name}.exe"; DestDir: "{app}"; Flags: ignoreversion; BeforeInstall: KeepExe

[Icons]
; an update leaves them alone: if it has to give up, Inno would take them away
Name: "{autoprograms}\{#Name}"; Filename: "{app}\{#Name}.exe"; Check: not Updating
Name: "{autodesktop}\{#Name}"; Filename: "{app}\{#Name}.exe"; Tasks: desktop; Check: not Updating

[Run]
Filename: "{app}\{#Name}.exe"; Description: "Start {#Name}"; Flags: nowait postinstall skipifsilent
Filename: "{app}\{#Name}.exe"; Parameters: "--updated"; Flags: nowait; Check: Updating

[Code]
var
  Kept, Done: Boolean;

function Updating: Boolean;
begin
  Result := ExpandConstant('{param:update|0}') = '1';
end;

{ The app starts this by itself to get a newer version. It closes when the file it names with /here is there: that has to stay
  so in every version. Closing takes a moment. }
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
  Result := True;
end;

{ Inno itself has just looked, too, whether the app is open. From here on this counts as the app: one that you open while it is
  updated ends at once, otherwise its exe couldn't be replaced. The files of the one that has closed take a bit longer. }
procedure InitializeWizard;
begin
  if Updating then
  begin
    CreateMutex('{#Name}');
    Sleep(1000);
  end;
end;

{ If Inno has to give up when the new exe is already there, it takes the parts of that away again, but leaves the exe. So the one
  before stays, too, until everything is in. }
procedure KeepExe;
begin
  Kept := Updating and CopyFile(ExpandConstant('{app}\{#Name}.exe'), ExpandConstant('{app}\{#Before}'), False);
end;

{ When something stops this halfway, the version before opens again. A virus scanner may still look at the new exe }
procedure DeinitializeSetup;
var
  Folder: String;
  Code, Tries: Integer;
begin
  Folder := ExpandConstant('{param:dir}\');
  if Kept and not Done then
    for Tries := 1 to 20 do
    begin
      if CopyFile(Folder + '{#Before}', Folder + '{#Name}.exe', False) then Break;
      Sleep(500);
    end;
  if Updating and not Done then Exec(Folder + '{#Name}.exe', '--updated', '', SW_SHOWNORMAL, ewNoWait, Code);
end;

{ What is left of the versions before }
procedure CurStepChanged(CurStep: TSetupStep);
var
  Found: TFindRec;
begin
  if CurStep = ssPostInstall then
  begin
    Done := True;
    DeleteFile(ExpandConstant('{app}\{#Before}'));
  end;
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
