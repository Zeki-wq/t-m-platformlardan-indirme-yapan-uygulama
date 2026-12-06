; Crow Download Manager — Inno Setup kurulum betiği
; Derlemek için: ISCC.exe kurulum.iss  (veya derle.bat)

#define MyAppName "Crow Download Manager"
#define MyAppVersion "1.4.0"
#define MyAppPublisher "Zeki"
#define MyAppURL "https://github.com/Zeki-wq/t-m-platformlardan-indirme-yapan-uygulama"
#define MyAppExeName "CrowDownloadManager.exe"

[Setup]
AppId={{A7C4E2F1-3B9D-4C6A-9E21-5D8B7F0C3A64}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
VersionInfoVersion=1.4.0.0
VersionInfoDescription={#MyAppName} Kurulum
VersionInfoProductName={#MyAppName}
VersionInfoCompany={#MyAppPublisher}
DefaultDirName={autopf}\Crow Download Manager
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
DisableWelcomePage=no
OutputDir=kurulum
OutputBaseFilename=CrowDownloadManager-Setup-{#MyAppVersion}
SetupIconFile=assets\crow.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no
AllowNoIcons=yes
MinVersion=10.0

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: checkedonce
Name: "autostart"; Description: "Windows başladığında arka planda (sistem tepsisinde) başlat"; GroupDescription: "Başlangıç:"

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "dist\CrowDownloadManager\CrowDownloadManager.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "dist\CrowDownloadManager\_internal\*"; DestDir: "{app}\_internal"; Flags: ignoreversion recursesubdirs createallsubdirs

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "CrowDownloadManager"; ValueData: """{app}\{#MyAppExeName}"" --tray"; Flags: uninsdeletevalue; Tasks: autostart

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Crow Download Manager'ı başlat"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: files; Name: "{app}\crow-hata.log"
Type: files; Name: "{app}\ayarlar.json"
Type: files; Name: "{app}\gecmis.json"
Type: dirifempty; Name: "{app}"

[Code]
procedure StopRunningCrow;
var
  ResultCode: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM {#MyAppExeName}', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Sleep(400);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  StopRunningCrow;
  Result := '';
end;

function InitializeUninstall(): Boolean;
begin
  StopRunningCrow;
  Result := True;
end;


