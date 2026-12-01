using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;

namespace SwCadAi.DotNetBridge;

public sealed record DialogEvent(
    long Handle,
    string Title,
    int ProcessId,
    bool Dismissed);

/// <summary>
/// Monitors Win32 #32770 modal dialogs owned by SLDWORKS.exe so COM automation never hangs silently.
/// </summary>
public sealed class DialogWatchdog
{
    private const uint WmClose = 0x0010;

    public IReadOnlyList<DialogEvent> ScanSolidWorksDialogs(bool autoDismiss = false)
    {
        var swPids = Process.GetProcessesByName("SLDWORKS")
            .Select(p => p.Id)
            .ToHashSet();

        if (swPids.Count == 0)
        {
            return Array.Empty<DialogEvent>();
        }

        var found = new List<DialogEvent>();
        EnumWindows((hwnd, lParam) =>
        {
            if (!IsWindowVisible(hwnd))
            {
                return true;
            }
            GetWindowThreadProcessId(hwnd, out uint pid);
            if (!swPids.Contains((int)pid))
            {
                return true;
            }

            var classBuf = new StringBuilder(64);
            _ = GetClassName(hwnd, classBuf, classBuf.Capacity);
            if (!string.Equals(classBuf.ToString(), "#32770", StringComparison.Ordinal))
            {
                return true;
            }

            var titleBuf = new StringBuilder(256);
            _ = GetWindowText(hwnd, titleBuf, titleBuf.Capacity);
            string title = titleBuf.ToString().Trim();

            bool dismissed = false;
            if (autoDismiss)
            {
                dismissed = PostMessage(hwnd, WmClose, IntPtr.Zero, IntPtr.Zero);
            }
            found.Add(new DialogEvent(hwnd.ToInt64(), title, (int)pid, dismissed));
            return true;
        }, IntPtr.Zero);

        return found;
    }

    private delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);

    [DllImport("user32.dll")]
    private static extern bool EnumWindows(EnumWindowsProc lpEnumFunc, IntPtr lParam);

    [DllImport("user32.dll")]
    private static extern bool IsWindowVisible(IntPtr hWnd);

    [DllImport("user32.dll")]
    private static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint lpdwProcessId);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern int GetClassName(IntPtr hWnd, StringBuilder lpClassName, int nMaxCount);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern int GetWindowText(IntPtr hWnd, StringBuilder lpString, int nMaxCount);

    [DllImport("user32.dll")]
    private static extern bool PostMessage(IntPtr hWnd, uint msg, IntPtr wParam, IntPtr lParam);
}
