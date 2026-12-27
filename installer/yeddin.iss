; The setup: installs dist\Yeddin for the current user, without administrator rights.
; Built by installer\build.py --package, which passes the version.
#ifndef Version
  #error Pass /DVersion=x.y.z
#endif

[Setup]
AppId={{569A7379-0F4A-460E-8ACD-46D9C1DD7DE5}
AppName=Yeddin
AppVersion={#Version}
AppPublisher=Mohamed Ali CHOUIKH
AppPublisherURL=https://github.com/DalyChouikh/yeddin
AppSupportURL=https://github.com/DalyChouikh/yeddin/issues
DefaultDirName={autopf}\Yeddin
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
DisableDirPage=auto
DisableReadyPage=yes
OutputBaseFilename=Yeddin-{#Version}-setup
SetupIconFile=..\src\yeddin\ui\assets\yeddin.ico
UninstallDisplayIcon={app}\Yeddin.exe
WizardStyle=modern dynamic
ShowLanguageDialog=no
Compression=lzma2/max
SolidCompression=yes
LZMAUseSeparateProcess=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
; It may be beside the clock, or hang.
CloseApplications=force

[Languages]
; The one of Windows, else the first.
Name: en; MessagesFile: "compiler:Default.isl"
Name: fr; MessagesFile: "compiler:Languages\French.isl"
#if FileExists(AddBackslash(CompilerPath) + "Languages\Arabic.isl")
Name: ar; MessagesFile: "compiler:Languages\Arabic.isl"
#else
  #pragma message "This Inno Setup has no Arabic"
#endif

[Tasks]
Name: desktop; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked; Check: not HadIcon

[InstallDelete]
; An update must not leave the last version's libraries beside the new ones.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\Yeddin\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Yeddin"; Filename: "{app}\Yeddin.exe"
Name: "{autodesktop}\Yeddin"; Filename: "{app}\Yeddin.exe"; Tasks: desktop
Name: "{autodesktop}\Yeddin"; Filename: "{app}\Yeddin.exe"; Check: HadIcon

[UninstallRun]
; It may be beside the clock.
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM Yeddin.exe"; Flags: runhidden; RunOnceId: "End"

[Run]
Filename: "{app}\Yeddin.exe"; Description: "{cm:LaunchProgram,Yeddin}"; Flags: nowait postinstall skipifsilent

[Code]
// Up to 1.1.1 the app was called Gestura. Yeddin takes its place: its icon on the desktop, and once everything is
// installed, Gestura goes. Its settings stay, and Yeddin takes them over when it starts (yeddin.core.paths).
const
  Former = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{6A0C5D5E-3B0E-4C36-9A55-7D1B8F2E4C11}_is1';

function HadIcon: Boolean;
begin
  Result := RegKeyExists(HKCU, Former) and FileExists(ExpandConstant('{autodesktop}\Gestura.lnk'));
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Remover: String;
  Code: Integer;
begin
  if (CurStep = ssPostInstall) and RegQueryStringValue(HKCU, Former, 'UninstallString', Remover) then begin
    Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM Gestura.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
    Exec(RemoveQuotes(Remover), '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART', '', SW_HIDE, ewWaitUntilTerminated, Code);
  end;
end;
