using System.Runtime.InteropServices;

namespace SwCadAi.DotNetBridge;

/// <summary>
/// COM STA IOleMessageFilter preventing RPC_E_CALL_REJECTED failures during SolidWorks rebuilds.
/// </summary>
public sealed class StaMessageFilter : IOleMessageFilter, IDisposable
{
    private const int ServerCallIsHandled = 0;
    private const int ServerCallRetryLater = 2;
    private const int PendingMsgWaitDefProcess = 2;

    private IOleMessageFilter? _previousFilter;
    private bool _registered;

    public void Register()
    {
        if (_registered)
        {
            return;
        }
        int hr = CoRegisterMessageFilter(this, out IOleMessageFilter? oldFilter);
        if (hr == 0)
        {
            _previousFilter = oldFilter;
            _registered = true;
        }
    }

    public void Revoke()
    {
        if (!_registered)
        {
            return;
        }
        CoRegisterMessageFilter(_previousFilter, out _);
        _previousFilter = null;
        _registered = false;
    }

    public void Dispose() => Revoke();

    int IOleMessageFilter.HandleInComingCall(int dwCallType, IntPtr hTaskCaller, int dwTickCount, IntPtr lpInterfaceInfo)
        => ServerCallIsHandled;

    int IOleMessageFilter.RetryRejectedCall(IntPtr hTaskCallee, int dwTickCount, int dwRejectType)
    {
        if (dwRejectType == ServerCallRetryLater)
        {
            // Retry after 150 ms up to 15 seconds total
            return dwTickCount < 15_000 ? 150 : -1;
        }
        return -1;
    }

    int IOleMessageFilter.MessagePending(IntPtr hTaskCallee, int dwTickCount, int dwPendingType)
        => PendingMsgWaitDefProcess;

    [DllImport("ole32.dll")]
    private static extern int CoRegisterMessageFilter(
        IOleMessageFilter? newFilter,
        out IOleMessageFilter? oldFilter);
}

[ComImport]
[Guid("00000016-0000-0000-C000-000000000046")]
[InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
internal interface IOleMessageFilter
{
    [PreserveSig]
    int HandleInComingCall(int dwCallType, IntPtr hTaskCaller, int dwTickCount, IntPtr lpInterfaceInfo);

    [PreserveSig]
    int RetryRejectedCall(IntPtr hTaskCallee, int dwTickCount, int dwRejectType);

    [PreserveSig]
    int MessagePending(IntPtr hTaskCallee, int dwTickCount, int dwPendingType);
}
