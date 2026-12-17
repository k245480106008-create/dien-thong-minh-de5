; Trình cài đặt chuẩn Windows cho Ứng dụng Nhà Thông Minh IoT (Đề tài 5)
; Đóng gói bằng Inno Setup 6 — Hỗ trợ chọn thư mục, tạo icon Desktop, Start Menu & Gỡ cài đặt

#define MyAppName "Nhà Thông Minh IoT"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "SmartHome IoT - De tai 5"
#define MyAppURL "https://dien-thong-minh-de5.onrender.com"
#define MyAppExeName "DienThongMinh.exe"

[Setup]
AppId={{7A604306-239C-41E6-BFA5-9CF936314BBF}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
DefaultDirName={autopf}\DienThongMinhIoT
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\release-installer
OutputBaseFilename=DienThongMinh-Setup
SetupIconFile=app.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=no
ShowLanguageDialog=no

[Languages]
Name: "vietnamese"; MessagesFile: "compiler:Default.isl"

[Messages]
SetupWindowTitle=Cài đặt %1
WelcomeLabel1=Chào mừng đến với trình cài đặt [name]
WelcomeLabel2=Trình hướng dẫn này sẽ cài đặt [name/ver] lên máy tính của bạn.%n%nỨng dụng kết nối trực tiếp hệ thống điều khiển thiết bị điện thông minh IoT (ESP32 / MQTT) và tự động cập nhật giao diện mới nhất từ web.%n%nBấm Tiếp tục (Next) để bắt đầu.
WizardSelectDir=Chọn thư mục cài đặt
SelectDirDesc=Bạn muốn cài đặt [name] vào đâu?
SelectDirLabel3=Trình cài đặt sẽ cài [name] vào thư mục sau.
SelectDirBrowseLabel=Để tiếp tục, bấm Tiếp tục. Nếu muốn chọn thư mục khác, bấm Duyệt (Browse).
WizardSelectTasks=Chọn tác vụ bổ sung
SelectTasksDesc=Bạn muốn thiết lập thêm những tùy chọn nào?
SelectTasksLabel2=Tích chọn các biểu tượng lối tắt bạn muốn tạo khi cài đặt [name], sau đó bấm Tiếp tục.
WizardReady=Sẵn sàng cài đặt
ReadyLabel1=Trình cài đặt đã sẵn sàng cài [name] lên máy tính của bạn.
ReadyLabel2a=Bấm Cài đặt (Install) để bắt đầu, hoặc Quay lại (Back) nếu muốn chỉnh sửa thiết lập.
FinishedHeadingLabel=Hoàn tất cài đặt [name]
FinishedLabelNoIcons=Đã cài đặt thành công [name] trên máy tính của bạn.
FinishedLabel=Đã cài đặt thành công [name] trên máy tính của bạn. Bạn có thể mở ứng dụng từ biểu tượng lối tắt vừa tạo.
ButtonNext=&Tiếp tục >
ButtonBack=< &Quay lại
ButtonInstall=&Cài đặt
ButtonFinish=&Hoàn tất
ButtonCancel=&Hủy
ButtonBrowse=&Duyệt...

[Tasks]
Name: "desktopicon"; Description: "Tạo biểu tượng (icon) ngoài màn hình Desktop"; GroupDescription: "Biểu tượng lối tắt:"
Name: "startmenuicon"; Description: "Tạo lối tắt trong Start Menu"; GroupDescription: "Biểu tượng lối tắt:"
Name: "autostart"; Description: "Tự động mở ứng dụng khi khởi động Windows"; GroupDescription: "Tùy chọn khởi động:"; Flags: unchecked

[Files]
Source: "..\dist\DienThongMinh\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"; Tasks: startmenuicon
Name: "{group}\Gỡ cài đặt {#MyAppName}"; Filename: "{uninstallexe}"; Tasks: startmenuicon
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "DienThongMinhIoT"; ValueData: """{app}\{#MyAppExeName}"""; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Mở ngay {#MyAppName} sau khi cài đặt"; Flags: nowait postinstall skipifsilent
