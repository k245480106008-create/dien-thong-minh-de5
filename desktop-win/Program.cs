using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

namespace DienThongMinh;

internal static class Program
{
    private const string AppUrl = "https://dien-thong-minh-de5.onrender.com";

    [STAThread]
    private static void Main()
    {
        ApplicationConfiguration.Initialize();
        Application.Run(new MainForm());
    }

    private sealed class MainForm : Form
    {
        private readonly WebView2 _webView = new() { Dock = DockStyle.Fill };
        private readonly Panel _loadingOverlay = new() { Dock = DockStyle.Fill, BackColor = Color.FromArgb(14, 19, 27) };
        private readonly Label _statusLabel = new()
        {
            Text = "Đang kết nối tới hệ thống Điện Thông Minh...\n(Nếu máy chủ đang thức dậy, vui lòng đợi vài giây)",
            ForeColor = Color.FromArgb(226, 232, 240),
            Font = new Font("Segoe UI", 11.5f, FontStyle.Regular),
            TextAlign = ContentAlignment.MiddleCenter,
            Dock = DockStyle.Fill
        };
        private readonly Button _retryButton = new()
        {
            Text = "Thử kết nối lại",
            Visible = false,
            Size = new Size(160, 40),
            BackColor = Color.FromArgb(16, 185, 129),
            ForeColor = Color.White,
            FlatStyle = FlatStyle.Flat,
            Font = new Font("Segoe UI", 10f, FontStyle.Bold),
            Anchor = AnchorStyles.Bottom
        };

        public MainForm()
        {
            Text = "Điện Thông Minh – Hệ Thống Điều Khiển IoT";
            Width = 1220;
            Height = 800;
            MinimumSize = new Size(420, 640);
            StartPosition = FormStartPosition.CenterScreen;
            BackColor = Color.FromArgb(14, 19, 27);

            try
            {
                Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            }
            catch
            {
                // Ignore if default icon cannot be extracted
            }

            _retryButton.FlatAppearance.BorderSize = 0;
            _retryButton.Click += (_, _) => NavigateHome();

            _loadingOverlay.Controls.Add(_statusLabel);
            _loadingOverlay.Controls.Add(_retryButton);
            _loadingOverlay.Resize += (_, _) =>
            {
                _retryButton.Left = (_loadingOverlay.Width - _retryButton.Width) / 2;
                _retryButton.Top = (_loadingOverlay.Height / 2) + 56;
            };

            Controls.Add(_webView);
            Controls.Add(_loadingOverlay);
            _loadingOverlay.BringToFront();

            Load += async (_, _) => await InitializeWebViewAsync();
        }

        private async Task InitializeWebViewAsync()
        {
            try
            {
                var userDataFolder = Path.Combine(
                    Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                    "DienThongMinhIoT",
                    "WebView2"
                );
                var env = await CoreWebView2Environment.CreateAsync(null, userDataFolder);
                await _webView.EnsureCoreWebView2Async(env);

                _webView.CoreWebView2.Settings.IsStatusBarEnabled = false;
                _webView.CoreWebView2.Settings.AreDefaultContextMenusEnabled = true;

                _webView.NavigationCompleted += (_, args) =>
                {
                    if (args.IsSuccess)
                    {
                        _loadingOverlay.Visible = false;
                    }
                    else
                    {
                        _statusLabel.Text = "Không thể kết nối tới máy chủ Điện Thông Minh.\nHãy kiểm tra Internet rồi bấm thử lại.";
                        _retryButton.Visible = true;
                        _loadingOverlay.Visible = true;
                        _loadingOverlay.BringToFront();
                    }
                };

                NavigateHome();
            }
            catch (Exception ex)
            {
                _statusLabel.Text = $"Không khởi chạy được WebView2 Runtime:\n{ex.Message}\n\nVui lòng cài Microsoft Edge WebView2 Runtime.";
                _retryButton.Visible = false;
            }
        }

        private void NavigateHome()
        {
            _retryButton.Visible = false;
            _statusLabel.Text = "Đang kết nối tới hệ thống Điện Thông Minh...\n(Nếu máy chủ đang thức dậy, vui lòng đợi vài giây)";
            _loadingOverlay.Visible = true;
            _loadingOverlay.BringToFront();
            _webView.Source = new Uri(AppUrl);
        }
    }
}
