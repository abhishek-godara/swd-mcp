namespace SwdMcp.Launcher;

internal static class CliLocator
{
    public const string InstallPs1Url =
        "https://raw.githubusercontent.com/abhishek-godara/swd-mcp/main/install.ps1";

    public static string? FindSwdMcpExe(string? customOverride = null)
    {
        if (!string.IsNullOrWhiteSpace(customOverride) && File.Exists(customOverride))
        {
            return Path.GetFullPath(customOverride);
        }

        var localAppData = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        var userProfile = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);

        var candidates = new List<string>();

        // Walk up from executable folder to discover a local checkout's .venv
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        for (var i = 0; i < 6 && dir is not null; i++)
        {
            candidates.Add(Path.Combine(dir.FullName, ".venv", "Scripts", "swd-mcp.exe"));
            dir = dir.Parent;
        }

        candidates.Add(Path.Combine(localAppData, "swd-mcp", ".venv", "Scripts", "swd-mcp.exe"));
        candidates.Add(Path.Combine(userProfile, ".local", "bin", "swd-mcp.exe"));

        foreach (var path in candidates)
        {
            if (File.Exists(path))
            {
                return Path.GetFullPath(path);
            }
        }

        var pathEnv = Environment.GetEnvironmentVariable("PATH") ?? string.Empty;
        foreach (var segment in pathEnv.Split(Path.PathSeparator, StringSplitOptions.RemoveEmptyEntries))
        {
            try
            {
                var candidate = Path.Combine(segment.Trim().Trim('"'), "swd-mcp.exe");
                if (File.Exists(candidate))
                {
                    return Path.GetFullPath(candidate);
                }
            }
            catch
            {
                // Ignore malformed PATH entries.
            }
        }

        return null;
    }

    public static bool IsValidRelayUrl(string url, out string normalized, out string error)
    {
        normalized = url.Trim().TrimEnd('/');
        if (!Uri.TryCreate(normalized, UriKind.Absolute, out var uri))
        {
            error = "Enter a valid https:// relay URL.";
            return false;
        }
        var isHttps = uri.Scheme.Equals("https", StringComparison.OrdinalIgnoreCase);
        var isLocalHttp =
            uri.Scheme.Equals("http", StringComparison.OrdinalIgnoreCase) &&
            (uri.Host.Equals("127.0.0.1", StringComparison.OrdinalIgnoreCase) ||
             uri.Host.Equals("localhost", StringComparison.OrdinalIgnoreCase));

        if (!isHttps && !isLocalHttp)
        {
            error = "Relay URL must start with https:// (http:// is allowed only for localhost testing).";
            return false;
        }
        error = string.Empty;
        return true;
    }
}
