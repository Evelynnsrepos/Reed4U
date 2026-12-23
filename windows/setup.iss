; The Windows installer, built by .github/workflows/installers.yml with Inno Setup:
;   iscc windows\setup.iss   (needs windows\uv.exe and windows\read4u.ico next to it)
; It brings uv and Read4U's code; uv then downloads Python and the voices' packages as locked. No administrator
; rights, everything is in one folder of the user. The program is not signed, so Windows asks once before running it.
[Setup]
AppId={{6D1B6C0E-52C5-4C0B-9C5E-6C5E8C7B2A41}
AppName=Read4U
AppVersion=0.1.0
AppPublisher=Evelynn
AppPublisherURL=https://github.com/Evelynnsrepos/Reed4U
DefaultDirName={localappdata}\Programs\Read4U
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
WizardStyle=modern
Compression=lzma2
OutputDir=..\dist
OutputBaseFilename=Read4U-Setup
SetupIconFile=read4u.ico
UninstallDisplayIcon={app}\read4u.ico
; torch and the voices' packages; Inno itself only counts what is inside this file
ExtraDiskSpaceRequired=3000000000

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "de"; MessagesFile: "compiler:Languages\German.isl"

[CustomMessages]
en.Getting=Getting Read4U ready. This downloads about 1 GB and can take several minutes.
de.Getting=Read4U wird eingerichtet. Dabei wird etwa 1 GB geladen, das kann einige Minuten dauern.
en.Failed=Read4U could not get everything it needs. Check the internet connection, then start this installer again.
de.Failed=Read4U konnte nicht alles laden. Bitte die Internetverbindung prüfen und dieses Programm noch einmal starten.
en.Login=Start Read4U when I log in, so the key Windows + Shift + R reads marked text
de.Login=Read4U beim Anmelden starten, damit die Tasten Windows + Umschalt + R markierten Text vorlesen
en.Open=Open Read4U now
de.Open=Read4U jetzt öffnen

[Tasks]
Name: "login"; Description: "{cm:Login}"

[Files]
Source: "uv.exe"; DestDir: "{app}"
Source: "install.cmd"; DestDir: "{app}"
Source: "read4u.ico"; DestDir: "{app}"
Source: "..\read4u\*"; DestDir: "{app}\app\read4u"; Excludes: "__pycache__"; Flags: recursesubdirs
Source: "..\pyproject.toml"; DestDir: "{app}\app"
Source: "..\uv.lock"; DestDir: "{app}\app"
Source: "..\README.md"; DestDir: "{app}\app"
Source: "..\LICENSE"; DestDir: "{app}\app"

[Icons]
Name: "{userprograms}\Read4U"; Filename: "{app}\venv\Scripts\pythonw.exe"; Parameters: "-m read4u.cli setup"; IconFilename: "{app}\read4u.ico"; Comment: "Reads text, books and web pages to you"
Name: "{userstartup}\Read4U"; Filename: "{app}\venv\Scripts\pythonw.exe"; Parameters: "-m read4u.cli tray"; IconFilename: "{app}\read4u.ico"; Tasks: login

[Run]
Filename: "{app}\venv\Scripts\pythonw.exe"; Parameters: "-m read4u.cli tray"; Flags: nowait skipifsilent; Tasks: login; Check: Ready
Filename: "{app}\venv\Scripts\pythonw.exe"; Parameters: "-m read4u.cli setup"; Description: "{cm:Open}"; Flags: nowait postinstall skipifsilent; Check: Ready

[UninstallDelete]
Type: filesandordirs; Name: "{app}"

[Code]
var
  Failed: Boolean;

function Ready: Boolean;
begin
  Result := not Failed;
end;

procedure StopRead4U;  // Windows can't replace or delete the files of a running program
var
  Code: Integer;
begin
  // sysnative: Setup is a 32-bit program, and the 32-bit PowerShell can't see the paths of 64-bit programs
  Exec(ExpandConstant('{sysnative}\WindowsPowerShell\v1.0\powershell.exe'), '-NoProfile -Command "Get-Process python,pythonw,uv -ErrorAction SilentlyContinue | Where-Object { $_.Path -like ''' +
    ExpandConstant('{app}') + '\*'' } | Stop-Process -Force -PassThru | Wait-Process -Timeout 10"', '', SW_HIDE, ewWaitUntilTerminated, Code);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  StopRead4U;
  Result := '';
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Code: Integer;
begin
  if CurStep = ssPostInstall then
  begin
    WizardForm.StatusLabel.Caption := CustomMessage('Getting');
    WizardForm.ProgressGauge.Style := npbstMarquee;
    if not Exec(ExpandConstant('{app}\install.cmd'), '', '', SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then
    begin
      Failed := True;
      SuppressibleMsgBox(CustomMessage('Failed'), mbError, MB_OK, IDOK);
    end;
    WizardForm.ProgressGauge.Style := npbstNormal;
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    StopRead4U;
end;
