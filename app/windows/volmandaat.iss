; Inno Setup 6 script for the Volmandaat app. Run through app/build.py, which passes:
;   /DAppVersion=1.0.0   /DSourceDir=<the folder PyInstaller made>   /DRootDir=<the repository>
;
; Installs for the current user without administrator rights (or for everyone, when started
; as administrator), in English, Dutch or French. Optional: `volmandaat` on the PATH, a desktop icon.
; Removing it (Settings, Apps) takes the files, the shortcuts and the PATH entry away again.

#ifndef AppVersion
  #error AppVersion is not set: run app/build.py
#endif

[Setup]
AppId={{6E0B8C1D-6F1B-4C55-9A53-0A1C6D7E4A58}
AppName=Volmandaat
AppVersion={#AppVersion}
AppVerName=Volmandaat {#AppVersion}
AppPublisher=Stijn Mollemans
AppPublisherURL=https://stijnmollemans.github.io/volmandaat/
AppSupportURL=https://github.com/stijnmollemans/volmandaat/issues
AppUpdatesURL=https://stijnmollemans.github.io/volmandaat/#download
AppCopyright=Copyright 2026 Stijn Mollemans. Apache License 2.0.
VersionInfoVersion={#AppVersion}
DefaultDirName={autopf}\Volmandaat
DefaultGroupName=Volmandaat
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog commandline
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
SetupIconFile={#RootDir}\app\volmandaat.ico
UninstallDisplayIcon={app}\volmandaat-app.exe
UninstallDisplayName=Volmandaat
LicenseFile={#RootDir}\LICENSE
InfoBeforeFile={#RootDir}\DISCLAIMER.md
ChangesEnvironment=yes
CloseApplications=yes

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "nl"; MessagesFile: "compiler:Languages\Dutch.isl"
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"

[CustomMessages]
en.AddToPath=Make the command "volmandaat" available in a terminal (adds the folder to PATH)
nl.AddToPath=Maak het commando "volmandaat" beschikbaar in een opdrachtvenster (voegt de map toe aan PATH)
fr.AddToPath=Rendre la commande « volmandaat » disponible dans un terminal (ajoute le dossier au PATH)
en.Extras=Extras:
nl.Extras=Extra's:
fr.Extras=Options :

[Tasks]
Name: "path"; Description: "{cm:AddToPath}"; GroupDescription: "{cm:Extras}"
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:Extras}"; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#RootDir}\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
Source: "{#RootDir}\NOTICE"; DestDir: "{app}"; DestName: "NOTICE.txt"; Flags: ignoreversion

; Until December 2026 the app was called AXL. An update removes the old programs and shortcuts.
[InstallDelete]
Type: files; Name: "{app}\axl.exe"
Type: files; Name: "{app}\axl-app.exe"
Type: files; Name: "{autoprograms}\AXL.lnk"
Type: files; Name: "{autodesktop}\AXL.lnk"
Type: filesandordirs; Name: "{localappdata}\AXL"

[Icons]
Name: "{autoprograms}\Volmandaat"; Filename: "{app}\volmandaat-app.exe"
Name: "{autodesktop}\Volmandaat"; Filename: "{app}\volmandaat-app.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\volmandaat-app.exe"; Description: "{cm:LaunchProgram,Volmandaat}"; Flags: nowait postinstall skipifsilent

; The window keeps its browser profile and your choice of language and colours here.
[UninstallDelete]
Type: filesandordirs; Name: "{localappdata}\Volmandaat"

[Code]
function EnvKey: string;
begin
  if IsAdminInstallMode then
    Result := 'SYSTEM\CurrentControlSet\Control\Session Manager\Environment'
  else
    Result := 'Environment';
end;

{ Adds the folder of the app to PATH, or takes it out again. Nothing else in PATH is touched. }
procedure ChangePath(Add: Boolean);
var
  Paths, Dir: string;
  P: Integer;
begin
  Dir := ExpandConstant('{app}');
  if not RegQueryStringValue(HKA, EnvKey, 'Path', Paths) then
    Paths := '';
  P := Pos(';' + Uppercase(Dir) + ';', ';' + Uppercase(Paths) + ';');
  if Add then
  begin
    if P = 0 then
    begin
      if (Paths <> '') and (Paths[Length(Paths)] <> ';') then
        Paths := Paths + ';';
      RegWriteExpandStringValue(HKA, EnvKey, 'Path', Paths + Dir);
    end;
  end
  else if P > 0 then
  begin
    Delete(Paths, P, Length(Dir) + 1);
    if (Paths <> '') and (Paths[Length(Paths)] = ';') and (P > Length(Paths)) then
      Delete(Paths, Length(Paths), 1);
    RegWriteExpandStringValue(HKA, EnvKey, 'Path', Paths);
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if (CurStep = ssPostInstall) and WizardIsTaskSelected('path') then
    ChangePath(True);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    ChangePath(False);
end;
