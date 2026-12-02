using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.Json.Serialization;

namespace SwCadAi.DotNetBridge;

public sealed record DialogEvent(
    [property: JsonPropertyName("handle")] long Handle,
    [property: JsonPropertyName("title")] string Title,
    [property: JsonPropertyName("process_id")] int ProcessId,
    [property: JsonPropertyName("dismissed")] bool Dismissed);

public sealed record VisibleSolidWorksWindow(
    [property: JsonPropertyName("pid")] int Pid,
    [property: JsonPropertyName("hwnd")] long Hwnd,
    [property: JsonPropertyName("title")] string Title,
    [property: JsonPropertyName("class_name")] string ClassName);

/// <summary>
/// Monitors Win32 #32770 modal dialogs, Welcome screens, and visible windows owned by SLDWORKS.exe.
/// </summary>
public sealed class DialogWatchdog
{
    private const uint WmClose = 0x0010;

    public static IReadOnlyList<int> GetRunningSldWorksPids()
        => Process.GetProcessesByName("SLDWORKS").Select(p => p.Id).OrderBy(id => id).ToArray();

    public IReadOnlyList<VisibleSolidWorksWindow> GetVisibleSolidWorksWindows()
    {
        var swPids = GetRunningSldWorksPids().ToHashSet();
        if (swPids.Count == 0)
        {
            return Array.Empty<VisibleSolidWorksWindow>();
        }

        var windows = new List<VisibleSolidWorksWindow>();
        EnumWindows((hwnd, _) =>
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
            if (GetWindow(hwnd, 4) != IntPtr.Zero) // GW_OWNER = 4; skip owned child popups
            {
                return true;
            }

            var classBuf = new StringBuilder(128);
            _ = GetClassName(hwnd, classBuf, classBuf.Capacity);
            string cls = classBuf.ToString();

            var titleBuf = new StringBuilder(256);
            _ = GetWindowText(hwnd, titleBuf, titleBuf.Capacity);
            string title = titleBuf.ToString().Trim();

            if (string.IsNullOrEmpty(title) || cls == "#32770")
            {
                return true;
            }
            windows.Add(new VisibleSolidWorksWindow((int)pid, hwnd.ToInt64(), title, cls));
            return true;
        }, IntPtr.Zero);

        return windows;
    }

    public IReadOnlyList<DialogEvent> ScanSolidWorksDialogs(bool autoDismiss = false, int? targetPid = null)
    {
        var swPids = targetPid.HasValue
            ? new HashSet<int> { targetPid.Value }
            : GetRunningSldWorksPids().ToHashSet();

        if (swPids.Count == 0)
        {
            return Array.Empty<DialogEvent>();
        }

        var found = new List<DialogEvent>();
        EnumWindows((hwnd, _) =>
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
            string cls = classBuf.ToString();

            var titleBuf = new StringBuilder(256);
            _ = GetWindowText(hwnd, titleBuf, titleBuf.Capacity);
            string title = titleBuf.ToString().Trim();

            bool isModal = string.Equals(cls, "#32770", StringComparison.Ordinal);
            bool isWelcome = title.StartsWith("Welcome - SOLIDWORKS", StringComparison.OrdinalIgnoreCase);
            if (!isModal && !isWelcome)
            {
                return true;
            }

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

    public int DismissWelcomeModals(int? targetPid = null)
    {
        var events = ScanSolidWorksDialogs(autoDismiss: false, targetPid: targetPid);
        int closed = 0;
        foreach (var ev in events)
        {
            if (ev.Title.StartsWith("Welcome - SOLIDWORKS", StringComparison.OrdinalIgnoreCase))
            {
                if (PostMessage(new IntPtr(ev.Handle), WmClose, IntPtr.Zero, IntPtr.Zero))
                {
                    closed++;
                }
            }
        }
        return closed;
    }

    private delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);

    [DllImport("user32.dll")]
    private static extern bool EnumWindows(EnumWindowsProc lpEnumFunc, IntPtr lParam);

    [DllImport("user32.dll")]
    private static extern bool IsWindowVisible(IntPtr hWnd);

    [DllImport("user32.dll")]
    private static extern IntPtr GetWindow(IntPtr hWnd, uint uCmd);

    [DllImport("user32.dll")]
    private static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint lpdwProcessId);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern int GetClassName(IntPtr hWnd, StringBuilder lpClassName, int nMaxCount);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern int GetWindowText(IntPtr hWnd, StringBuilder lpString, int nMaxCount);

    [DllImport("user32.dll")]
    private static extern bool PostMessage(IntPtr hWnd, uint msg, IntPtr wParam, IntPtr lParam);
}
