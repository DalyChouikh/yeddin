; One file that installs nothing: it unpacks the recorder to a temporary folder, opens it, waits, and clears up.
; Built by installer\recorder.py, which passes the version. /selftest=C:\folder runs the recorder's self-test instead.
#ifndef Version
  #error Pass /DVersion=x.y.z
#endif

[Setup]
AppName=Yeddin recorder
AppVersion={#Version}
AppPublisher=Mohamed Ali CHOUIKH
VersionInfoVersion={#Version}
CreateAppDir=no
Uninstallable=no
PrivilegesRequired=lowest
DisableWelcomePage=yes
DisableReadyPage=yes
DisableFinishedPage=yes
OutputBaseFilename=Yeddin-recorder
SetupIconFile=..\src\yeddin\ui\assets\yeddin.ico
WizardStyle=modern dynamic
ShowLanguageDialog=no
Compression=lzma2/max
SolidCompression=yes
LZMAUseSeparateProcess=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763

[Languages]
Name: en; MessagesFile: "compiler:Default.isl"
Name: fr; MessagesFile: "compiler:Languages\French.isl"
#define Arabic FileExists(AddBackslash(CompilerPath) + "Languages\Arabic.isl")
#if Arabic
Name: ar; MessagesFile: "compiler:Languages\Arabic.isl"
#endif

[Messages]
SetupAppTitle=Yeddin recorder
SetupWindowTitle=Yeddin recorder
en.WizardInstalling=One moment
en.InstallingLabel=The recorder is getting ready. Nothing is installed.
fr.WizardInstalling=Un instant
fr.InstallingLabel=L’enregistreur se prépare. Rien n’est installé.
#if Arabic
ar.WizardInstalling=لحظة من فضلك
ar.InstallingLabel=يتم تجهيز برنامج التسجيل. لن يُثبَّت أي شيء.
#endif

[Files]
Source: "..\dist\Yeddin recorder\*"; DestDir: "{tmp}\recorder"; Flags: recursesubdirs ignoreversion

[Run]
Filename: "{tmp}\recorder\Yeddin recorder.exe"; Parameters: "{code:Options}"; Flags: hidewizard

[Code]
const
  CN_COMMAND = $BC00 + $0111;
  ONLY_ONE = 'YeddinRecorder';

// It takes some seconds to open. Whoever clicks again meanwhile must not get two, with one camera between them.
function InitializeSetup: Boolean;
begin
  Result := not CheckForMutexes(ONLY_ONE);
  if Result then
    CreateMutex(ONLY_ONE);
end;

// Without any other page, "Ready to Install" comes although it is disabled. Its button presses itself.
procedure CurPageChanged(CurPageID: Integer);
begin
  if CurPageID = wpReady then
    PostMessage(WizardForm.NextButton.Handle, CN_COMMAND, 0, 0);
end;

function Options(Param: String): String;
begin
  Result := ExpandConstant('{param:selftest}');
  if Result <> '' then
    Result := '--self-test "' + Result + '"';
end;
