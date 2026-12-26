using System.Diagnostics;
using System.Drawing.Drawing2D;
using System.Runtime.InteropServices;
using System.Text;

namespace SwdMcp.Launcher;

internal enum ServerState
{
    Offline,
    Starting,
    Online,
    Error,
}

internal sealed class MainForm : Form
{
    // Studio Paper palette matching swd-mcp website
    private static readonly Color BgPaper = Color.FromArgb(246, 244, 239);
    private static readonly Color CardSurface = Color.White;
    private static readonly Color CardBorder = Color.FromArgb(224, 219, 208);
    private static readonly Color Ink = Color.FromArgb(20, 21, 24);
    private static readonly Color Muted = Color.FromArgb(90, 95, 104);
    private static readonly Color Crimson = Color.FromArgb(200, 30, 58);
    private static readonly Color Green = Color.FromArgb(21, 128, 61);
    private static readonly Color GreenSoft = Color.FromArgb(240, 253, 244);
    private static readonly Color Amber = Color.FromArgb(180, 83, 9);
    private static readonly Color AmberSoft = Color.FromArgb(255, 251, 235);
    private static readonly Color RedSoft = Color.FromArgb(254, 242, 242);
    private static readonly Color LogBg = Color.FromArgb(20, 21, 24);
    private static readonly Color LogFg = Color.FromArgb(229, 231, 235);
    private static readonly Color InputBg = Color.FromArgb(247, 246, 243);

    private const int MaxLogLines = 400;

    private readonly LauncherSettings _settings;
    private readonly bool _startMinimized;

    private readonly NotifyIcon _trayIcon;
    private readonly ToolStripMenuItem _trayToggleItem;
    private readonly System.Windows.Forms.Timer _swPollTimer;
    private readonly Icon _iconOnline;
    private readonly Icon _iconAmber;
    private readonly Icon _iconCrimson;

    private readonly Label _serverPill;
    private readonly Label _swPill;
    private readonly TextBox _relayBox;
    private readonly TextBox _tokenBox;
    private readonly Button _toggleTokenBtn;
    private readonly TextBox _dirBox;
    private readonly Label _cliPathLabel;
    private readonly Button _installCliBtn;
    private readonly Button _startStopBtn;
    private readonly CheckBox _autoStartCheck;
    private readonly RichTextBox _logBox;

    private Process? _serverProcess;
    private ServerState _state = ServerState.Offline;
    private string _activeTokenForScrub = string.Empty;
    private bool _exiting;
    private bool _shownTrayTip;
    private bool _stoppingByUser;
    private int _logLineCount;

    public MainForm(bool startMinimized)
    {
        _startMinimized = startMinimized;
        _settings = LauncherSettings.Load();

        Text = "SolidWorks MCP Launcher · swd-mcp";
        StartPosition = FormStartPosition.CenterScreen;
        BackColor = BgPaper;
        ForeColor = Ink;
        Font = new Font("Segoe UI", 9.5f, FontStyle.Regular, GraphicsUnit.Point);
        Size = new Size(720, 740);
        MinimumSize = new Size(640, 640);
        _iconOnline = BuildTrayIcon(Green);
        _iconAmber = BuildTrayIcon(Amber);
        _iconCrimson = BuildTrayIcon(Crimson);
        Icon = _iconCrimson;

        // Root layout
        var root = new TableLayoutPanel
        {
            Dock = DockStyle.Fill,
            Padding = new Padding(18),
            ColumnCount = 1,
            RowCount = 4,
            BackColor = BgPaper,
        };
        root.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        root.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        root.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        root.RowStyles.Add(new RowStyle(SizeType.Percent, 100f));
        Controls.Add(root);

        // --- Header ---
        var header = new TableLayoutPanel
        {
            Dock = DockStyle.Fill,
            ColumnCount = 2,
            AutoSize = true,
            Margin = new Padding(0, 0, 0, 12),
            BackColor = BgPaper,
        };
        header.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100f));
        header.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));

        var titleStack = new FlowLayoutPanel
        {
            FlowDirection = FlowDirection.TopDown,
            AutoSize = true,
            WrapContents = false,
            Margin = Padding.Empty,
        };
        var titleRow = new FlowLayoutPanel
        {
            AutoSize = true,
            WrapContents = false,
            Margin = Padding.Empty,
        };
        var dot = new Panel
        {
            Size = new Size(10, 10),
            BackColor = Crimson,
            Margin = new Padding(0, 9, 8, 0),
        };
        var titleLabel = new Label
        {
            Text = "SolidWorks MCP Launcher",
            Font = new Font("Segoe UI Semibold", 15f, FontStyle.Regular, GraphicsUnit.Point),
            ForeColor = Ink,
            AutoSize = true,
            Margin = Padding.Empty,
        };
        var verLabel = new Label
        {
            Text = "v3.3.0",
            Font = new Font("Consolas", 8.5f),
            ForeColor = Muted,
            AutoSize = true,
            Margin = new Padding(8, 9, 0, 0),
        };
        titleRow.Controls.Add(dot);
        titleRow.Controls.Add(titleLabel);
        titleRow.Controls.Add(verLabel);

        var subLabel = new Label
        {
            Text = "Connect this Windows PC outbound to ChatGPT, Claude.ai, Gemini & Cursor — zero open ports.",
            ForeColor = Muted,
            Font = new Font("Segoe UI", 8.8f),
            AutoSize = true,
            Margin = new Padding(18, 2, 0, 0),
        };
        titleStack.Controls.Add(titleRow);
        titleStack.Controls.Add(subLabel);

        var pillStack = new FlowLayoutPanel
        {
            FlowDirection = FlowDirection.TopDown,
            AutoSize = true,
            WrapContents = false,
            Anchor = AnchorStyles.Right | AnchorStyles.Top,
            Margin = Padding.Empty,
        };
        _serverPill = CreatePill("● Offline", AmberSoft, Amber);
        _swPill = CreatePill("SLDWORKS: checking…", InputBg, Muted);
        _swPill.Margin = new Padding(0, 5, 0, 0);
        pillStack.Controls.Add(_serverPill);
        pillStack.Controls.Add(_swPill);

        header.Controls.Add(titleStack, 0, 0);
        header.Controls.Add(pillStack, 1, 0);
        root.Controls.Add(header, 0, 0);

        // --- Connection card ---
        var card = CreateCardPanel();
        card.Margin = new Padding(0, 0, 0, 12);
        var grid = new TableLayoutPanel
        {
            Dock = DockStyle.Fill,
            ColumnCount = 2,
            AutoSize = true,
            BackColor = CardSurface,
        };
        grid.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 152));
        grid.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100f));

        // Relay URL
        grid.Controls.Add(CreateFieldLabel("Relay URL"), 0, 0);
        _relayBox = CreateTextBox(_settings.RelayUrl);
        grid.Controls.Add(_relayBox, 1, 0);

        // Pairing Token
        grid.Controls.Add(CreateFieldLabel("Pairing Token"), 0, 1);
        var tokenRow = new TableLayoutPanel
        {
            Dock = DockStyle.Fill,
            ColumnCount = 3,
            AutoSize = true,
            Margin = new Padding(0, 4, 0, 8),
        };
        tokenRow.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100f));
        tokenRow.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        tokenRow.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));

        _tokenBox = CreateTextBox(_settings.GetToken());
        _tokenBox.UseSystemPasswordChar = true;
        _tokenBox.Margin = new Padding(0, 0, 6, 0);
        _tokenBox.PlaceholderText = "Paste token from swd-mcp website (Step 2)";

        var pasteBtn = CreateSecondaryButton("Paste");
        pasteBtn.Margin = new Padding(0, 0, 6, 0);
        pasteBtn.Click += (_, _) => PasteTokenFromClipboard();

        _toggleTokenBtn = CreateSecondaryButton("Show");
        _toggleTokenBtn.Click += (_, _) =>
        {
            _tokenBox.UseSystemPasswordChar = !_tokenBox.UseSystemPasswordChar;
            _toggleTokenBtn.Text = _tokenBox.UseSystemPasswordChar ? "Show" : "Hide";
        };

        tokenRow.Controls.Add(_tokenBox, 0, 0);
        tokenRow.Controls.Add(pasteBtn, 1, 0);
        tokenRow.Controls.Add(_toggleTokenBtn, 2, 0);
        grid.Controls.Add(tokenRow, 1, 1);

        // Allowed CAD Folder
        grid.Controls.Add(CreateFieldLabel("Allowed CAD Folder"), 0, 2);
        var dirRow = new TableLayoutPanel
        {
            Dock = DockStyle.Fill,
            ColumnCount = 2,
            AutoSize = true,
            Margin = new Padding(0, 4, 0, 8),
        };
        dirRow.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100f));
        dirRow.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));

        _dirBox = CreateTextBox(_settings.AllowedDir);
        _dirBox.Margin = new Padding(0, 0, 6, 0);
        var browseBtn = CreateSecondaryButton("Browse…");
        browseBtn.Click += (_, _) => BrowseAllowedFolder();
        dirRow.Controls.Add(_dirBox, 0, 0);
        dirRow.Controls.Add(browseBtn, 1, 0);
        grid.Controls.Add(dirRow, 1, 2);

        // Detected CLI
        grid.Controls.Add(CreateFieldLabel("swd-mcp CLI"), 0, 3);
        var cliRow = new TableLayoutPanel
        {
            Dock = DockStyle.Fill,
            ColumnCount = 2,
            AutoSize = true,
            Margin = new Padding(0, 4, 0, 10),
        };
        cliRow.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100f));
        cliRow.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));

        _cliPathLabel = new Label
        {
            AutoSize = false,
            Dock = DockStyle.Fill,
            Height = 28,
            TextAlign = ContentAlignment.MiddleLeft,
            Font = new Font("Consolas", 8.5f),
            ForeColor = Muted,
            AutoEllipsis = true,
        };
        _installCliBtn = CreateSecondaryButton("Install / Repair CLI");
        _installCliBtn.Click += (_, _) => LaunchCliInstaller();
        cliRow.Controls.Add(_cliPathLabel, 0, 0);
        cliRow.Controls.Add(_installCliBtn, 1, 0);
        grid.Controls.Add(cliRow, 1, 3);

        // Action row
        var actionRow = new TableLayoutPanel
        {
            Dock = DockStyle.Fill,
            ColumnCount = 2,
            AutoSize = true,
            Margin = new Padding(0, 4, 0, 0),
        };
        actionRow.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        actionRow.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100f));

        _startStopBtn = new Button
        {
            Text = "Start Server",
            AutoSize = false,
            Size = new Size(168, 40),
            FlatStyle = FlatStyle.Flat,
            BackColor = Ink,
            ForeColor = Color.White,
            Font = new Font("Segoe UI Semibold", 10f),
            Cursor = Cursors.Hand,
            Margin = new Padding(0, 0, 16, 0),
        };
        _startStopBtn.FlatAppearance.BorderSize = 0;
        _startStopBtn.Click += (_, _) => ToggleServer();

        _autoStartCheck = new CheckBox
        {
            Text = "Start with Windows (minimized to system tray)",
            AutoSize = true,
            ForeColor = Muted,
            Checked = LauncherSettings.IsAutoStartEnabled(),
            Anchor = AnchorStyles.Left,
            Cursor = Cursors.Hand,
            Margin = new Padding(0, 9, 0, 0),
        };
        _autoStartCheck.CheckedChanged += (_, _) =>
        {
            try
            {
                LauncherSettings.SetAutoStart(_autoStartCheck.Checked);
                AppendLog(
                    _autoStartCheck.Checked
                        ? "[launcher] Auto-start with Windows enabled."
                        : "[launcher] Auto-start with Windows disabled."
                );
            }
            catch (Exception ex)
            {
                AppendLog($"[error] Could not update Windows startup setting: {ex.Message}");
            }
        };

        actionRow.Controls.Add(_startStopBtn, 0, 0);
        actionRow.Controls.Add(_autoStartCheck, 1, 0);
        grid.SetColumnSpan(actionRow, 2);
        grid.Controls.Add(actionRow, 0, 4);

        var dpapiNote = new Label
        {
            Text = "Pairing token is encrypted with Windows DPAPI (CurrentUser) and passed via SWD_DEVICE_TOKEN env var — never written in plaintext or process args.",
            ForeColor = Muted,
            Font = new Font("Segoe UI", 8f),
            AutoSize = true,
            Margin = new Padding(0, 10, 0, 0),
        };
        grid.SetColumnSpan(dpapiNote, 2);
        grid.Controls.Add(dpapiNote, 0, 5);

        card.Controls.Add(grid);
        root.Controls.Add(card, 0, 1);

        // --- Quick actions bar ---
        var quickRow = new FlowLayoutPanel
        {
            Dock = DockStyle.Fill,
            AutoSize = true,
            WrapContents = true,
            Margin = new Padding(0, 0, 0, 12),
        };
        var openWebBtn = CreateSecondaryButton("Open Web Dashboard");
        openWebBtn.Margin = new Padding(0, 0, 8, 4);
        openWebBtn.Click += (_, _) => OpenWebDashboard();

        var copyMcpBtn = CreateSecondaryButton("Copy MCP URL");
        copyMcpBtn.Margin = new Padding(0, 0, 8, 4);
        copyMcpBtn.Click += (_, _) => CopyMcpUrl();

        var doctorBtn = CreateSecondaryButton("Check SolidWorks (swd-doctor)");
        doctorBtn.Margin = new Padding(0, 0, 8, 4);
        doctorBtn.Click += async (_, _) => await RunDoctorAsync();

        var clearLogBtn = CreateSecondaryButton("Clear Log");
        clearLogBtn.Margin = new Padding(0, 0, 0, 4);
        clearLogBtn.Click += (_, _) =>
        {
            _logBox?.Clear();
            _logLineCount = 0;
        };

        quickRow.Controls.Add(openWebBtn);
        quickRow.Controls.Add(copyMcpBtn);
        quickRow.Controls.Add(doctorBtn);
        quickRow.Controls.Add(clearLogBtn);
        root.Controls.Add(quickRow, 0, 2);

        // --- Live log card ---
        var logCard = CreateCardPanel();
        logCard.Dock = DockStyle.Fill;
        logCard.Padding = new Padding(12);
        var logLayout = new TableLayoutPanel
        {
            Dock = DockStyle.Fill,
            ColumnCount = 1,
            RowCount = 2,
            BackColor = CardSurface,
        };
        logLayout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        logLayout.RowStyles.Add(new RowStyle(SizeType.Percent, 100f));

        var logHeader = new Label
        {
            Text = "Live Activity Log",
            Font = new Font("Segoe UI Semibold", 9.2f),
            ForeColor = Ink,
            AutoSize = true,
            Margin = new Padding(0, 0, 0, 8),
        };
        _logBox = new RichTextBox
        {
            Dock = DockStyle.Fill,
            ReadOnly = true,
            BackColor = LogBg,
            ForeColor = LogFg,
            BorderStyle = BorderStyle.None,
            Font = new Font("Consolas", 9f),
            WordWrap = true,
        };
        logLayout.Controls.Add(logHeader, 0, 0);
        logLayout.Controls.Add(_logBox, 0, 1);
        logCard.Controls.Add(logLayout);
        root.Controls.Add(logCard, 0, 3);

        // --- System Tray ---
        var trayMenu = new ContextMenuStrip();
        trayMenu.Items.Add("Open Dashboard", null, (_, _) => RestoreWindow());
        _trayToggleItem = new ToolStripMenuItem("Start Server", null, (_, _) => ToggleServer());
        trayMenu.Items.Add(_trayToggleItem);
        trayMenu.Items.Add("Open Web Portal", null, (_, _) => OpenWebDashboard());
        trayMenu.Items.Add(new ToolStripSeparator());
        trayMenu.Items.Add("Exit", null, (_, _) => ExitCompletely());

        _trayIcon = new NotifyIcon
        {
            Text = "swd-mcp Launcher · Offline",
            Icon = _iconAmber,
            Visible = true,
            ContextMenuStrip = trayMenu,
        };
        _trayIcon.DoubleClick += (_, _) => RestoreWindow();

        // --- SolidWorks polling timer ---
        _swPollTimer = new System.Windows.Forms.Timer { Interval = 3000 };
        _swPollTimer.Tick += (_, _) => UpdateSolidWorksStatus();
        _swPollTimer.Start();

        RefreshCliStatus();
        UpdateSolidWorksStatus();
        AppendLog("[launcher] Ready. Paste your pairing token and click Start Server.");

        if (_startMinimized)
        {
            WindowState = FormWindowState.Minimized;
            ShowInTaskbar = false;
            Hide();
            if (!string.IsNullOrWhiteSpace(_settings.GetToken()) && CliLocator.FindSwdMcpExe(_settings.CustomCliPath) is not null)
            {
                BeginInvoke(StartServer);
            }
        }
    }

    protected override void SetVisibleCore(bool value)
    {
        if (_startMinimized && !IsHandleCreated)
        {
            CreateHandle();
            value = false;
        }
        base.SetVisibleCore(value);
    }

    protected override void OnFormClosing(FormClosingEventArgs e)
    {
        if (!_exiting && e.CloseReason == CloseReason.UserClosing && _settings.MinimizeToTrayOnClose)
        {
            e.Cancel = true;
            Hide();
            ShowInTaskbar = false;
            if (!_shownTrayTip)
            {
                _shownTrayTip = true;
                _trayIcon.ShowBalloonTip(
                    2500,
                    "swd-mcp Launcher is still running",
                    "Use the system tray icon to re-open, stop the server, or exit.",
                    ToolTipIcon.Info
                );
            }
            return;
        }
        StopServerInternal();
        _swPollTimer.Stop();
        _swPollTimer.Dispose();
        _trayIcon.Visible = false;
        _trayIcon.Dispose();
        _iconOnline.Dispose();
        _iconAmber.Dispose();
        _iconCrimson.Dispose();
        base.OnFormClosing(e);
    }

    private void RestoreWindow()
    {
        ShowInTaskbar = true;
        Show();
        WindowState = FormWindowState.Normal;
        Activate();
    }

    private void ExitCompletely()
    {
        _exiting = true;
        StopServerInternal();
        Application.Exit();
    }

    private void PasteTokenFromClipboard()
    {
        try
        {
            if (Clipboard.ContainsText())
            {
                _tokenBox.Text = Clipboard.GetText().Trim();
                AppendLog("[launcher] Pasted pairing token from clipboard.");
            }
        }
        catch (Exception ex)
        {
            AppendLog($"[warn] Could not read clipboard: {ex.Message}");
        }
    }

    private void BrowseAllowedFolder()
    {
        using var dialog = new FolderBrowserDialog
        {
            Description = "Select the single folder AI clients are allowed to read/write CAD files in:",
            SelectedPath = Directory.Exists(_dirBox.Text) ? _dirBox.Text : LauncherSettings.DefaultAllowedDir(),
            UseDescriptionForTitle = true,
        };
        if (dialog.ShowDialog(this) == DialogResult.OK && !string.IsNullOrWhiteSpace(dialog.SelectedPath))
        {
            _dirBox.Text = dialog.SelectedPath;
        }
    }

    private string? RefreshCliStatus()
    {
        var exe = CliLocator.FindSwdMcpExe(_settings.CustomCliPath);
        if (exe is not null)
        {
            _cliPathLabel.Text = exe;
            _cliPathLabel.ForeColor = Green;
            _installCliBtn.Text = "Repair CLI";
        }
        else
        {
            _cliPathLabel.Text = "Not found — click Install / Repair CLI";
            _cliPathLabel.ForeColor = Crimson;
            _installCliBtn.Text = "Install CLI";
        }
        return exe;
    }

    private void UpdateSolidWorksStatus()
    {
        try
        {
            var running = Process.GetProcessesByName("SLDWORKS").Length > 0;
            if (running)
            {
                _swPill.Text = "● SLDWORKS running";
                _swPill.BackColor = GreenSoft;
                _swPill.ForeColor = Green;
            }
            else
            {
                _swPill.Text = "○ SLDWORKS closed";
                _swPill.BackColor = InputBg;
                _swPill.ForeColor = Muted;
            }
        }
        catch
        {
            _swPill.Text = "SLDWORKS: unknown";
        }
    }

    private void SetState(ServerState state)
    {
        if (InvokeRequired)
        {
            BeginInvoke(() => SetState(state));
            return;
        }
        _state = state;
        switch (state)
        {
            case ServerState.Online:
                _serverPill.Text = "● Online";
                _serverPill.BackColor = GreenSoft;
                _serverPill.ForeColor = Green;
                _startStopBtn.Text = "Stop Server";
                _startStopBtn.BackColor = Crimson;
                _trayToggleItem.Text = "Stop Server";
                _trayIcon.Text = "swd-mcp Launcher · Online";
                _trayIcon.Icon = _iconOnline;
                break;
            case ServerState.Starting:
                _serverPill.Text = "● Starting…";
                _serverPill.BackColor = AmberSoft;
                _serverPill.ForeColor = Amber;
                _startStopBtn.Text = "Stop Server";
                _startStopBtn.BackColor = Amber;
                _trayToggleItem.Text = "Stop Server";
                _trayIcon.Text = "swd-mcp Launcher · Connecting…";
                _trayIcon.Icon = _iconAmber;
                break;
            case ServerState.Error:
                _serverPill.Text = "● Error";
                _serverPill.BackColor = RedSoft;
                _serverPill.ForeColor = Crimson;
                _startStopBtn.Text = "Start Server";
                _startStopBtn.BackColor = Ink;
                _trayToggleItem.Text = "Start Server";
                _trayIcon.Text = "swd-mcp Launcher · Error";
                _trayIcon.Icon = _iconCrimson;
                break;
            default:
                _serverPill.Text = "● Offline";
                _serverPill.BackColor = AmberSoft;
                _serverPill.ForeColor = Amber;
                _startStopBtn.Text = "Start Server";
                _startStopBtn.BackColor = Ink;
                _trayToggleItem.Text = "Start Server";
                _trayIcon.Text = "swd-mcp Launcher · Offline";
                _trayIcon.Icon = _iconAmber;
                break;
        }
    }

    private void ToggleServer()
    {
        if (_serverProcess is { HasExited: false })
        {
            _stoppingByUser = true;
            StopServerInternal();
            SetState(ServerState.Offline);
            AppendLog("[launcher] Server stopped.");
        }
        else
        {
            StartServer();
        }
    }

    private void StartServer()
    {
        if (_serverProcess is { HasExited: false }) return;

        var cliExe = RefreshCliStatus();
        if (cliExe is null)
        {
            SetState(ServerState.Error);
            AppendLog("[error] swd-mcp.exe was not found. Click 'Install CLI' first.");
            return;
        }

        if (!CliLocator.IsValidRelayUrl(_relayBox.Text, out var relayUrl, out var urlErr))
        {
            SetState(ServerState.Error);
            AppendLog($"[error] {urlErr}");
            return;
        }

        var token = _tokenBox.Text.Trim();
        if (token.Length < 16)
        {
            SetState(ServerState.Error);
            AppendLog("[error] Paste your valid PC pairing token from the website (Step 2) first.");
            return;
        }

        var allowedDir = _dirBox.Text.Trim();
        if (string.IsNullOrWhiteSpace(allowedDir))
        {
            allowedDir = LauncherSettings.DefaultAllowedDir();
            _dirBox.Text = allowedDir;
        }

        try
        {
            Directory.CreateDirectory(allowedDir);
        }
        catch (Exception ex)
        {
            SetState(ServerState.Error);
            AppendLog($"[error] Cannot create Allowed CAD Folder: {ex.Message}");
            return;
        }

        // Persist DPAPI-encrypted settings
        try
        {
            _settings.RelayUrl = relayUrl;
            _settings.AllowedDir = allowedDir;
            _settings.SetToken(token);
            _settings.Save();
        }
        catch (Exception ex)
        {
            AppendLog($"[warn] Could not save encrypted settings: {ex.Message}");
        }

        _stoppingByUser = false;
        _activeTokenForScrub = token;
        SetState(ServerState.Starting);
        AppendLog($"[launcher] Starting relay bridge -> {relayUrl}");
        AppendLog($"[launcher] Sandbox folder -> {allowedDir}");

        var psi = new ProcessStartInfo
        {
            FileName = cliExe,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8,
            StandardErrorEncoding = Encoding.UTF8,
        };
        psi.ArgumentList.Add("connect");
        psi.ArgumentList.Add("--relay");
        psi.ArgumentList.Add(relayUrl);
        psi.ArgumentList.Add("--allowed-dir");
        psi.ArgumentList.Add(allowedDir);
        // Pass pairing token via environment variable instead of CLI args so process lists never expose it.
        psi.Environment["SWD_DEVICE_TOKEN"] = token;
        psi.Environment["PYTHONUNBUFFERED"] = "1";
        psi.Environment["PYTHONIOENCODING"] = "utf-8";

        try
        {
            var proc = new Process { StartInfo = psi, EnableRaisingEvents = true };
            proc.OutputDataReceived += (_, e) =>
            {
                if (string.IsNullOrEmpty(e.Data)) return;
                HandleProcessOutput(e.Data, isError: false);
            };
            proc.ErrorDataReceived += (_, e) =>
            {
                if (string.IsNullOrEmpty(e.Data)) return;
                HandleProcessOutput(e.Data, isError: true);
            };
            proc.Exited += (_, _) =>
            {
                var exitCode = 0;
                try { exitCode = proc.ExitCode; } catch { }
                if (_stoppingByUser || _exiting)
                {
                    SetState(ServerState.Offline);
                }
                else
                {
                    SetState(ServerState.Error);
                    AppendLog($"[error] swd-mcp exited unexpectedly (code {exitCode}).");
                }
            };

            if (!proc.Start())
            {
                SetState(ServerState.Error);
                AppendLog("[error] Failed to launch swd-mcp.exe.");
                return;
            }

            _serverProcess = proc;
            proc.BeginOutputReadLine();
            proc.BeginErrorReadLine();
        }
        catch (Exception ex)
        {
            SetState(ServerState.Error);
            AppendLog($"[error] Could not start swd-mcp.exe: {ex.Message}");
        }
    }

    private void HandleProcessOutput(string line, bool isError)
    {
        var prefix = isError ? "[stderr] " : "";
        AppendLog(prefix + line);

        if (line.Contains("Connected live", StringComparison.OrdinalIgnoreCase))
        {
            SetState(ServerState.Online);
        }
        else if (
            line.Contains("401", StringComparison.OrdinalIgnoreCase) ||
            line.Contains("Invalid or revoked device token", StringComparison.OrdinalIgnoreCase) ||
            line.Contains("No module named 'websockets'", StringComparison.OrdinalIgnoreCase)
        )
        {
            SetState(ServerState.Error);
        }
        else if (
            _state == ServerState.Online &&
            (line.Contains("Reconnecting", StringComparison.OrdinalIgnoreCase) ||
             line.Contains("Connection closed", StringComparison.OrdinalIgnoreCase))
        )
        {
            SetState(ServerState.Starting);
        }
    }

    private void StopServerInternal()
    {
        var proc = _serverProcess;
        _serverProcess = null;
        if (proc is null) return;
        try
        {
            if (!proc.HasExited)
            {
                proc.Kill(entireProcessTree: true);
                proc.WaitForExit(3000);
            }
        }
        catch
        {
            // Process may already have exited.
        }
        finally
        {
            proc.Dispose();
        }
    }

    private void LaunchCliInstaller()
    {
        var script = $$"""
            $repo = "$env:LOCALAPPDATA\swd-mcp"
            Write-Host '[swd-mcp] Running official installer (-NoSetup)...' -ForegroundColor Cyan
            & ([scriptblock]::Create((irm '{{CliLocator.InstallPs1Url}}'))) -NoSetup
            if ($LASTEXITCODE -and $LASTEXITCODE -ne 0) {
                Write-Host "[ERROR] install.ps1 exited with code $LASTEXITCODE" -ForegroundColor Red
                return
            }
            $vp = Join-Path $repo '.venv\Scripts\python.exe'
            if (Test-Path $vp) {
                $spec = "${repo}[cad,remote]"
                Write-Host '[swd-mcp] Ensuring [cad,remote] extras are installed...' -ForegroundColor Cyan
                $uv = Get-Command uv -ErrorAction SilentlyContinue
                $hasPip = $false
                try {
                    & $vp -m pip --version *> $null
                    $hasPip = ($LASTEXITCODE -eq 0)
                } catch {
                    $hasPip = $false
                }
                if ($hasPip) {
                    & $vp -m pip install -e $spec
                } elseif ($uv) {
                    & $uv.Source pip install --python $vp -e $spec
                } else {
                    Write-Host '[WARN] Neither pip nor uv found for .venv; install uv or re-run install.ps1.' -ForegroundColor Yellow
                }
            }
            Write-Host ''
            Write-Host 'Done! Return to SolidWorks MCP Launcher and click Start Server.' -ForegroundColor Green
            """;

        try
        {
            var encoded = Convert.ToBase64String(Encoding.Unicode.GetBytes(script));
            Process.Start(
                new ProcessStartInfo
                {
                    FileName = "powershell.exe",
                    UseShellExecute = true,
                    Arguments = $"-NoExit -ExecutionPolicy Bypass -EncodedCommand {encoded}",
                }
            );
            AppendLog("[launcher] Opened PowerShell installer for swd-mcp[cad,remote].");
        }
        catch (Exception ex)
        {
            AppendLog($"[error] Failed to open installer: {ex.Message}");
        }
    }

    private async Task RunDoctorAsync()
    {
        var cliExe = RefreshCliStatus();
        if (cliExe is null)
        {
            AppendLog("[error] Install swd-mcp CLI before running swd-doctor.");
            return;
        }
        AppendLog("[launcher] Running swd-mcp doctor…");
        await Task.Run(() =>
        {
            try
            {
                var psi = new ProcessStartInfo
                {
                    FileName = cliExe,
                    UseShellExecute = false,
                    CreateNoWindow = true,
                    RedirectStandardOutput = true,
                    RedirectStandardError = true,
                    StandardOutputEncoding = Encoding.UTF8,
                    StandardErrorEncoding = Encoding.UTF8,
                };
                psi.ArgumentList.Add("doctor");
                psi.Environment["PYTHONIOENCODING"] = "utf-8";
                using var proc = Process.Start(psi);
                if (proc is null) return;
                var stdout = proc.StandardOutput.ReadToEnd();
                var stderr = proc.StandardError.ReadToEnd();
                proc.WaitForExit(30_000);
                foreach (var line in (stdout + "\n" + stderr).Split(new[] { "\r\n", "\n" }, StringSplitOptions.RemoveEmptyEntries))
                {
                    AppendLog("[doctor] " + line);
                }
            }
            catch (Exception ex)
            {
                AppendLog($"[error] swd-doctor failed: {ex.Message}");
            }
        });
    }

    private void OpenWebDashboard()
    {
        if (!CliLocator.IsValidRelayUrl(_relayBox.Text, out var relayUrl, out _))
        {
            relayUrl = LauncherSettings.DefaultRelayUrl;
        }
        try
        {
            Process.Start(new ProcessStartInfo($"{relayUrl}/#/install?mode=web") { UseShellExecute = true });
        }
        catch (Exception ex)
        {
            AppendLog($"[error] Could not open browser: {ex.Message}");
        }
    }

    private void CopyMcpUrl()
    {
        if (!CliLocator.IsValidRelayUrl(_relayBox.Text, out var relayUrl, out _))
        {
            relayUrl = LauncherSettings.DefaultRelayUrl;
        }
        try
        {
            Clipboard.SetText($"{relayUrl}/mcp");
            AppendLog($"[launcher] Copied MCP URL: {relayUrl}/mcp");
        }
        catch (Exception ex)
        {
            AppendLog($"[error] Clipboard failed: {ex.Message}");
        }
    }

    private void AppendLog(string message)
    {
        if (InvokeRequired)
        {
            try { BeginInvoke(() => AppendLog(message)); } catch { }
            return;
        }
        var safe = message;
        if (!string.IsNullOrEmpty(_activeTokenForScrub) && safe.Contains(_activeTokenForScrub, StringComparison.Ordinal))
        {
            safe = safe.Replace(_activeTokenForScrub, "[REDACTED_TOKEN]", StringComparison.Ordinal);
        }
        var stamp = DateTime.Now.ToString("HH:mm:ss");
        _logBox.AppendText($"{stamp}  {safe}{Environment.NewLine}");
        _logLineCount++;
        if (_logLineCount > MaxLogLines)
        {
            var lines = _logBox.Lines;
            var keep = lines.Skip(lines.Length - MaxLogLines + 50).ToArray();
            _logBox.Lines = keep;
            _logLineCount = keep.Length;
        }
        _logBox.SelectionStart = _logBox.TextLength;
        _logBox.ScrollToCaret();
    }

    private static Panel CreateCardPanel() => new()
    {
        Dock = DockStyle.Fill,
        AutoSize = true,
        BackColor = CardSurface,
        Padding = new Padding(16),
        BorderStyle = BorderStyle.FixedSingle,
    };

    private static Label CreatePill(string text, Color bg, Color fg) => new()
    {
        Text = text,
        AutoSize = true,
        BackColor = bg,
        ForeColor = fg,
        Font = new Font("Segoe UI Semibold", 8.5f),
        Padding = new Padding(10, 4, 10, 4),
        TextAlign = ContentAlignment.MiddleCenter,
    };

    private static Label CreateFieldLabel(string text) => new()
    {
        Text = text,
        AutoSize = true,
        ForeColor = Muted,
        Font = new Font("Segoe UI Semibold", 8.8f),
        Anchor = AnchorStyles.Left,
        Margin = new Padding(0, 6, 8, 8),
    };

    private static TextBox CreateTextBox(string text) => new()
    {
        Text = text,
        Dock = DockStyle.Fill,
        BackColor = InputBg,
        ForeColor = Ink,
        BorderStyle = BorderStyle.FixedSingle,
        Font = new Font("Consolas", 9f),
        Margin = new Padding(0, 4, 0, 8),
    };

    private static Button CreateSecondaryButton(string text)
    {
        var btn = new Button
        {
            Text = text,
            AutoSize = true,
            Height = 29,
            FlatStyle = FlatStyle.Flat,
            BackColor = CardSurface,
            ForeColor = Ink,
            Font = new Font("Segoe UI", 8.6f),
            Padding = new Padding(10, 0, 10, 0),
            Cursor = Cursors.Hand,
        };
        btn.FlatAppearance.BorderColor = CardBorder;
        btn.FlatAppearance.BorderSize = 1;
        return btn;
    }

    [DllImport("user32.dll", CharSet = CharSet.Auto)]
    private static extern bool DestroyIcon(IntPtr handle);

    private static Icon BuildTrayIcon(Color dotColor)
    {
        using var bmp = new Bitmap(32, 32);
        using var g = Graphics.FromImage(bmp);
        g.SmoothingMode = SmoothingMode.AntiAlias;
        g.Clear(Color.Transparent);

        using var bgBrush = new SolidBrush(Ink);
        g.FillRoundedRectangle(bgBrush, new Rectangle(2, 2, 28, 28), 7);

        using var paperBrush = new SolidBrush(BgPaper);
        g.FillRectangle(paperBrush, 8, 10, 10, 12);

        using var dotBrush = new SolidBrush(dotColor);
        g.FillEllipse(dotBrush, 16, 15, 10, 10);

        var hIcon = bmp.GetHicon();
        try
        {
            using var temp = Icon.FromHandle(hIcon);
            return (Icon)temp.Clone();
        }
        finally
        {
            DestroyIcon(hIcon);
        }
    }
}

internal static class GraphicsExtensions
{
    public static void FillRoundedRectangle(this Graphics g, Brush brush, Rectangle rect, int radius)
    {
        using var path = new GraphicsPath();
        var d = radius * 2;
        path.AddArc(rect.X, rect.Y, d, d, 180, 90);
        path.AddArc(rect.Right - d, rect.Y, d, d, 270, 90);
        path.AddArc(rect.Right - d, rect.Bottom - d, d, d, 0, 90);
        path.AddArc(rect.X, rect.Bottom - d, d, d, 90, 90);
        path.CloseFigure();
        g.FillPath(brush, path);
    }
}
