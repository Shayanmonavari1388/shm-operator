; Sh.M Operator — Inno Setup script (professional Windows installer)
; ------------------------------------------------------------------
; Build steps (on Windows):
;   powershell -ExecutionPolicy Bypass -File installer\build-windows.ps1
;     1) strips comments/docstrings into dist\release-src
;        (scripts\obfuscate_release.py --check)
;     2) builds dist\ShM-Operator\ShM-Operator.exe with PyInstaller
;        (installer\operator.spec)
;     3) compiles this script with Inno Setup 6
;        -> dist\installer\ShM-Operator-Setup.exe
;
; The installer is per-user by default (no admin rights needed) and
; installs into %LOCALAPPDATA%\Programs\ShM-Operator. Users can switch
; to an all-users install (Program Files) from the setup wizard.

#define MyAppName "Sh.M Operator"
#define MyAppVersion "0.2.0"
#define MyAppPublisher "Shayan Monavari (Sh.M)"
#define MyAppURL "https://shm.shayanmonavari.ir"
#define MyAppSiteURL "https://shayanmonavari.ir"
#define MyAppRepoURL "https://github.com/shayanmonavari1388/shm-operator"
#define MyAppExeName "ShM-Operator.exe"

[Setup]
AppId={{8F3A2C41-6B7D-4E2A-9C51-0A1B2C3D4E5F}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppSiteURL}
AppUpdatesURL={#MyAppRepoURL}/releases
AppCopyright=Copyright (C) 2026 Shayan Monavari (Sh.M)
DefaultDirName={autopf}\ShM-Operator
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist\installer
OutputBaseFilename=ShM-Operator-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayName={#MyAppName}
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
; License agreement (user must accept) + welcome/info page, FA/EN.
LicenseFile=LICENSE-FA-EN.txt
InfoBeforeFile=INFO-FA-EN.txt
VersionInfoVersion={#MyAppVersion}.0
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription={#MyAppName} Setup
VersionInfoCopyright=Copyright (C) 2026 Shayan Monavari (Sh.M)
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppVersion}.0

[Languages]
; English is built in. Persian: download Farsi.isl from
; https://jrsoftware.org/files/istrans/ and put it next to this script,
; then uncomment the next line. The license/info pages are FA/EN either way.
Name: "english"; MessagesFile: "compiler:Default.isl"
; Name: "farsi"; MessagesFile: "Farsi.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "startup"; Description: "Start Sh.M Operator when Windows starts / اجرا همراه ویندوز"; GroupDescription: "Startup:"; Flags: unchecked

[Files]
Source: "..\dist\ShM-Operator\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "LICENSE-FA-EN.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "INFO-FA-EN.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; IconFilename: "{app}\{#MyAppExeName}"; AppUserModelID: "ShM.Operator"
Name: "{group}\{#MyAppName} (CLI)"; Filename: "{app}\ShM-Operator-CLI.exe"; WorkingDir: "{app}"; IconFilename: "{app}\{#MyAppExeName}"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; IconFilename: "{app}\{#MyAppExeName}"; AppUserModelID: "ShM.Operator"; Tasks: desktopicon
Name: "{userstartup}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; IconFilename: "{app}\{#MyAppExeName}"; AppUserModelID: "ShM.Operator"; Tasks: startup
Name: "{group}\Sh.M Website"; Filename: "{#MyAppURL}"
Name: "{group}\Shayan Monavari"; Filename: "{#MyAppSiteURL}"

[Run]
Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Description: "Launch Sh.M Operator / اجرای برنامه"; Flags: postinstall skipifsilent nowait
Filename: "{#MyAppURL}"; Description: "Open the Sh.M website (shm.shayanmonavari.ir) / باز کردن سایت Sh.M"; Flags: postinstall skipifsilent nowait shellexec unchecked
Filename: "{#MyAppSiteURL}"; Description: "Open shayanmonavari.ir / باز کردن سایت شخصی"; Flags: postinstall skipifsilent nowait shellexec unchecked

[UninstallDelete]
; User data (settings, memory, task history under %APPDATA%) and API keys
; (Windows Credential Manager) are kept untouched on uninstall.
Type: files; Name: "{app}\run_log.txt"
