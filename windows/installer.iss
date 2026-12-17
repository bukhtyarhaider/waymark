#ifndef ReleaseVersion
  #error ReleaseVersion is required
#endif
#ifndef PayloadDir
  #error PayloadDir is required
#endif
#ifndef InstallerDir
  #error InstallerDir is required
#endif

[Setup]
AppId=Waymark.Desktop
AppName=Waymark
AppVersion={#ReleaseVersion}
AppPublisher={#DeveloperName}
AppPublisherURL={#ProjectURL}
AppSupportURL={#ProjectURL}
DefaultDirName={localappdata}\Programs\Waymark
DefaultGroupName=Waymark
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir={#InstallerDir}
OutputBaseFilename=Waymark-{#ReleaseVersion}-Windows-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\Waymark.exe
CloseApplications=yes
RestartApplications=no
DisableProgramGroupPage=yes

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"; Flags: unchecked

[Files]
Source: "{#PayloadDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Waymark"; Filename: "{app}\Waymark.exe"
Name: "{autodesktop}\Waymark"; Filename: "{app}\Waymark.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Waymark.exe"; Description: "Open Waymark"; Flags: nowait postinstall skipifsilent
