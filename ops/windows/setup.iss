; The Windows setup program of the forecast (Inno Setup 6.3 or newer). Built by ops/windows/build.py, which prepares
; the folder "Stage": python\ (Python with all packages) and app\ (the code and the model files of the release).
;
; What Setup does on the user's machine:
;   - copies both folders to %LOCALAPPDATA%\Programs\FRA Forecast (no administrator rights, nothing outside the profile)
;   - puts "FRA Forecast" on the desktop and into the Start menu (opens the page) and into the Startup folder
;     (starts the service at sign-in), all through ops/background.py
;   - starts the service and, on the last page, offers to open the page
; Installing again over an existing installation updates it: the service is stopped, the program files are replaced,
; app\data (this installation's forecasts and record) stays.
; Removing it (Windows Settings > Apps) stops the service and deletes everything except what the installation
; collected in app\data (its forecasts, the record, the logs); it asks whether that should go too.
; Silent: Setup.exe /VERYSILENT, unins000.exe /VERYSILENT [/DELETEDATA].

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef Stage
  #define Stage "..\..\build\windows\stage"
#endif
#ifndef OutDir
  #define OutDir "..\..\dist"
#endif
#define AppName "FRA Forecast"
#define Py "{app}\python\pythonw.exe"
#define AppDir "{app}\app"
#define Icon "{app}\app\ops\windows\fra.ico"

[Setup]
AppId={{6B3D2C0E-5F0A-4C57-9C1B-FA25070A1801}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=jonassneu
AppPublisherURL=https://github.com/jonassneu/fraalliance-hackmeck
AppSupportURL=https://github.com/jonassneu/fraalliance-hackmeck/blob/main/SETUP.md
VersionInfoVersion={#AppVersion}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
WizardStyle=modern
DisableWelcomePage=yes
DisableDirPage=yes
DisableProgramGroupPage=yes
ShowLanguageDialog=no
CloseApplications=no
SetupIconFile=fra.ico
UninstallDisplayIcon={#Icon}
UninstallDisplayName={#AppName}
OutputDir={#OutDir}
; one name for every version, so that .../releases/latest/download/FRA-Forecast-Setup.exe is always the newest
OutputBaseFilename=FRA-Forecast-Setup
SolidCompression=yes
LZMAUseSeparateProcess=yes
#ifdef Fast
Compression=lzma2/fast
LZMANumBlockThreads=4
#else
Compression=lzma2/max
#endif

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "de"; MessagesFile: "compiler:Languages\German.isl"

[CustomMessages]
en.OpenPage=Open {#AppName}
de.OpenPage={#AppName} öffnen
en.OpenComment=Which way planes take off and land at Frankfurt Airport, for the next 48 hours
de.OpenComment=In welche Richtung am Flughafen Frankfurt gestartet und gelandet wird, für die nächsten 48 Stunden
en.StopName=Stop {#AppName}
de.StopName={#AppName} beenden
en.StopComment=Stops the forecast until the next sign-in or until it is opened again
de.StopComment=Beendet die Prognose bis zur nächsten Anmeldung oder bis sie wieder geöffnet wird
en.Starting=Starting the forecast...
de.Starting=Die Prognose wird gestartet ...
en.StopFailed={#AppName} is running and could not be stopped. Sign out of Windows and in again, then start Setup once more.
de.StopFailed={#AppName} läuft und konnte nicht beendet werden. Bitte von Windows ab- und wieder anmelden und Setup dann noch einmal starten.
en.OtherInstall={#AppName} was installed on this computer with the one line for PowerShell. Remove it first (Windows Settings > Apps); its forecasts and record can stay. Then start Setup again.
de.OtherInstall={#AppName} wurde auf diesem Rechner mit der einen Zeile für PowerShell installiert. Bitte zuerst entfernen (Windows-Einstellungen > Apps); die Prognosen und die Trefferbilanz können bleiben. Danach Setup noch einmal starten.
en.StopFailedUninstall={#AppName} is running and could not be stopped. Sign out of Windows and in again, then remove it once more.
de.StopFailedUninstall={#AppName} läuft und konnte nicht beendet werden. Bitte von Windows ab- und wieder anmelden und das Entfernen dann noch einmal starten.
en.DeleteData=Also delete the forecasts and the record this installation has collected?%n%nNo keeps them in the installation folder, for a later installation.
de.DeleteData=Auch die Prognosen und die Trefferbilanz löschen, die diese Installation gesammelt hat?%n%nNein behält sie im Installationsordner, für eine spätere Installation.

[InstallDelete]
; an update: program files of the version before, also those the new version no longer has. app\data stays.
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{#AppDir}\fra"
Type: filesandordirs; Name: "{#AppDir}\ops"
Type: filesandordirs; Name: "{#AppDir}\experiments"
Type: filesandordirs; Name: "{#AppDir}\assets"
Type: filesandordirs; Name: "{#AppDir}\docs"
Type: filesandordirs; Name: "{#AppDir}\research"
Type: filesandordirs; Name: "{#AppDir}\tests"

[Files]
Source: "{#Stage}\python\*"; DestDir: "{app}\python"; Flags: recursesubdirs createallsubdirs ignoreversion
; the model files are read-only (a variant's files never change), on disk and in a later version of Setup
Source: "{#Stage}\app\*"; DestDir: "{#AppDir}"; Flags: recursesubdirs createallsubdirs ignoreversion overwritereadonly uninsremovereadonly

[Icons]
Name: "{group}\{#AppName}"; Filename: "{#Py}"; Parameters: "-m ops.background open"; WorkingDir: "{#AppDir}"; IconFilename: "{#Icon}"; Comment: "{cm:OpenComment}"
Name: "{group}\{cm:StopName}"; Filename: "{#Py}"; Parameters: "-m ops.background stop"; WorkingDir: "{#AppDir}"; IconFilename: "{#Icon}"; Comment: "{cm:StopComment}"
Name: "{autodesktop}\{#AppName}"; Filename: "{#Py}"; Parameters: "-m ops.background open"; WorkingDir: "{#AppDir}"; IconFilename: "{#Icon}"; Comment: "{cm:OpenComment}"
Name: "{userstartup}\{#AppName}"; Filename: "{#Py}"; Parameters: "-m ops.background start"; WorkingDir: "{#AppDir}"; IconFilename: "{#Icon}"

[Run]
Filename: "{#Py}"; Parameters: "-m ops.background start"; WorkingDir: "{#AppDir}"; StatusMsg: "{cm:Starting}"
Filename: "{#Py}"; Parameters: "-m ops.background open"; WorkingDir: "{#AppDir}"; Description: "{cm:OpenPage}"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
; what the program wrote next to the files Setup installed (compiled Python files, the pages); app\data: see [Code]
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{#AppDir}\fra"
Type: filesandordirs; Name: "{#AppDir}\ops"
Type: filesandordirs; Name: "{#AppDir}\experiments"
Type: filesandordirs; Name: "{#AppDir}\site"
Type: dirifempty; Name: "{#AppDir}"
Type: dirifempty; Name: "{app}"

[Code]
function InitializeSetup(): Boolean;
begin
  Result := True;
  { install.ps1 keeps its Python environment in app\.venv; the two ways of installing do not mix }
  if DirExists(ExpandConstant('{autopf}\{#AppName}\app\.venv')) then
  begin
    MsgBox(CustomMessage('OtherInstall'), mbError, MB_OK);
    Result := False;
  end;
end;

function StopService(): Boolean;
var
  Py, Dir: String;
  Code: Integer;
begin
  Py := ExpandConstant('{#Py}');
  Dir := ExpandConstant('{#AppDir}');
  Result := True;
  if FileExists(Py) and FileExists(Dir + '\ops\background.py') then
    Result := Exec(Py, '-m ops.background stop', Dir, SW_HIDE, ewWaitUntilTerminated, Code) and (Code = 0);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if not StopService() then
    Result := CustomMessage('StopFailed');
end;

function InitializeUninstall(): Boolean;
begin
  { before anything is deleted: a service that keeps running would be left with half of its files }
  Result := StopService();
  if not Result then
    MsgBox(CustomMessage('StopFailedUninstall'), mbError, MB_OK);
end;

function DeleteDataWanted(): Boolean;
begin
  if Pos('/DELETEDATA', Uppercase(GetCmdTail())) > 0 then
    Result := True
  else if UninstallSilent() then
    Result := False
  else
    Result := MsgBox(CustomMessage('DeleteData'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
  Code: Integer;
begin
  if CurUninstallStep <> usPostUninstall then
    exit;
  DataDir := ExpandConstant('{#AppDir}\data');
  if DirExists(DataDir) and DeleteDataWanted() then
  begin
    { rmdir also removes the read-only copies of the model the hourly job keeps }
    Exec(ExpandConstant('{cmd}'), '/c rmdir /s /q "' + DataDir + '"', '', SW_HIDE, ewWaitUntilTerminated, Code);
    RemoveDir(ExpandConstant('{#AppDir}'));
    RemoveDir(ExpandConstant('{app}'));
  end;
end;
