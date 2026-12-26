; Inno Setup 6: the frozen folder (PyInstaller, dist\mibo) as
; dist\mibo-<version>-setup.exe. build.ps1 passes the version:
;   ISCC.exe /DAppVersion=0.6.0 /DAppMegabytes=400 mibo.iss
; Per user, no administrator. The shortcuts are the ones `mibo shortcut`
; writes, so the app's own settings see them as its own; the data home
; (~\mibo, as the pip install has it) stays unless its person says otherwise at the uninstall.

#ifndef AppVersion
  #error Pass the version: ISCC /DAppVersion=x.y.z mibo.iss
#endif
; The free space an install needs: the frozen folder's size and a little to spare (build.ps1).
#ifndef AppMegabytes
  #error Pass the space the program needs: ISCC /DAppMegabytes=n mibo.iss
#endif
#define AppGuid "AF8FF5B8-8FFF-4334-8BA1-90764370CEC9"
; What Windows runs once at the next sign-in (GoOnAtSignIn).
#define RunOnce "Software\Microsoft\Windows\CurrentVersion\RunOnce"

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
en.NotAsAdmin=Mibo installs only for the person signed in, so it shouldn't run as administrator. Continue anyway?
en.CloseMibo=Mibo is still running. Right-click its icon in the notification area, choose Quit, then choose Retry. If Mibo is also open with another folder (--home), quit that one too.
en.NoRoom=Not enough disk space: Mibo needs %1 MB and %2 MB is free. Nothing was changed.
en.EraseData=Permanently delete the data in %1 too? It includes the character, memory, all chats, settings, API keys, skills, connectors and website sign-ins.%n%nChoose No to keep it for the next time you install Mibo. Backups are kept either way.
en.InUse=Mibo's files are in use, so nothing was changed. Quit Mibo and any program using its files, or restart the computer, then run the installer again.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
; Only on a first install: after that the app's own setting decides, and an
; upgrade leaves the Startup link as it is.
Name: "startup"; Description: "{cm:StartAtSignIn}"; GroupDescription: "{cm:AutoStartProgramGroupDescription}"; Check: not IsUpgrade

[Files]
; The frozen folder holds LICENSE.txt, NOTICE.txt and THIRD_PARTY_NOTICES.txt beside mibo.exe (mibo.spec,
; tools/notices.py), as Python's installer puts its LICENSE.txt; like it, no licence page is shown. Copied beside the version
; that is there, which an icon pressed meanwhile opens whole; the two change places once all of it stands (SwapIn).
Source: "dist\mibo\*"; DestDir: "{app}\new"; Flags: ignoreversion recursesubdirs createallsubdirs

[Dirs]
; The shortcuts start in it; the app fills it, and it stays after an uninstall.
Name: "{code:DataHome}"; Flags: uninsneveruninstall

[UninstallDelete]
; The program, which Setup knows only by where it was copied first; and what is left where an update was cut off (SetAside
; below), a file half copied among them.
Type: files; Name: "{app}\mibo.exe"
Type: files; Name: "{app}\*.txt"
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\new"
Type: files; Name: "{app}\is-*.tmp"
Type: files; Name: "{app}\mibo.exe.old"
Type: filesandordirs; Name: "{app}\_internal.old"

[Icons]
; Setup makes these once every file is copied.
Name: "{userprograms}\Mibo"; Filename: "{app}\mibo.exe"; Parameters: "start --home ""{code:DataHome}"""; WorkingDir: "{code:DataHome}"; IconFilename: "{app}\_internal\mibo\static\app.ico"; Comment: "Mibo"; BeforeInstall: SwapIn
Name: "{userdesktop}\Mibo"; Filename: "{app}\mibo.exe"; Parameters: "start --home ""{code:DataHome}"""; WorkingDir: "{code:DataHome}"; IconFilename: "{app}\_internal\mibo\static\app.ico"; Comment: "Mibo"; Tasks: desktopicon
; At sign-in it stays behind its notification-area icon, as the app's own setting makes it.
Name: "{userstartup}\Mibo"; Filename: "{app}\mibo.exe"; Parameters: "start --home ""{code:DataHome}"" --background"; WorkingDir: "{code:DataHome}"; IconFilename: "{app}\_internal\mibo\static\app.ico"; Comment: "Mibo"; Tasks: startup

[Run]
Filename: "{app}\mibo.exe"; Parameters: "start --home ""{code:DataHome}"""; WorkingDir: "{code:DataHome}"; Description: "{cm:LaunchProgram,Mibo}"; Flags: nowait postinstall skipifsilent
; The app's own update (mibo/updates.py) runs setup silently with /RESTARTHOME: the app opens again on that home.
Filename: "{app}\mibo.exe"; Parameters: "start --home ""{code:RestartHome}"" --restart"; WorkingDir: "{code:RestartHome}"; Flags: nowait; Check: Restarting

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

{ An update that waited until the person quit (updates.at_quit) leaves the app closed, unless they opened it meanwhile. }
var
  Reopened: Boolean;

function Restarting: Boolean;
begin
  Result := WizardSilent and (RestartHome('') <> '') and (Reopened or (ExpandConstant('{param:STAYCLOSED|0}') = '0'));
end;

function OpenProcess(Access: DWORD; Inherit: BOOL; ProcessId: DWORD): THandle;
  external 'OpenProcess@kernel32.dll stdcall';
function WaitForSingleObject(Handle: THandle; Milliseconds: DWORD): DWORD;
  external 'WaitForSingleObject@kernel32.dll stdcall';
function CloseHandle(Handle: THandle): BOOL;
  external 'CloseHandle@kernel32.dll stdcall';
procedure ExitProcess(Code: Cardinal);
  external 'ExitProcess@kernel32.dll stdcall';

var
  Installed, IsSetAside, EraseData: Boolean;
  WhyInUse: String;

{ Windows lets nobody write to a program that runs. Its folder can be moved even then, so a rename says nothing. }
function AppRuns: Boolean;
var
  Stream: TFileStream;
begin
  Result := False;
  if not FileExists(ExpandConstant('{app}\mibo.exe')) then
    Exit;
  try
    Stream := TFileStream.Create(ExpandConstant('{app}\mibo.exe'), fmOpenWrite or fmShareDenyNone);
    Stream.Free;
  except
    WhyInUse := GetExceptionMessage;
    Result := True;
  end;
end;

{ Asks the app open on Home to close (`mibo quit`, mibo/app/running.py) and waits for the program to end. Once the new
  version is copied it asks, as 0.5.0 answers `mibo quit` but does not know it itself. A copy that stays (one open on
  another home) is the person's to close. }
function AppClosed(Home: String): Boolean;
var
  Asks: String;
  Code, Tries: Integer;
begin
  Asks := ExpandConstant('{app}\new\mibo.exe');
  if not FileExists(Asks) then
    Asks := ExpandConstant('{app}\mibo.exe');
  repeat
    if AppRuns then
      Exec(Asks, 'quit --home "' + Home + '"', '', SW_HIDE, ewWaitUntilTerminated, Code);
    for Tries := 1 to 50 do
      if AppRuns then
        Sleep(200);
    Result := not AppRuns;
    if not Result then
      Log('mibo.exe is still in use: ' + WhyInUse);
  until Result or (SuppressibleMsgBox(CustomMessage('CloseMibo'), mbError, MB_RETRYCANCEL, IDCANCEL) <> IDRETRY);
end;

{ Name to Name.old in the program's folder, or back in place of what stands there; tried again for ten seconds, as an
  antivirus or a backup holds a file it reads. }
function Moved(Name: String; Back: Boolean): Boolean;
var
  Path: String;
  Tries: Integer;
begin
  Path := ExpandConstant('{app}\') + Name;
  Result := False;
  for Tries := 1 to 20 do
  begin
    if Back then
    begin
      DelTree(Path, False, True, True);
      Result := RenameFile(Path + '.old', Path);
    end
    else
      Result := RenameFile(Path, Path + '.old');
    if Result then
      Exit;
    Sleep(500);
  end;
  Log(Path + ' could not be moved');
end;

{ The version set aside, where it was. mibo.exe.old is there for as long as the new version is not installed whole
  (SetAside, CurStepChanged), an update cut off by a crash or the power included. False: it is still set aside. }
function PutBack: Boolean;
begin
  Result := not FileExists(ExpandConstant('{app}\mibo.exe.old'));
  if Result then
    Exit;
  if DirExists(ExpandConstant('{app}\_internal.old')) then
    if not Moved('_internal', True) then
      Exit;
  Result := Moved('mibo.exe', True);
end;

{ An update the power or a crash cuts off just as the versions change places leaves no program to open: for as long as that
  takes, Windows is to run this Setup again at the next sign-in (RunOnce, which takes a command of 260 characters at most). }
procedure GoOnAtSignIn(On: Boolean);
var
  Command: String;
begin
  Command := '"' + ExpandConstant('{srcexe}') + '" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART';
  if Restarting then
    Command := Command + ' /RESTARTHOME="' + RestartHome('') + '"';
  if On and (Length(Command) <= 260) then
    RegWriteStringValue(HKCU, '{#RunOnce}', 'Mibo', Command)
  else
    RegDeleteValue(HKCU, '{#RunOnce}', 'Mibo');
end;

{ The installed version is kept until the new one is there: its program and its libraries, which fit only each other. }
function SetAside: Boolean;
begin
  Result := True;
  if not FileExists(ExpandConstant('{app}\mibo.exe')) then
  begin
    DelTree(ExpandConstant('{app}\_internal'), True, True, True);
    Exit;
  end;
  IsSetAside := True;
  GoOnAtSignIn(True);
  Result := Moved('mibo.exe', False);
  if Result and DirExists(ExpandConstant('{app}\_internal')) then
    Result := Moved('_internal', False);
  if not Result then
    PutBack;
end;

{ The new version's folder and files moved from Name in "new" to their place beside it. }
function MovedIn(Name: String): Boolean;
var
  Tries: Integer;
begin
  Result := False;
  for Tries := 1 to 20 do
  begin
    DeleteFile(ExpandConstant('{app}\') + Name);
    Result := RenameFile(ExpandConstant('{app}\new\') + Name, ExpandConstant('{app}\') + Name);
    if Result then
      Exit;
    Sleep(500);
  end;
  Log(Name + ' could not be moved in');
end;

{ What stands beside the program, before the two that fit only each other: a file somebody holds stops it here. }
function TextsIn: Boolean;
var
  Found: TFindRec;
begin
  Result := True;
  if FindFirst(ExpandConstant('{app}\new\*.txt'), Found) then
  try
    repeat
      Result := MovedIn(Found.Name);
    until not Result or not FindNext(Found);
  finally
    FindClose(Found);
  end;
end;

{ The person's home, of the update or as the app finds it. }
function HomeNow: String;
begin
  Result := RestartHome('');
  if Result = '' then
    Result := DataHome('');
end;

{ An update that did not install puts the version before back and opens it, so the app is never left broken or closed. }
procedure GoBack;
var
  Code: Integer;
begin
  if IsSetAside and not Installed then
    PutBack;
  if IsSetAside then
    GoOnAtSignIn(False);
  if not Restarting or Installed then
    Exit;
  try
    if FileExists(ExpandConstant('{app}\mibo.exe')) then
      Exec(ExpandConstant('{app}\mibo.exe'), 'start --home "' + RestartHome('') + '" --restart', RestartHome(''),
        SW_SHOWNORMAL, ewNoWait, Code);
  except
  end;
end;

{ Every file is copied: the version before goes and the new one takes its place, in a moment. An icon pressed while they
  were copied opened the version before, which is asked to close. }
procedure SwapIn;
var
  Tries: Integer;
begin
  Reopened := Reopened or AppRuns;
  for Tries := 1 to 3 do
    if AppRuns then
      AppClosed(HomeNow);
  if not AppRuns then
    if TextsIn then
      if SetAside then
        if MovedIn('_internal') and MovedIn('mibo.exe') then
        begin
          DelTree(ExpandConstant('{app}\new'), True, True, True);
          Exit;
        end;
  { Setup cannot be told to stop here: the version before goes back, is opened where it was, and Setup ends. }
  SuppressibleMsgBox(CustomMessage('InUse'), mbError, MB_OK, IDOK);
  DelTree(ExpandConstant('{app}\new'), True, True, True);
  GoBack;
  ExitProcess(4);
end;

{ Before files are checked for being in use: the app that started the update has closed, or a minute passed. A message
  stops Setup with the installed version as it was. }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Process: THandle;
  Room, Total: Cardinal;
  Tries: Integer;
begin
  if StrToIntDef(ExpandConstant('{param:WAITPID|0}'), 0) > 0 then
  begin
    { SYNCHRONIZE }
    Process := OpenProcess($00100000, False, StrToIntDef(ExpandConstant('{param:WAITPID|0}'), 0));
    if Process <> 0 then
    begin
      WaitForSingleObject(Process, 60000);
      CloseHandle(Process);
    end;
    { The app's own helpers, the same program, end a moment after it. }
    for Tries := 1 to 15 do
      if AppRuns then
        Sleep(200);
    Reopened := AppRuns;
  end;
  Result := CustomMessage('InUse');
  { Not put back, _internal.old is the only whole copy, which the next line would delete. }
  if not AppClosed(HomeNow) or not PutBack then
    Exit;
  DelTree(ExpandConstant('{app}\_internal.old'), True, True, True);
  DelTree(ExpandConstant('{app}\new'), True, True, True);
  DelTree(ExpandConstant('{app}\is-*.tmp'), False, True, False);
  if GetSpaceOnDisk(ExtractFileDrive(ExpandConstant('{app}')) + '\', True, Room, Total) and (Room < {#AppMegabytes}) then
    Result := FmtMessage(CustomMessage('NoRoom'), ['{#AppMegabytes}', IntToStr(Room)])
  else
    Result := '';
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Tries: Integer;
begin
  if CurStep <> ssPostInstall then
    Exit;
  Installed := True;
  { mibo.exe.old first: while it is there, the next Setup puts the version before back (PutBack). }
  for Tries := 1 to 20 do
    if FileExists(ExpandConstant('{app}\mibo.exe.old')) and not DeleteFile(ExpandConstant('{app}\mibo.exe.old')) then
      Sleep(500);
  if not FileExists(ExpandConstant('{app}\mibo.exe.old')) then
    DelTree(ExpandConstant('{app}\_internal.old'), True, True, True);
end;

procedure DeinitializeSetup;
begin
  GoBack;
end;

{ The stronger limits' record, which says whether they are on. }
function HardeningRecord(Param: String): String;
begin
  Result := DataHome('') + '\runtime\desktop\netguard.json';
end;

{ The record's own "on", at its one space of indent; its list of past changes holds others further in. }
function HardeningOn: Boolean;
var
  Text: AnsiString;
begin
  Result := LoadStringFromFile(HardeningRecord(''), Text) and (Pos(#10' "on": true', String(Text)) > 0);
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

{ What the program itself takes away, while it is there: the stronger limits, through the administrator prompt; then the
  person's data and keys when they asked for it, or each place's permissions put back as they were, the home's too
  (mibo/shell/netguard.py, mibo/panels/desk.py erase, mibo/shell/guards.py). Here and not in [UninstallRun], whose
  checks Setup answers as it installs: limits set up later would stay. }
procedure RemoveOwn;
var
  App, Command: String;
  Code: Integer;
begin
  App := ExpandConstant('{app}\mibo.exe');
  if HardeningOn then
    ShellExec('runas', App, 'netguard off "' + HardeningRecord('') + '" -', '', SW_HIDE, ewWaitUntilTerminated, Code);
  if EraseData then
    Command := 'erase --yes'
  else
    Command := 'guards remove';
  Exec(App, Command + ' --home "' + DataHome('') + '"', '', SW_HIDE, ewWaitUntilTerminated, Code);
end;

{ Asked, or told by /ERASEDATA=1; a silent uninstall keeps the data. }
function ToErase: Boolean;
begin
  if ExpandConstant('{param:ERASEDATA|0}') = '1' then
    Result := True
  else
    Result := not UninstallSilent and DirExists(DataHome('') + '\runtime') and
      (MsgBox(FmtMessage(CustomMessage('EraseData'), [DataHome('')]), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Shell: Variant;
begin
  { After the question whether to uninstall, before anything goes: a running app would hold its files and put the
    limits "guards remove" takes away back. }
  if CurUninstallStep = usAppMutexCheck then
  begin
    if not AppClosed(DataHome('')) then
      Abort;
    EraseData := ToErase;
  end;
  { What an earlier version's [UninstallRun], kept in the uninstaller's record, wrote in the erased home. }
  if (CurUninstallStep = usPostUninstall) and EraseData then
  begin
    DelTree(DataHome('') + '\runtime', True, True, True);
    RemoveDir(DataHome(''));
  end;
  if CurUninstallStep <> usUninstall then
    Exit;
  RemoveOwn;
  { An update cut off just before would install Mibo again at the next sign-in. }
  RegDeleteValue(HKCU, '{#RunOnce}', 'Mibo');
  Shell := CreateOleObject('WScript.Shell');
  RemoveOwnLink(Shell, ExpandConstant('{userdesktop}\Mibo.lnk'));
  RemoveOwnLink(Shell, ExpandConstant('{userprograms}\Mibo.lnk'));
  RemoveOwnLink(Shell, ExpandConstant('{userstartup}\Mibo.lnk'));
end;
