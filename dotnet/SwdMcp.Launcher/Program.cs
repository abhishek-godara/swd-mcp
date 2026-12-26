namespace SwdMcp.Launcher;

internal static class Program
{
    [STAThread]
    private static void Main(string[] args)
    {
        using var mutex = new Mutex(initiallyOwned: true, @"Local\SwdMcp.Launcher.Singleton", out var createdNew);
        if (!createdNew)
        {
            MessageBox.Show(
                "SolidWorks MCP Launcher is already running.\nCheck your Windows system tray (near the clock) to open it.",
                "SolidWorks MCP Launcher",
                MessageBoxButtons.OK,
                MessageBoxIcon.Information
            );
            return;
        }

        ApplicationConfiguration.Initialize();
        Application.SetUnhandledExceptionMode(UnhandledExceptionMode.CatchException);
        Application.ThreadException += (_, e) =>
            MessageBox.Show(
                $"Unexpected error:\n{e.Exception.Message}",
                "SolidWorks MCP Launcher",
                MessageBoxButtons.OK,
                MessageBoxIcon.Error
            );

        var startMinimized = args.Any(a => a.Equals("--minimized", StringComparison.OrdinalIgnoreCase));
        Application.Run(new MainForm(startMinimized));
    }
}
