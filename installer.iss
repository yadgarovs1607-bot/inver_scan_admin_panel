[Setup]
AppId={{8F3D9E21-4B6A-4E77-9C12-55B81A3D9101}
AppName=InverScan Control
AppVersion=1.3.2
AppPublisher=Старший аудитор — Джураев Сардор
DefaultDirName={autopf}\InverScanControl
DefaultGroupName=InverScan Control
OutputDir=dist_installer
OutputBaseFilename=InverScanControl_Setup_v1.3.2
SetupIconFile=assets\inverscan_control.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
UninstallDisplayIcon={app}\InverScanControl.exe
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

[Tasks]
Name: "desktopicon"; Description: "Создать ярлык на рабочем столе"; GroupDescription: "Дополнительно:"

[Files]
Source: "dist\InverScanControl\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\InverScan Control"; Filename: "{app}\InverScanControl.exe"
Name: "{autodesktop}\InverScan Control"; Filename: "{app}\InverScanControl.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\InverScanControl.exe"; Description: "Запустить InverScan Control"; Flags: nowait postinstall skipifsilent
