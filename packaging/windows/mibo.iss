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
; The rest of mibo/locales, named as there without the hyphen, as the app's update asks for its language (/LANG,
; mibo/updates.py installer_command): Traditional Chinese as Simplified, the others in Inno Setup's own translations.
Name: "zhTW"; MessagesFile: "compiler:Default.isl,ChineseTraditional.isl"
Name: "de"; MessagesFile: "compiler:Languages\German.isl"
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"
Name: "ja"; MessagesFile: "compiler:Languages\Japanese.isl"
Name: "ko"; MessagesFile: "compiler:Languages\Korean.isl"
Name: "ptBR"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"

[CustomMessages]
; Chinese: in ChineseSimplified.isl.
en.StartAtSignIn=Start Mibo when I sign in
en.NotAsAdmin=Mibo installs only for the person signed in, so it shouldn't run as administrator. Continue anyway?
en.CloseMibo=Mibo is still running. Right-click its icon in the notification area, choose Quit, then choose Retry. If Mibo is also open with another folder (--home), quit that one too.
en.NoRoom=Not enough disk space: Mibo needs %1 MB and %2 MB is free. Nothing was changed.
en.EraseData=Permanently delete the data in %1 too? It includes the character, memory, all chats, settings, API keys, skills, connectors and website sign-ins.%n%nChoose No to keep it for the next time you install Mibo. Backups are kept either way.
en.InUse=Mibo's files are in use, so nothing was changed. Quit Mibo and any program using its files, or restart the computer, then run the installer again.
de.StartAtSignIn=Mibo bei der Anmeldung starten
de.NotAsAdmin=Mibo wird nur für die angemeldete Person installiert und sollte daher nicht als Administrator ausgeführt werden. Trotzdem fortfahren?
de.CloseMibo=Mibo wird noch ausgeführt. Klicken Sie im Infobereich mit der rechten Maustaste auf das Mibo-Symbol, wählen Sie „Beenden“ und anschließend „Wiederholen“. Wenn Mibo auch mit einem anderen Ordner (--home) geöffnet ist, beenden Sie es dort ebenfalls.
de.NoRoom=Nicht genügend Speicherplatz: Mibo benötigt %1 MB, verfügbar sind %2 MB. Es wurde nichts geändert.
de.EraseData=Sollen die Daten in %1 ebenfalls endgültig gelöscht werden? Dazu gehören der Charakter, das Gedächtnis, alle Chats, Einstellungen, API-Schlüssel, Skills, Connectors und Website-Anmeldungen.%n%nWählen Sie „Nein“, um sie für die nächste Installation von Mibo zu behalten. Sicherungen bleiben in jedem Fall erhalten.
de.InUse=Dateien von Mibo werden verwendet, daher wurde nichts geändert. Beenden Sie Mibo und alle Programme, die seine Dateien verwenden, oder starten Sie den Computer neu, und führen Sie das Installationsprogramm dann erneut aus.
es.StartAtSignIn=Iniciar Mibo al iniciar sesión
es.NotAsAdmin=Mibo se instala solo para la persona que ha iniciado sesión, por lo que no debe ejecutarse como administrador. ¿Desea continuar de todos modos?
es.CloseMibo=Mibo sigue en ejecución. Haga clic con el botón derecho en su icono del área de notificación, elija «Salir» y, a continuación, «Reintentar». Si Mibo también está abierto con otra carpeta (--home), ciérrelo también.
es.NoRoom=No hay suficiente espacio en disco: Mibo necesita %1 MB y hay %2 MB libres. No se ha cambiado nada.
es.EraseData=¿Eliminar también de forma permanente los datos de %1? Incluyen el personaje, la memoria, todos los chats, la configuración, las claves de API, las habilidades, los conectores y los inicios de sesión en sitios web.%n%nElija «No» para conservarlos para la próxima vez que instale Mibo. Las copias de seguridad se conservan en cualquier caso.
es.InUse=Los archivos de Mibo están en uso, por lo que no se ha cambiado nada. Cierre Mibo y cualquier programa que use sus archivos, o reinicie el equipo, y vuelva a ejecutar el instalador.
fr.StartAtSignIn=Démarrer Mibo à l’ouverture de session
fr.NotAsAdmin=Mibo s’installe uniquement pour la personne connectée ; il ne doit donc pas être exécuté en tant qu’administrateur. Continuer quand même ?
fr.CloseMibo=Mibo est toujours en cours d’exécution. Cliquez avec le bouton droit sur son icône dans la zone de notification, choisissez « Quitter », puis « Réessayer ». Si Mibo est aussi ouvert avec un autre dossier (--home), quittez-le également.
fr.NoRoom=Espace disque insuffisant : Mibo a besoin de %1 Mo et %2 Mo sont disponibles. Rien n’a été modifié.
fr.EraseData=Supprimer aussi définitivement les données de %1 ? Elles comprennent le personnage, la mémoire, toutes les conversations, les paramètres, les clés d’API, les compétences, les connecteurs et les connexions aux sites web.%n%nChoisissez « Non » pour les conserver en vue d’une prochaine installation de Mibo. Les sauvegardes sont conservées dans tous les cas.
fr.InUse=Les fichiers de Mibo sont en cours d’utilisation ; rien n’a été modifié. Quittez Mibo et tout programme qui utilise ses fichiers, ou redémarrez l’ordinateur, puis relancez le programme d’installation.
ja.StartAtSignIn=サインイン時に Mibo を起動する
ja.NotAsAdmin=Mibo はサインインしているユーザーのみにインストールされるため、管理者として実行しないでください。このまま続行しますか?
ja.CloseMibo=Mibo はまだ実行中です。通知領域の Mibo アイコンを右クリックして [終了] を選択し、[再試行] を選択してください。別のフォルダー (--home) で開いている Mibo がある場合は、それも終了してください。
ja.NoRoom=ディスクの空き容量が不足しています。Mibo には %1 MB が必要ですが、空き容量は %2 MB です。何も変更されていません。
ja.EraseData=%1 内のデータも完全に削除しますか? キャラクター、記憶、すべてのチャット、設定、API キー、スキル、コネクタ、Web サイトのサインイン情報が含まれます。%n%n次に Mibo をインストールするときのために残す場合は [いいえ] を選択してください。バックアップはどちらの場合も保持されます。
ja.InUse=Mibo のファイルが使用中のため、何も変更されていません。Mibo とそのファイルを使用しているプログラムを終了するか、コンピューターを再起動してから、インストーラーをもう一度実行してください。
ko.StartAtSignIn=로그인할 때 Mibo 시작
ko.NotAsAdmin=Mibo는 로그인한 사용자에게만 설치되므로 관리자 권한으로 실행하지 않는 것이 좋습니다. 계속하시겠습니까?
ko.CloseMibo=Mibo가 아직 실행 중입니다. 알림 영역의 Mibo 아이콘을 마우스 오른쪽 단추로 클릭하고 [종료]를 선택한 다음 [다시 시도]를 선택하세요. 다른 폴더(--home)로 열린 Mibo가 있으면 그것도 종료하세요.
ko.NoRoom=디스크 공간이 부족합니다. Mibo에 %1MB가 필요하지만 사용 가능한 공간은 %2MB입니다. 아무것도 변경되지 않았습니다.
ko.EraseData=%1의 데이터도 영구적으로 삭제하시겠습니까? 캐릭터, 기억, 모든 채팅, 설정, API 키, 스킬, 커넥터, 웹사이트 로그인 정보가 포함됩니다.%n%n다음에 Mibo를 설치할 때 사용하도록 보관하려면 [아니요]를 선택하세요. 백업은 어느 경우에나 보관됩니다.
ko.InUse=Mibo의 파일이 사용 중이므로 아무것도 변경되지 않았습니다. Mibo와 해당 파일을 사용하는 프로그램을 종료하거나 컴퓨터를 다시 시작한 다음 설치 프로그램을 다시 실행하세요.
ptBR.StartAtSignIn=Iniciar o Mibo ao entrar no Windows
ptBR.NotAsAdmin=O Mibo é instalado apenas para a pessoa conectada, portanto não deve ser executado como administrador. Deseja continuar mesmo assim?
ptBR.CloseMibo=O Mibo ainda está em execução. Clique com o botão direito no ícone dele na área de notificação, escolha “Sair” e depois “Repetir”. Se o Mibo também estiver aberto com outra pasta (--home), feche-o também.
ptBR.NoRoom=Espaço em disco insuficiente: o Mibo precisa de %1 MB e há %2 MB livres. Nada foi alterado.
ptBR.EraseData=Excluir também permanentemente os dados em %1? Eles incluem o personagem, a memória, todos os chats, as configurações, as chaves de API, as habilidades, os conectores e os logins em sites.%n%nEscolha “Não” para mantê-los para a próxima vez que instalar o Mibo. Os backups são mantidos em qualquer caso.
ptBR.InUse=Os arquivos do Mibo estão em uso, por isso nada foi alterado. Feche o Mibo e qualquer programa que use os arquivos dele, ou reinicie o computador, e execute o instalador novamente.
ru.StartAtSignIn=Запускать Mibo при входе в систему
ru.NotAsAdmin=Mibo устанавливается только для вошедшего пользователя, поэтому его не следует запускать от имени администратора. Всё равно продолжить?
ru.CloseMibo=Mibo всё ещё работает. Щёлкните правой кнопкой мыши значок Mibo в области уведомлений, выберите «Выйти», а затем «Повторить». Если Mibo также открыт с другой папкой (--home), закройте и его.
ru.NoRoom=Недостаточно места на диске: Mibo требуется %1 МБ, свободно %2 МБ. Ничего не изменено.
ru.EraseData=Также безвозвратно удалить данные в %1? Это персонаж, память, все чаты, настройки, ключи API, навыки, коннекторы и входы на сайты.%n%nВыберите «Нет», чтобы сохранить их до следующей установки Mibo. Резервные копии сохраняются в любом случае.
ru.InUse=Файлы Mibo используются, поэтому ничего не изменено. Закройте Mibo и все программы, использующие его файлы, или перезагрузите компьютер, а затем снова запустите установщик.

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

{ Set by the app's own update (mibo/updates.py installer_command): the home to open the app on afterwards. }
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

var
  { The app of the update was asked to close: one still running after that may be of another home (GoBack). }
  Asked: Boolean;

{ Asks the app open on Home to close (`mibo quit`, mibo/app/running.py) and waits for the program to end. Once the new
  version is copied it asks, as 0.5.0 answers `mibo quit` but does not know it itself. A copy that stays (one open on
  another home) is the person's to close. }
function AppClosed(Home: String): Boolean;
var
  Asks: String;
  Code, Tries: Integer;
begin
  Asked := True;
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

var
  Waited: Boolean;

{ An app that closes by itself once it starts the update (/WAITPID: 0.6.0 and earlier, and one left for the person's quit)
  has ended, or a minute passed; one running after it was opened meanwhile. Waited for once, as late as can be. }
procedure WaitForStarter;
var
  Process: THandle;
  Tries: Integer;
begin
  if Waited or (StrToIntDef(ExpandConstant('{param:WAITPID|0}'), 0) <= 0) then
    Exit;
  Waited := True;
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

{ Why an update stops, in words of its own that the app reads back from the log in any language (mibo/updates.py _why). }
procedure Stopped(Why: String);
begin
  Log('Mibo update stopped: ' + Why);
end;

{ An update that did not install puts the version before back and opens it, so the app is never left broken or closed. One
  that stopped before the app closed, asked or by itself (/WAITPID), leaves it open, saying so itself (mibo/updates.py
  _run); a copy open on another home does not keep this one closed. }
procedure GoBack;
var
  Code: Integer;
begin
  if IsSetAside and not Installed then
    PutBack;
  if IsSetAside then
    GoOnAtSignIn(False);
  if not Restarting or Installed or
    (AppRuns and not Asked and (StrToIntDef(ExpandConstant('{param:WAITPID|0}'), 0) <= 0)) then
    Exit;
  try
    if FileExists(ExpandConstant('{app}\mibo.exe')) then
      Exec(ExpandConstant('{app}\mibo.exe'), 'start --home "' + RestartHome('') + '" --restart', RestartHome(''),
        SW_SHOWNORMAL, ewNoWait, Code);
  except
  end;
end;

{ Every file is unpacked: only now is the app asked to close, the one that started the update and stayed open while they
  were (mibo/updates.py _run) or one an icon opened meanwhile, so it is closed for the swap and the new one's start alone;
  the version before goes and the new one takes its place, in a moment. }
procedure SwapIn;
var
  Tries: Integer;
begin
  WaitForStarter;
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
  if AppRuns then
    Stopped('in_use')
  else
    Stopped('held');
  SuppressibleMsgBox(CustomMessage('InUse'), mbError, MB_OK, IDOK);
  DelTree(ExpandConstant('{app}\new'), True, True, True);
  GoBack;
  ExitProcess(4);
end;

{ Before the new version is unpacked beside the one there, which stays open meanwhile (SwapIn closes it). A message stops
  Setup with the installed version as it was. }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Room, Total: Cardinal;
begin
  { An update that opens the app again shows its progress, which /SILENT shows, even under the /VERYSILENT that 0.6.0 and
    earlier pass: otherwise nothing is seen between the two windows (VS Code's quit-and-install runs its setup /silent). }
  if Restarting then
  begin
    WizardForm.Visible := True;
    WizardForm.Update;
  end;
  Result := CustomMessage('InUse');
  { A version set aside by an update cut off goes back over what may be running: only with nothing of it open. }
  if FileExists(ExpandConstant('{app}\mibo.exe.old')) then
  begin
    WaitForStarter;
    if not AppClosed(HomeNow) then
    begin
      Stopped('in_use');
      Exit;
    end;
  end;
  { Not put back, _internal.old is the only whole copy, which the next line would delete. }
  if not PutBack then
  begin
    Stopped('held');
    Exit;
  end;
  DelTree(ExpandConstant('{app}\_internal.old'), True, True, True);
  DelTree(ExpandConstant('{app}\new'), True, True, True);
  DelTree(ExpandConstant('{app}\is-*.tmp'), False, True, False);
  if GetSpaceOnDisk(ExtractFileDrive(ExpandConstant('{app}')) + '\', True, Room, Total) and (Room < {#AppMegabytes}) then
  begin
    Stopped('no_room');
    Result := FmtMessage(CustomMessage('NoRoom'), ['{#AppMegabytes}', IntToStr(Room)]);
  end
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
