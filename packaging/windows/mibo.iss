; Inno Setup 6: the frozen folder (PyInstaller, dist\mibo) as
; dist\mibo-<version>-setup.exe. build.ps1 passes the version:
;   ISCC.exe /DAppVersion=0.5.0 mibo.iss
; Per user, no administrator. The shortcuts are the ones `mibo shortcut`
; writes, so the app's own settings see them as its own; the data home
; (~\mibo, as the pip install has it) is never removed.

#ifndef AppVersion
  #error Pass the version: ISCC /DAppVersion=x.y.z mibo.iss
#endif
#define AppGuid "AF8FF5B8-8FFF-4334-8BA1-90764370CEC9"

[Setup]
AppId={{{#AppGuid}}
AppName=Mibo
AppVersion={#AppVersion}
AppVerName=Mibo {#AppVersion}
AppPublisher=Qiankang Wang
AppPublisherURL=https://github.com/wangkant/mibo
AppSupportURL=https://github.com/wangkant/mibo/issues
PrivilegesRequired=lowest
; Inno Setup 6.7 turns Windows' RedirectionGuard on for Setup, and a Setup that runs with the person's own rights
; hands it to every program it starts (7.1.1's notes): the app on the last page, the app's restart after an update
; and Uninstall's "guards remove" then cannot enter a home that is a junction the person made (error 448). The guard
; is against a redirected path under an elevated Setup; this one is asked not to run elevated (InitializeSetup).
RedirectionGuard=no
DefaultDirName={userpf}\mibo
DisableProgramGroupPage=yes
; Always {userpf}: a folder typed elsewhere (D:\...) inherits "Authenticated
; Users: Modify", and another account could replace mibo.exe, which
; the Startup link runs as this person.
DisableDirPage=yes
OutputDir=..\..\dist
OutputBaseFilename=mibo-{#AppVersion}-setup
SetupIconFile=..\..\mibo\static\app.ico
UninstallDisplayIcon={app}\mibo.exe
UninstallDisplayName=Mibo
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; The language the system uses, English otherwise.
ShowLanguageDialog=no
LanguageDetectionMethod=uilanguage
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
; Inno Setup ships no Simplified Chinese: this file translates the pages this setup shows.
Name: "zh"; MessagesFile: "compiler:Default.isl,ChineseSimplified.isl"

[CustomMessages]
; Chinese: in ChineseSimplified.isl.
en.StartAtSignIn=Start Mibo when I sign in
en.NotAsAdmin=Mibo installs for the person signed in and is not meant to be run as an administrator. Continue?

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
; Only on a first install: after that the app's own setting decides, and an
; upgrade leaves the Startup link as it is.
Name: "startup"; Description: "{cm:StartAtSignIn}"; GroupDescription: "{cm:AutoStartProgramGroupDescription}"; Check: not IsUpgrade

[InstallDelete]
; A new version's files replace the old ones whole.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
; The frozen folder holds LICENSE.txt, NOTICE.txt and THIRD_PARTY_NOTICES.txt beside mibo.exe (mibo.spec,
; tools/notices.py), as Python's installer puts its LICENSE.txt; like it, no licence page is shown.
Source: "dist\mibo\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Dirs]
; The shortcuts start in it; the app fills it, and it stays after an uninstall.
Name: "{code:DataHome}"; Flags: uninsneveruninstall

[Icons]
Name: "{userprograms}\Mibo"; Filename: "{app}\mibo.exe"; Parameters: "start --home ""{code:DataHome}"""; WorkingDir: "{code:DataHome}"; IconFilename: "{app}\_internal\mibo\static\app.ico"; Comment: "Mibo"
Name: "{userdesktop}\Mibo"; Filename: "{app}\mibo.exe"; Parameters: "start --home ""{code:DataHome}"""; WorkingDir: "{code:DataHome}"; IconFilename: "{app}\_internal\mibo\static\app.ico"; Comment: "Mibo"; Tasks: desktopicon
; At sign-in it stays behind its notification-area icon, as the app's own setting makes it.
Name: "{userstartup}\Mibo"; Filename: "{app}\mibo.exe"; Parameters: "start --home ""{code:DataHome}"" --background"; WorkingDir: "{code:DataHome}"; IconFilename: "{app}\_internal\mibo\static\app.ico"; Comment: "Mibo"; Tasks: startup

[Run]
Filename: "{app}\mibo.exe"; Parameters: "start --home ""{code:DataHome}"""; WorkingDir: "{code:DataHome}"; Description: "{cm:LaunchProgram,Mibo}"; Flags: nowait postinstall skipifsilent
; The app's own update (mibo/updates.py) runs setup silently with /RESTARTHOME: the app opens again on that home.
Filename: "{app}\mibo.exe"; Parameters: "start --home ""{code:RestartHome}"" --restart"; WorkingDir: "{code:RestartHome}"; Flags: nowait; Check: Restarting

[UninstallRun]
; Windows' limits (mibo/shell/guards.py): each place's permissions put back as they were, the home's too.
Filename: "{app}\mibo.exe"; Parameters: "guards remove --home ""{code:DataHome}"""; Flags: runhidden waituntilterminated; RunOnceId: "RemoveGuards"
; The stronger limits, when they were set up (mibo/shell/netguard.py): removed through the administrator prompt.
Filename: "{app}\mibo.exe"; Parameters: "netguard off ""{code:HardeningRecord}"" -"; Verb: "runas"; Flags: shellexec runhidden waituntilterminated; Check: HardeningOn; RunOnceId: "RemoveHardening"

[Code]
{ As VS Code's user installer asks (build/win32/code.iss, MIT): a per-user install run elevated writes into the
  administrator's own profile and follows the person's paths with an administrator's rights. }
function InitializeSetup: Boolean;
begin
  Result := True;
  if not WizardSilent and IsAdmin then
    Result := MsgBox(CustomMessage('NotAsAdmin'), mbError, MB_OKCANCEL) = IDOK;
end;

{ The home the app uses with no --home: AGENT_HOME, else ~\mibo,
  written as the app writes it (~ expanded, backslashes, none at the end). }
function DataHome(Param: String): String;
var
  Home: String;
begin
  Home := Trim(GetEnv('AGENT_HOME'));
  StringChangeEx(Home, '/', '\', True);
  if Home = '' then
    Home := '~\mibo';
  if (Home = '~') or (Copy(Home, 1, 2) = '~\') then
    Home := GetEnv('USERPROFILE') + Copy(Home, 2, MaxInt);
  Result := RemoveBackslashUnlessRoot(Home);
end;

{ Set by the app's own update (mibo/updates.py installer_command): the home to open the app on afterwards,
  and the app's process, which setup waits for before it replaces its files. }
function RestartHome(Param: String): String;
begin
  Result := ExpandConstant('{param:RESTARTHOME|}');
end;

function Restarting: Boolean;
begin
  Result := WizardSilent and (RestartHome('') <> '');
end;

function OpenProcess(Access: DWORD; Inherit: BOOL; ProcessId: DWORD): THandle;
  external 'OpenProcess@kernel32.dll stdcall';
function WaitForSingleObject(Handle: THandle; Milliseconds: DWORD): DWORD;
  external 'WaitForSingleObject@kernel32.dll stdcall';
function CloseHandle(Handle: THandle): BOOL;
  external 'CloseHandle@kernel32.dll stdcall';

var
  Installed: Boolean;

{ Before files are checked for being in use: the app that started the update has closed, or a minute passed. }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Process: THandle;
begin
  Result := '';
  if StrToIntDef(ExpandConstant('{param:WAITPID|0}'), 0) <= 0 then
    Exit;
  { SYNCHRONIZE }
  Process := OpenProcess($00100000, False, StrToIntDef(ExpandConstant('{param:WAITPID|0}'), 0));
  if Process <> 0 then
  begin
    WaitForSingleObject(Process, 60000);
    CloseHandle(Process);
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
    Installed := True;
end;

{ An update that did not install opens the copy that is still there, so the app is never left closed. }
procedure DeinitializeSetup;
var
  Code: Integer;
begin
  if not Restarting or Installed then
    Exit;
  try
    if FileExists(ExpandConstant('{app}\mibo.exe')) then
      Exec(ExpandConstant('{app}\mibo.exe'), 'start --home "' + RestartHome('') + '" --restart', RestartHome(''),
        SW_SHOWNORMAL, ewNoWait, Code);
  except
  end;
end;

{ The stronger limits' record, which says whether they are on. }
function HardeningRecord(Param: String): String;
begin
  Result := DataHome('') + '\runtime\desktop\netguard.json';
end;

function HardeningOn: Boolean;
var
  Text: AnsiString;
begin
  Result := LoadStringFromFile(HardeningRecord(''), Text) and (Pos('"on": true', String(Text)) > 0);
end;

function IsUpgrade: Boolean;
begin
  Result := RegValueExists(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{' + '{#AppGuid}' + '}_is1', 'Inno Setup: App Path');
end;

{ The app's settings can make these links again after setup; take away the ones that open this copy. }
procedure RemoveOwnLink(Shell: Variant; Path: String);
var
  Link: Variant;
begin
  if not FileExists(Path) then
    Exit;
  Link := Shell.CreateShortcut(Path);
  if CompareText(Link.TargetPath, ExpandConstant('{app}\mibo.exe')) = 0 then
    DeleteFile(Path);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Shell: Variant;
begin
  if CurUninstallStep <> usUninstall then
    Exit;
  Shell := CreateOleObject('WScript.Shell');
  RemoveOwnLink(Shell, ExpandConstant('{userdesktop}\Mibo.lnk'));
  RemoveOwnLink(Shell, ExpandConstant('{userprograms}\Mibo.lnk'));
  RemoveOwnLink(Shell, ExpandConstant('{userstartup}\Mibo.lnk'));
end;
