; Split+ 2.0 installer (Inno Setup 6). Build it with:  python tools/build.py
;
; The version is NEVER typed here (lesson 5): tools/build.py passes
;   /DMyAppVersion=<appinfo.VERSION> /DMyFileVersion=<a.b.c.d> /DAppFolder=<app folder>
; Contract: installer/UNINSTALL.md (what uninstall removes and never removes,
; the /WAITPID and /RELAUNCH update hand-over).

#ifndef MyAppVersion
  #error MyAppVersion is not set: build with tools/build.py (it passes the version from splitplus/appinfo.py)
#endif
#ifndef MyFileVersion
  #error MyFileVersion is not set: build with tools/build.py
#endif
#ifndef AppFolder
  #error AppFolder (the PyInstaller app folder) is not set: build with tools/build.py
#endif

#define MyAppName "Split+"
#define MyAppExeName "SplitPlus.exe"
#define MyAppMutex "SplitPlus.AppMutex"

[Setup]
; AppId "SplitPlus" -> uninstall key HKCU\...\Uninstall\SplitPlus_is1 (tools/release.py reads it)
AppId=SplitPlus
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher=AC GUPTA
VersionInfoVersion={#MyFileVersion}
VersionInfoProductTextVersion={#MyAppVersion}
VersionInfoCompany=AC GUPTA
VersionInfoDescription=Split+ Setup
; Per-user, no admin prompt; the same folder 1.5.3 used.
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\SplitPlus
DisableDirPage=yes
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
UsePreviousAppDir=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; Windows OCR needs Windows 10 or later.
MinVersion=10.0
OutputBaseFilename=SplitPlus_Setup_{#MyAppVersion}
SetupIconFile=splitplus.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
WizardStyle=modern
; Split+ is AGPL-3.0 (PyMuPDF). An interactive install shows the licence; silent updates skip it.
LicenseFile=..\LICENSE
Compression=lzma2/max
SolidCompression=yes
; A log of every setup run in %TEMP% (Setup Log yyyy-mm-dd #nnn.txt): silent updates leave a trace.
SetupLogging=yes
; Files in use are handled by our own checks below (mutex + /WAITPID), not by Restart Manager.
CloseApplications=no
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Additional shortcuts:"

[InstallDelete]
; An update replaces the whole library folder, so no file of an older version lingers.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#AppFolder}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; The licence texts travel with the program (AGPL, and MIT/BSD/Apache/LGPL notices).
Source: "..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
Source: "..\THIRD-PARTY-LICENCES.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; AppUserModelID: "ACGUPTA.SplitPlus.2"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon; AppUserModelID: "ACGUPTA.SplitPlus.2"

[Run]
; Interactive install: the usual "Open Split+" tick box on the last page.
Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Description: "Open Split+"; Flags: nowait postinstall skipifsilent; Check: not WantsRelaunch
; Update hand-over: /RELAUNCH reopens Split+ even in /VERYSILENT (so no skipifsilent here).
Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Flags: nowait; Check: WantsRelaunch

[UninstallDelete]
; Uninstall removes Split+'s caches and downloads (1.5.3 left 42 MB behind) but KEEPS his
; work files: settings.json, library.json (History), chapter_maps.json, corrections\ (his
; decision, 7 Dec 2026: his own choices with no other copy; a reinstall picks them up).
; Never his books or exported chapters (installer/UNINSTALL.md).
Type: filesandordirs; Name: "{localappdata}\SplitPlus\cache"
Type: filesandordirs; Name: "{localappdata}\SplitPlus\joined"
Type: filesandordirs; Name: "{localappdata}\SplitPlus\updates"
Type: filesandordirs; Name: "{localappdata}\SplitPlus\logs"
Type: files; Name: "{localappdata}\SplitPlus\update_pending.json"
Type: dirifempty; Name: "{localappdata}\SplitPlus"
Type: filesandordirs; Name: "{%TEMP}\SplitPlus"
Type: dirifempty; Name: "{app}"

[Code]
const
  SYNCHRONIZE = $00100000;
  WAIT_OBJECT_0 = 0;
  WAIT_TIMEOUT = $102;
  WAITPID_SECONDS = 60;
  UNINSTALL_KEY = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\SplitPlus_is1';

function OpenProcess(dwDesiredAccess: Cardinal; bInheritHandle: Integer; dwProcessId: Cardinal): THandle;
  external 'OpenProcess@kernel32.dll stdcall';
function WaitForSingleObject(hHandle: THandle; dwMilliseconds: Cardinal): Cardinal;
  external 'WaitForSingleObject@kernel32.dll stdcall';
function CloseHandle(hObject: THandle): Integer;
  external 'CloseHandle@kernel32.dll stdcall';

{ True if the bare switch /NAME is on the command line (case-insensitive). }
function HasSwitch(const Name: String): Boolean;
var
  I: Integer;
begin
  Result := False;
  for I := 1 to ParamCount do
    if CompareText(ParamStr(I), '/' + Name) = 0 then
    begin
      Result := True;
      Exit;
    end;
end;

function WantsRelaunch: Boolean;
begin
  Result := HasSwitch('RELAUNCH');
end;

{ The number at the start of S (and the rest of S after it). }
function TakeNumber(var S: String): Integer;
var
  I: Integer;
begin
  I := 1;
  while (I <= Length(S)) and (S[I] >= '0') and (S[I] <= '9') do
    I := I + 1;
  Result := StrToIntDef(Copy(S, 1, I - 1), 0);
  S := Copy(S, I, Length(S));
end;

{ Compare versions (major.minor.patch, optional dev/a/b/rc suffix) as NUMBERS. A pre-release
  (dev/a/b/rc) sorts before the release with the same numbers.
  Result: -1 if A < B, 0 if equal, 1 if A > B. }
function CompareVersions(A, B: String): Integer;
var
  I, NA, NB: Integer;
  PreA, PreB: Boolean;
begin
  Result := 0;
  for I := 1 to 3 do
  begin
    NA := TakeNumber(A);
    NB := TakeNumber(B);
    if NA <> NB then
    begin
      if NA < NB then Result := -1 else Result := 1;
      Exit;
    end;
    if (Length(A) > 0) and (A[1] = '.') then A := Copy(A, 2, Length(A));
    if (Length(B) > 0) and (B[1] = '.') then B := Copy(B, 2, Length(B));
  end;
  PreA := Length(A) > 0;
  PreB := Length(B) > 0;
  if PreA and not PreB then Result := -1
  else if PreB and not PreA then Result := 1
  else if CompareText(A, B) < 0 then Result := -1
  else if CompareText(A, B) > 0 then Result := 1;
end;

{ /WAITPID=<pid>: wait for the running app to exit before touching any file. }
function WaitForCaller: Boolean;
var
  Pid: Integer;
  H: THandle;
  R: Cardinal;
begin
  Result := True;
  Pid := StrToIntDef(ExpandConstant('{param:WAITPID|0}'), 0);
  if Pid <= 0 then Exit;
  H := OpenProcess(SYNCHRONIZE, 0, Pid);
  if H = 0 then
  begin
    Log(Format('WAITPID %d: process already gone', [Pid]));
    Exit;
  end;
  Log(Format('WAITPID %d: waiting up to %d s for Split+ to close', [Pid, WAITPID_SECONDS]));
  R := WaitForSingleObject(H, WAITPID_SECONDS * 1000);
  CloseHandle(H);
  if R <> WAIT_OBJECT_0 then
  begin
    Log(Format('WAITPID %d: still running after %d s (code %d); nothing was changed', [Pid, WAITPID_SECONDS, R]));
    Result := False;
  end;
end;

function InitializeSetup: Boolean;
var
  Installed: String;
begin
  Result := False;

  { 1. Refuse to install over a newer version. }
  if RegQueryStringValue(HKCU, UNINSTALL_KEY, 'DisplayVersion', Installed) then
  begin
    Log('Installed version: ' + Installed + '; this setup: {#MyAppVersion}');
    if CompareVersions(Installed, '{#MyAppVersion}') > 0 then
    begin
      SuppressibleMsgBox('A newer Split+ (' + Installed + ') is already installed. ' +
        'This setup (' + '{#MyAppVersion}' + ') will not replace it with an older version.',
        mbError, MB_OK, IDOK);
      Exit;
    end;
  end;

  { 2. Update hand-over: wait for the app that started us. }
  if not WaitForCaller then
  begin
    SuppressibleMsgBox('Split+ did not close within ' + IntToStr(WAITPID_SECONDS) +
      ' seconds, so the update was not installed. Nothing was changed.', mbError, MB_OK, IDOK);
    Exit;
  end;

  { 3. Never write over a running Split+. }
  while CheckForMutexes('{#MyAppMutex}') do
  begin
    if WizardSilent then
    begin
      Log('Split+ is open; a silent install stops without changing anything');
      Exit;
    end;
    if MsgBox('Split+ is open. Please close it, then click Retry.', mbError, MB_RETRYCANCEL) = IDCANCEL then
      Exit;
  end;

  Result := True;
end;

{ Uninstall closes a running Split+ first, and stops before removing anything if it cannot. }
function InitializeUninstall: Boolean;
var
  RC, I: Integer;
begin
  Result := True;
  if not CheckForMutexes('{#MyAppMutex}') then Exit;
  if not UninstallSilent then
    if MsgBox('Split+ is open. Close it and uninstall?', mbConfirmation, MB_YESNO) = IDNO then
    begin
      Result := False;
      Exit;
    end;
  { Ask politely first (the app saves its state), then insist. }
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/IM {#MyAppExeName} /T', '', SW_HIDE, ewWaitUntilTerminated, RC);
  for I := 1 to 30 do
  begin
    if not CheckForMutexes('{#MyAppMutex}') then Exit;
    Sleep(500);
  end;
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM {#MyAppExeName} /T', '', SW_HIDE, ewWaitUntilTerminated, RC);
  for I := 1 to 20 do
  begin
    if not CheckForMutexes('{#MyAppMutex}') then Exit;
    Sleep(500);
  end;
  if not UninstallSilent then
    MsgBox('Split+ could not be closed, so nothing was uninstalled.', mbError, MB_OK);
  Result := False;
end;
