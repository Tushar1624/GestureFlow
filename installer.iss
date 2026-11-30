[Setup]
AppName=Gesture Flow
AppVersion=1.0.0
AppPublisher=Gesture Flow
DefaultDirName={autopf}\Gesture Flow
DefaultGroupName=Gesture Flow
UninstallDisplayIcon={app}\GestureFlow.exe
Compression=lzma2
SolidCompression=yes
OutputDir=release
OutputBaseFilename=GestureFlow_Setup
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Additional icons:"

[Files]
Source: "dist\GestureFlow\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Gesture Flow"; Filename: "{app}\GestureFlow.exe"
Name: "{autodesktop}\Gesture Flow"; Filename: "{app}\GestureFlow.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\GestureFlow.exe"; Description: "Launch Gesture Flow"; Flags: nowait postinstall skipifsilent