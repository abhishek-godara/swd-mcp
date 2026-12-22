using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.Json.Serialization;

namespace SwCadAi.DotNetBridge;

public sealed record DialogButtonDto(
    [property: JsonPropertyName("handle")] long Handle,
    [property: JsonPropertyName("control_id")] int ControlId,
    [property: JsonPropertyName("label")] string Label,
    [property: JsonPropertyName("enabled")] bool Enabled);

public sealed record DialogEvent(
    [property: JsonPropertyName("handle")] long Handle,
    [property: JsonPropertyName("title")] string Title,
    [property: JsonPropertyName("process_id")] int ProcessId,
    [property: JsonPropertyName("dismissed")] bool Dismissed,
    [property: JsonPropertyName("class_name")] string ClassName = "",
    [property: JsonPropertyName("body_text")] string BodyText = "",
    [property: JsonPropertyName("buttons")] IReadOnlyList<DialogButtonDto>? Buttons = null,
    [property: JsonPropertyName("risk_level")] string RiskLevel = "warning",
    [property: JsonPropertyName("crop_path")] string? CropPath = null);

public sealed record DialogActionResult(
    [property: JsonPropertyName("status")] string Status,
    [property: JsonPropertyName("handle")] long Handle,
    [property: JsonPropertyName("action_taken")] string ActionTaken,
    [property: JsonPropertyName("button_label")] string? ButtonLabel,
    [property: JsonPropertyName("control_id")] int? ControlId,
    [property: JsonPropertyName("dialog_still_open")] bool DialogStillOpen,
    [property: JsonPropertyName("message")] string Message);

public sealed record VisibleSolidWorksWindow(
    [property: JsonPropertyName("pid")] int Pid,
    [property: JsonPropertyName("hwnd")] long Hwnd,
    [property: JsonPropertyName("title")] string Title,
    [property: JsonPropertyName("class_name")] string ClassName);

public sealed record ProcessMemoryReport(
    [property: JsonPropertyName("sw_ram_mb")] double SwRamMb,
    [property: JsonPropertyName("sw_ram_by_pid_mb")] Dictionary<string, double> SwRamByPidMb,
    [property: JsonPropertyName("sys_total_ram_mb")] double SysTotalRamMb,
    [property: JsonPropertyName("sys_free_ram_mb")] double SysFreeRamMb,
    [property: JsonPropertyName("sys_used_pct")] double SysUsedPct,
    [property: JsonPropertyName("is_hung")] bool IsHung,
    [property: JsonPropertyName("ram_warning")] bool RamWarning);

/// <summary>
/// Monitors Win32 #32770 modal dialogs, Welcome screens, owned popup prompts,
/// window hang state, and system/process memory for SLDWORKS.exe.
/// </summary>
public sealed class DialogWatchdog
{
    private const uint WmClose = 0x0010;
    private const uint WmCommand = 0x0111;
    private const uint WmGetText = 0x000D;
    private const uint WmGetTextLength = 0x000E;
    private const uint BmClick = 0x00F5;
    private const uint PwRenderFullContent = 0x00000002;
    private const int GwlId = -12;
    private const uint GwOwner = 4;
    private const int SwShowNormal = 1;
    private const double DefaultFreeRamFloorMb = 2048.0;
    private const double DefaultUsedRamWarnPct = 85.0;

    private static readonly string[] DestructiveKeywords =
    {
        "discard", "don't save", "do not save", "delete", "overwrite", "replace existing",
        "break external", "break reference", "permanently", "cannot be undone", "suppress all",
        "remove all", "close without saving", "lose changes", "convert file", "upgrade",
    };

    private static readonly string[] InfoKeywords =
    {
        "completed", "finished", "tip of the day", "what's new", "did you know",
    };

    public static IReadOnlyList<int> GetRunningSldWorksPids()
        => Process.GetProcessesByName("SLDWORKS").Select(p => p.Id).OrderBy(id => id).ToArray();

    public ProcessMemoryReport ReadMemoryAndHangState(long? mainHwnd = null, int? targetPid = null)
    {
        var byPid = new Dictionary<string, double>();
        double totalSwBytes = 0.0;
        try
        {
            var procs = Process.GetProcessesByName("SLDWORKS");
            foreach (var proc in procs)
            {
                using (proc)
                {
                    if (targetPid.HasValue && proc.Id != targetPid.Value)
                    {
                        continue;
                    }
                    try
                    {
                        proc.Refresh();
                        double mb = Math.Round(proc.WorkingSet64 / (1024.0 * 1024.0), 1);
                        byPid[proc.Id.ToString()] = mb;
                        totalSwBytes += proc.WorkingSet64;
                    }
                    catch
                    {
                        // Process may have exited mid-poll
                    }
                }
            }
        }
        catch
        {
            // Ignore process enumeration failures
        }

        double sysTotalMb = 0.0;
        double sysFreeMb = 0.0;
        double sysUsedPct = 0.0;
        try
        {
            var mem = new MEMORYSTATUSEX { dwLength = (uint)Marshal.SizeOf<MEMORYSTATUSEX>() };
            if (GlobalMemoryStatusEx(ref mem))
            {
                sysTotalMb = Math.Round(mem.ullTotalPhys / (1024.0 * 1024.0), 1);
                sysFreeMb = Math.Round(mem.ullAvailPhys / (1024.0 * 1024.0), 1);
                sysUsedPct = mem.dwMemoryLoad;
            }
        }
        catch
        {
            // Ignore memory query failure
        }

        bool isHung = false;
        if (mainHwnd.HasValue && mainHwnd.Value != 0)
        {
            try
            {
                isHung = IsHungAppWindow(new IntPtr(mainHwnd.Value));
            }
            catch
            {
                isHung = false;
            }
        }

        bool ramWarning = (sysTotalMb > 0.0 && sysFreeMb < DefaultFreeRamFloorMb) || sysUsedPct >= DefaultUsedRamWarnPct;
        return new ProcessMemoryReport(
            SwRamMb: Math.Round(totalSwBytes / (1024.0 * 1024.0), 1),
            SwRamByPidMb: byPid,
            SysTotalRamMb: sysTotalMb,
            SysFreeRamMb: sysFreeMb,
            SysUsedPct: sysUsedPct,
            IsHung: isHung,
            RamWarning: ramWarning);
    }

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
            if (GetWindow(hwnd, GwOwner) != IntPtr.Zero) // skip owned child popups
            {
                return true;
            }

            string cls = ReadClassName(hwnd);
            string title = ReadWindowTextSafe(hwnd).Trim();
            if (string.IsNullOrEmpty(title) || cls == "#32770")
            {
                return true;
            }
            windows.Add(new VisibleSolidWorksWindow((int)pid, hwnd.ToInt64(), title, cls));
            return true;
        }, IntPtr.Zero);

        return windows;
    }

    public IReadOnlyList<DialogEvent> ScanSolidWorksDialogs(
        bool autoDismiss = false,
        int? targetPid = null,
        bool includeDetails = true,
        string? captureDir = null)
    {
        var swPids = targetPid.HasValue
            ? new HashSet<int> { targetPid.Value }
            : GetRunningSldWorksPids().ToHashSet();

        if (swPids.Count == 0)
        {
            return Array.Empty<DialogEvent>();
        }

        if (!string.IsNullOrWhiteSpace(captureDir))
        {
            try { Directory.CreateDirectory(captureDir); } catch { captureDir = null; }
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

            string cls = ReadClassName(hwnd);
            string title = ReadWindowTextSafe(hwnd).Trim();
            bool hasOwner = GetWindow(hwnd, GwOwner) != IntPtr.Zero;

            bool isModal = string.Equals(cls, "#32770", StringComparison.Ordinal);
            bool isWelcome = title.StartsWith("Welcome - SOLIDWORKS", StringComparison.OrdinalIgnoreCase);
            bool isOwnedPopup = hasOwner && !string.IsNullOrWhiteSpace(title)
                && !title.StartsWith("SOLIDWORKS ", StringComparison.OrdinalIgnoreCase)
                && !cls.StartsWith("Afx:", StringComparison.Ordinal);
            if (!isModal && !isWelcome && !isOwnedPopup)
            {
                return true;
            }

            string bodyText = "";
            List<DialogButtonDto> buttons = new();
            if (includeDetails)
            {
                var (text, btns) = InspectDialogChildren(hwnd, title);
                bodyText = text;
                buttons = btns;
                if (isModal
                    && string.IsNullOrWhiteSpace(title)
                    && buttons.Count == 0
                    && string.Equals(
                        bodyText.Replace("\r\n", "\n").Trim(),
                        "Title\nDescription\nButton1\nButton2",
                        StringComparison.OrdinalIgnoreCase))
                {
                    return true;
                }
            }

            string riskLevel = ClassifyDialogRisk(title, bodyText, isWelcome);
            string? cropPath = null;
            if (!string.IsNullOrWhiteSpace(captureDir))
            {
                string candidate = Path.Combine(captureDir, $"sw_dialog_{hwnd.ToInt64()}.bmp");
                if (TryCaptureWindowBmp(hwnd, candidate))
                {
                    cropPath = candidate;
                }
            }

            bool dismissed = false;
            if (autoDismiss)
            {
                dismissed = PostMessage(hwnd, WmClose, IntPtr.Zero, IntPtr.Zero);
            }

            found.Add(new DialogEvent(
                Handle: hwnd.ToInt64(),
                Title: title,
                ProcessId: (int)pid,
                Dismissed: dismissed,
                ClassName: cls,
                BodyText: bodyText,
                Buttons: buttons,
                RiskLevel: riskLevel,
                CropPath: cropPath));
            return true;
        }, IntPtr.Zero);

        return found;
    }

    public DialogActionResult RespondToDialog(
        long handle,
        int? controlId = null,
        string? buttonLabel = null,
        bool closeWindow = false,
        int? targetPid = null)
    {
        var hwnd = new IntPtr(handle);
        if (!IsWindow(hwnd) || !IsWindowVisible(hwnd))
        {
            return new DialogActionResult(
                "not_found", handle, "none", null, null, false,
                $"Dialog handle {handle} is no longer open.");
        }

        GetWindowThreadProcessId(hwnd, out uint pid);
        var validPids = targetPid.HasValue
            ? new HashSet<int> { targetPid.Value }
            : GetRunningSldWorksPids().ToHashSet();
        if (!validPids.Contains((int)pid))
        {
            return new DialogActionResult(
                "blocked", handle, "none", null, null, true,
                $"Refusing to click window {handle}: PID {pid} is not the bound SLDWORKS.exe process.");
        }

        string cls = ReadClassName(hwnd);
        string title = ReadWindowTextSafe(hwnd).Trim();
        bool hasOwner = GetWindow(hwnd, GwOwner) != IntPtr.Zero;
        bool isDialog = string.Equals(cls, "#32770", StringComparison.Ordinal)
            || title.StartsWith("Welcome - SOLIDWORKS", StringComparison.OrdinalIgnoreCase)
            || hasOwner;
        if (!isDialog)
        {
            return new DialogActionResult(
                "blocked", handle, "none", null, null, true,
                $"Refusing to close main SolidWorks window '{title}' (class='{cls}').");
        }

        if (closeWindow && !controlId.HasValue && string.IsNullOrWhiteSpace(buttonLabel))
        {
            bool posted = PostMessage(hwnd, WmClose, IntPtr.Zero, IntPtr.Zero);
            Thread.Sleep(250);
            bool stillOpen = IsWindow(hwnd) && IsWindowVisible(hwnd);
            return new DialogActionResult(
                posted ? "ok" : "error",
                handle,
                "wm_close",
                null,
                null,
                stillOpen,
                posted
                    ? $"Sent WM_CLOSE to dialog '{title}' (still_open={stillOpen})."
                    : $"Failed to post WM_CLOSE to dialog '{title}'.");
        }

        var (_, buttons) = InspectDialogChildren(hwnd, title);
        DialogButtonDto? match = null;
        if (controlId.HasValue)
        {
            match = buttons.FirstOrDefault(b => b.ControlId == controlId.Value);
        }
        if (match is null && !string.IsNullOrWhiteSpace(buttonLabel))
        {
            string wanted = NormalizeButtonLabel(buttonLabel);
            match = buttons.FirstOrDefault(b => NormalizeButtonLabel(b.Label).Equals(wanted, StringComparison.OrdinalIgnoreCase))
                ?? buttons.FirstOrDefault(b => NormalizeButtonLabel(b.Label).Contains(wanted, StringComparison.OrdinalIgnoreCase));
        }

        if (match is null)
        {
            string available = string.Join(", ", buttons.Select(b => $"'{b.Label}'(id={b.ControlId})"));
            return new DialogActionResult(
                "not_found", handle, "none", buttonLabel, controlId, true,
                $"No matching button found on dialog '{title}'. Available buttons: [{available}].");
        }

        if (!match.Enabled)
        {
            return new DialogActionResult(
                "blocked", handle, "none", match.Label, match.ControlId, true,
                $"Button '{match.Label}' (id={match.ControlId}) on dialog '{title}' is disabled.");
        }

        var btnHwnd = new IntPtr(match.Handle);
        bool clicked = PostMessage(btnHwnd, BmClick, IntPtr.Zero, IntPtr.Zero);
        if (!clicked && match.ControlId != 0)
        {
            clicked = PostMessage(hwnd, WmCommand, new IntPtr(match.ControlId), btnHwnd);
        }

        Thread.Sleep(250);
        bool stillOpenAfter = IsWindow(hwnd) && IsWindowVisible(hwnd);
        return new DialogActionResult(
            clicked ? "ok" : "error",
            handle,
            "button_click",
            match.Label,
            match.ControlId,
            stillOpenAfter,
            clicked
                ? $"Clicked '{match.Label}' (id={match.ControlId}) on dialog '{title}' (still_open={stillOpenAfter})."
                : $"Failed to click '{match.Label}' (id={match.ControlId}) on dialog '{title}'.");
    }

    public int DismissWelcomeModals(int? targetPid = null)
    {
        var events = ScanSolidWorksDialogs(autoDismiss: false, targetPid: targetPid, includeDetails: false);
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

    private static (string BodyText, List<DialogButtonDto> Buttons) InspectDialogChildren(IntPtr dialogHwnd, string title)
    {
        var textParts = new List<string>();
        var buttons = new List<DialogButtonDto>();
        var seenText = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        if (!string.IsNullOrWhiteSpace(title))
        {
            seenText.Add(title.Trim());
        }

        EnumChildWindows(dialogHwnd, (child, _) =>
        {
            if (!IsWindowVisible(child))
            {
                return true;
            }
            string cls = ReadClassName(child);
            string text = ReadWindowTextSafe(child).Trim();
            int ctrlId = GetWindowLong(child, GwlId);

            if (cls.Equals("Button", StringComparison.OrdinalIgnoreCase))
            {
                if (!string.IsNullOrWhiteSpace(text))
                {
                    buttons.Add(new DialogButtonDto(
                        Handle: child.ToInt64(),
                        ControlId: ctrlId,
                        Label: text.Replace("&", string.Empty),
                        Enabled: IsWindowEnabled(child)));
                }
                return true;
            }

            bool isTextControl = cls.Equals("Static", StringComparison.OrdinalIgnoreCase)
                || cls.Equals("Edit", StringComparison.OrdinalIgnoreCase)
                || cls.StartsWith("RichEdit", StringComparison.OrdinalIgnoreCase)
                || cls.Equals("SysLink", StringComparison.OrdinalIgnoreCase);

            if (isTextControl && !string.IsNullOrWhiteSpace(text) && seenText.Add(text))
            {
                textParts.Add(text);
            }
            return true;
        }, IntPtr.Zero);

        return (string.Join("\n", textParts), buttons);
    }

    private static string ClassifyDialogRisk(string title, string bodyText, bool isWelcome)
    {
        if (isWelcome) return "benign_splash";
        string combined = $"{title}\n{bodyText}".ToLowerInvariant();
        if (DestructiveKeywords.Any(combined.Contains)) return "destructive";
        if (InfoKeywords.Any(combined.Contains)) return "info";
        return "warning";
    }

    private static string NormalizeButtonLabel(string label)
        => label.Replace("&", string.Empty).Trim();

    private static string ReadClassName(IntPtr hwnd)
    {
        var buf = new StringBuilder(128);
        _ = GetClassName(hwnd, buf, buf.Capacity);
        return buf.ToString();
    }

    private const uint SmtoAbortIfHung = 0x0002;
    private const uint TimeoutMs = 500;

    private static string ReadWindowTextSafe(IntPtr hwnd)
    {
        if (SendMessageTimeout(hwnd, WmGetTextLength, IntPtr.Zero, IntPtr.Zero, SmtoAbortIfHung, TimeoutMs, out IntPtr lenRes) != IntPtr.Zero)
        {
            int len = lenRes.ToInt32();
            if (len > 0 && len < 16_384)
            {
                var buf = new StringBuilder(len + 2);
                if (SendMessageTimeoutText(hwnd, WmGetText, new IntPtr(buf.Capacity), buf, SmtoAbortIfHung, TimeoutMs, out _) != IntPtr.Zero)
                {
                    return buf.ToString();
                }
            }
        }
        var fallback = new StringBuilder(512);
        _ = GetWindowText(hwnd, fallback, fallback.Capacity);
        return fallback.ToString();
    }

    /// <summary>
    /// Queries the per-monitor DPI for a window handle, falling back to system DPI or 96.
    /// </summary>
    internal static int QueryWindowDpi(IntPtr hwnd)
    {
        SolidWorksDriver.EnsurePerMonitorDpiAware();
        try
        {
            uint dpi = GetDpiForWindow(hwnd);
            if (dpi > 0) return (int)dpi;
        }
        catch (EntryPointNotFoundException) { }
        catch (DllNotFoundException) { }

        try
        {
            uint sysDpi = GetDpiForSystem();
            if (sysDpi > 0) return (int)sysDpi;
        }
        catch (EntryPointNotFoundException) { }
        catch (DllNotFoundException) { }

        return 96;
    }

    /// <summary>
    /// Queries physical screen window rect, client rect, client-to-window offset, client screen origin, and DPI.
    /// All rect arrays use [x, y, width, height].
    /// </summary>
    internal static bool TryGetWindowBounds(
        IntPtr hwnd,
        out int[] windowRect,
        out int[] clientRect,
        out int[] clientOffsetXy,
        out int[] clientScreenOrigin,
        out int dpi,
        out double dpiScale)
    {
        SolidWorksDriver.EnsurePerMonitorDpiAware();
        dpi = QueryWindowDpi(hwnd);
        dpiScale = Math.Round(dpi / 96.0, 4);

        windowRect = Array.Empty<int>();
        clientRect = Array.Empty<int>();
        clientOffsetXy = new[] { 0, 0 };
        clientScreenOrigin = new[] { 0, 0 };

        bool gotWindow = GetWindowRect(hwnd, out RECT wr);
        if (gotWindow)
        {
            windowRect = new[] { wr.Left, wr.Top, Math.Max(0, wr.Right - wr.Left), Math.Max(0, wr.Bottom - wr.Top) };
        }

        bool gotClient = GetClientRect(hwnd, out RECT cr);
        if (gotClient)
        {
            clientRect = new[] { 0, 0, Math.Max(0, cr.Right - cr.Left), Math.Max(0, cr.Bottom - cr.Top) };
        }

        var origin = new POINT { X = 0, Y = 0 };
        bool gotOrigin = ClientToScreen(hwnd, ref origin);
        if (gotOrigin)
        {
            clientScreenOrigin = new[] { origin.X, origin.Y };
            if (gotWindow)
            {
                clientOffsetXy = new[] { origin.X - wr.Left, origin.Y - wr.Top };
            }
        }
        else if (gotWindow)
        {
            clientScreenOrigin = new[] { wr.Left, wr.Top };
        }

        return gotWindow && gotClient && gotOrigin;
    }

    /// <summary>
    /// Captures a Win32 window crop to a 24-bit uncompressed BMP without System.Drawing dependencies.
    /// </summary>
    internal static bool TryCaptureWindowBmp(IntPtr hwnd, string outputPath)
    {
        SolidWorksDriver.EnsurePerMonitorDpiAware();
        IntPtr hdcWindow = IntPtr.Zero;
        IntPtr hdcMem = IntPtr.Zero;
        IntPtr hBitmap = IntPtr.Zero;
        IntPtr hOld = IntPtr.Zero;
        try
        {
            if (!GetWindowRect(hwnd, out RECT rect)) return false;
            int width = rect.Right - rect.Left;
            int height = rect.Bottom - rect.Top;
            if (width <= 1 || height <= 1 || width > 8192 || height > 8192) return false;
            if ((long)width * height > 36_000_000L) return false;

            int dpi = QueryWindowDpi(hwnd);
            int pixelsPerMeter = (int)Math.Round(dpi / 0.0254);

            hdcWindow = GetDC(IntPtr.Zero);
            if (hdcWindow == IntPtr.Zero) return false;
            hdcMem = CreateCompatibleDC(hdcWindow);
            if (hdcMem == IntPtr.Zero) return false;

            int stride = ((width * 3) + 3) & ~3;
            long imageSizeLong = (long)stride * height;
            if (imageSizeLong <= 0 || imageSizeLong > int.MaxValue) return false;
            int imageSize = (int)imageSizeLong;
            var bi = new BITMAPINFO
            {
                bmiHeader = new BITMAPINFOHEADER
                {
                    biSize = (uint)Marshal.SizeOf<BITMAPINFOHEADER>(),
                    biWidth = width,
                    biHeight = height, // bottom-up DIB
                    biPlanes = 1,
                    biBitCount = 24,
                    biCompression = 0, // BI_RGB
                    biSizeImage = (uint)imageSize,
                    biXPelsPerMeter = pixelsPerMeter,
                    biYPelsPerMeter = pixelsPerMeter,
                }
            };

            hBitmap = CreateDIBSection(hdcMem, ref bi, 0, out IntPtr pBits, IntPtr.Zero, 0);
            if (hBitmap == IntPtr.Zero || pBits == IntPtr.Zero) return false;
            hOld = SelectObject(hdcMem, hBitmap);

            byte[] pixels = new byte[imageSize];
            bool ok = PrintWindow(hwnd, hdcMem, PwRenderFullContent);
            if (ok)
            {
                GdiFlush();
                Marshal.Copy(pBits, pixels, 0, imageSize);
                if (IsEffectivelyAllBlack(pixels, width, height, stride))
                {
                    // SW 2026 hardware-accelerated windows can return an all-black PrintWindow buffer;
                    // fall back to desktop screen DC BitBlt using physical window rect coordinates.
                    ok = BitBlt(hdcMem, 0, 0, width, height, hdcWindow, rect.Left, rect.Top, 0x00CC0020 /* SRCCOPY */);
                    if (ok)
                    {
                        GdiFlush();
                        Marshal.Copy(pBits, pixels, 0, imageSize);
                    }
                }
            }
            else
            {
                ok = BitBlt(hdcMem, 0, 0, width, height, hdcWindow, rect.Left, rect.Top, 0x00CC0020 /* SRCCOPY */);
                if (ok)
                {
                    GdiFlush();
                    Marshal.Copy(pBits, pixels, 0, imageSize);
                }
            }
            if (!ok) return false;

            using var fs = new FileStream(outputPath, FileMode.Create, FileAccess.Write, FileShare.None);
            using var bw = new BinaryWriter(fs);
            bw.Write((byte)'B');
            bw.Write((byte)'M');
            bw.Write(54 + imageSize);
            bw.Write(0);
            bw.Write(54);
            bw.Write(40);
            bw.Write(width);
            bw.Write(height);
            bw.Write((ushort)1);
            bw.Write((ushort)24);
            bw.Write(0);
            bw.Write(imageSize);
            bw.Write(pixelsPerMeter);
            bw.Write(pixelsPerMeter);
            bw.Write(0);
            bw.Write(0);
            bw.Write(pixels);
            return true;
        }
        catch
        {
            return false;
        }
        finally
        {
            if (hOld != IntPtr.Zero && hdcMem != IntPtr.Zero) SelectObject(hdcMem, hOld);
            if (hBitmap != IntPtr.Zero) DeleteObject(hBitmap);
            if (hdcMem != IntPtr.Zero) DeleteDC(hdcMem);
            if (hdcWindow != IntPtr.Zero) ReleaseDC(IntPtr.Zero, hdcWindow);
        }
    }

    private static bool IsEffectivelyAllBlack(byte[] pixels, int width, int height, int stride, byte threshold = 8)
    {
        int stepX = Math.Max(1, width / 40);
        int stepY = Math.Max(1, height / 40);
        for (int y = 0; y < height; y += stepY)
        {
            int rowOffset = y * stride;
            for (int x = 0; x < width; x += stepX)
            {
                int idx = rowOffset + (x * 3);
                if (idx + 2 >= pixels.Length) continue;
                if (pixels[idx] >= threshold || pixels[idx + 1] >= threshold || pixels[idx + 2] >= threshold)
                    return false;
            }
        }
        return true;
    }

    private delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);

    [StructLayout(LayoutKind.Sequential)]
    private struct MEMORYSTATUSEX
    {
        public uint dwLength;
        public uint dwMemoryLoad;
        public ulong ullTotalPhys;
        public ulong ullAvailPhys;
        public ulong ullTotalPageFile;
        public ulong ullAvailPageFile;
        public ulong ullTotalVirtual;
        public ulong ullAvailVirtual;
        public ulong ullAvailExtendedVirtual;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct RECT
    {
        public int Left;
        public int Top;
        public int Right;
        public int Bottom;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct POINT
    {
        public int X;
        public int Y;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct BITMAPINFOHEADER
    {
        public uint biSize;
        public int biWidth;
        public int biHeight;
        public ushort biPlanes;
        public ushort biBitCount;
        public uint biCompression;
        public uint biSizeImage;
        public int biXPelsPerMeter;
        public int biYPelsPerMeter;
        public uint biClrUsed;
        public uint biClrImportant;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct BITMAPINFO
    {
        public BITMAPINFOHEADER bmiHeader;
        public uint bmiColors;
    }

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool GlobalMemoryStatusEx(ref MEMORYSTATUSEX lpBuffer);

    [DllImport("user32.dll")]
    private static extern bool EnumWindows(EnumWindowsProc lpEnumFunc, IntPtr lParam);

    [DllImport("user32.dll")]
    private static extern bool EnumChildWindows(IntPtr hWndParent, EnumWindowsProc lpEnumFunc, IntPtr lParam);

    [DllImport("user32.dll")]
    private static extern bool IsWindow(IntPtr hWnd);

    [DllImport("user32.dll")]
    private static extern bool IsWindowVisible(IntPtr hWnd);

    [DllImport("user32.dll")]
    private static extern bool IsWindowEnabled(IntPtr hWnd);

    [DllImport("user32.dll")]
    private static extern bool IsHungAppWindow(IntPtr hWnd);

    [DllImport("user32.dll")]
    private static extern IntPtr GetWindow(IntPtr hWnd, uint uCmd);

    [DllImport("user32.dll")]
    private static extern int GetWindowLong(IntPtr hWnd, int nIndex);

    [DllImport("user32.dll")]
    private static extern bool GetWindowRect(IntPtr hWnd, out RECT lpRect);

    [DllImport("user32.dll")]
    private static extern bool GetClientRect(IntPtr hWnd, out RECT lpRect);

    [DllImport("user32.dll")]
    private static extern bool ClientToScreen(IntPtr hWnd, ref POINT lpPoint);

    [DllImport("user32.dll")]
    private static extern uint GetDpiForWindow(IntPtr hwnd);

    [DllImport("user32.dll")]
    private static extern uint GetDpiForSystem();

    [DllImport("user32.dll")]
    private static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint lpdwProcessId);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern int GetClassName(IntPtr hWnd, StringBuilder lpClassName, int nMaxCount);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern int GetWindowText(IntPtr hWnd, StringBuilder lpString, int nMaxCount);

    [DllImport("user32.dll")]
    private static extern bool PostMessage(IntPtr hWnd, uint msg, IntPtr wParam, IntPtr lParam);

    [DllImport("user32.dll", EntryPoint = "SendMessageTimeoutW", CharSet = CharSet.Unicode)]
    private static extern IntPtr SendMessageTimeout(IntPtr hWnd, uint msg, IntPtr wParam, IntPtr lParam, uint fuFlags, uint uTimeout, out IntPtr lpdwResult);

    [DllImport("user32.dll", EntryPoint = "SendMessageTimeoutW", CharSet = CharSet.Unicode)]
    private static extern IntPtr SendMessageTimeoutText(IntPtr hWnd, uint msg, IntPtr wParam, StringBuilder lParam, uint fuFlags, uint uTimeout, out IntPtr lpdwResult);

    [DllImport("user32.dll")]
    private static extern bool PrintWindow(IntPtr hwnd, IntPtr hdcBlt, uint nFlags);

    [DllImport("user32.dll")]
    private static extern IntPtr GetDC(IntPtr hWnd);

    [DllImport("user32.dll")]
    private static extern int ReleaseDC(IntPtr hWnd, IntPtr hDC);

    [DllImport("gdi32.dll")]
    private static extern IntPtr CreateCompatibleDC(IntPtr hDC);

    [DllImport("gdi32.dll")]
    private static extern bool DeleteDC(IntPtr hDC);

    [DllImport("gdi32.dll")]
    private static extern IntPtr SelectObject(IntPtr hDC, IntPtr hObject);

    [DllImport("gdi32.dll")]
    private static extern bool DeleteObject(IntPtr hObject);

    [DllImport("gdi32.dll")]
    private static extern IntPtr CreateDIBSection(IntPtr hdc, ref BITMAPINFO pbmi, uint usage, out IntPtr ppvBits, IntPtr hSection, uint offset);

    [DllImport("gdi32.dll")]
    private static extern bool BitBlt(IntPtr hdcDest, int xDest, int yDest, int width, int height, IntPtr hdcSrc, int xSrc, int ySrc, uint rop);

    [DllImport("gdi32.dll")]
    private static extern bool GdiFlush();
}
