using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using Microsoft.Win32;

namespace SwdMcp.Launcher;

internal sealed class LauncherSettings
{
    public const string DefaultRelayUrl = "https://swd-mcp.abhishek-godara.workers.dev";
    private const string RunKeyPath = @"Software\Microsoft\Windows\CurrentVersion\Run";
    private const string RunValueName = "SwdMcpLauncher";
    private static readonly byte[] Entropy = Encoding.UTF8.GetBytes("swd-mcp-launcher-dpapi-v1");

    public string RelayUrl { get; set; } = DefaultRelayUrl;
    public string AllowedDir { get; set; } = DefaultAllowedDir();
    public string EncryptedTokenBase64 { get; set; } = string.Empty;
    public string CustomCliPath { get; set; } = string.Empty;
    public bool MinimizeToTrayOnClose { get; set; } = true;

    public static string ConfigPath =>
        Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "swd-mcp",
            "launcher.json"
        );

    public static string DefaultAllowedDir() =>
        Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments),
            "SWD_AI_Workspace"
        );

    public string GetToken()
    {
        if (string.IsNullOrWhiteSpace(EncryptedTokenBase64))
        {
            return string.Empty;
        }
        try
        {
            var cipher = Convert.FromBase64String(EncryptedTokenBase64);
            var plain = ProtectedData.Unprotect(cipher, Entropy, DataProtectionScope.CurrentUser);
            return Encoding.UTF8.GetString(plain);
        }
        catch
        {
            return string.Empty;
        }
    }

    public void SetToken(string plainToken)
    {
        var trimmed = (plainToken ?? string.Empty).Trim();
        if (string.IsNullOrEmpty(trimmed))
        {
            EncryptedTokenBase64 = string.Empty;
            return;
        }
        var plainBytes = Encoding.UTF8.GetBytes(trimmed);
        var cipher = ProtectedData.Protect(plainBytes, Entropy, DataProtectionScope.CurrentUser);
        EncryptedTokenBase64 = Convert.ToBase64String(cipher);
    }

    public static LauncherSettings Load()
    {
        try
        {
            if (File.Exists(ConfigPath))
            {
                var json = File.ReadAllText(ConfigPath, Encoding.UTF8);
                var parsed = JsonSerializer.Deserialize<LauncherSettings>(json);
                if (parsed is not null)
                {
                    if (string.IsNullOrWhiteSpace(parsed.RelayUrl))
                        parsed.RelayUrl = DefaultRelayUrl;
                    if (string.IsNullOrWhiteSpace(parsed.AllowedDir))
                        parsed.AllowedDir = DefaultAllowedDir();
                    return parsed;
                }
            }
        }
        catch
        {
            // Fall back to safe defaults if config is corrupted or inaccessible.
        }
        return new LauncherSettings();
    }

    public void Save()
    {
        var dir = Path.GetDirectoryName(ConfigPath);
        if (!string.IsNullOrEmpty(dir))
        {
            Directory.CreateDirectory(dir);
        }
        var options = new JsonSerializerOptions { WriteIndented = true };
        var json = JsonSerializer.Serialize(this, options);
        File.WriteAllText(ConfigPath, json, Encoding.UTF8);
    }

    public static bool IsAutoStartEnabled()
    {
        try
        {
            using var key = Registry.CurrentUser.OpenSubKey(RunKeyPath, writable: false);
            return key?.GetValue(RunValueName) is string val && !string.IsNullOrWhiteSpace(val);
        }
        catch
        {
            return false;
        }
    }

    public static void SetAutoStart(bool enabled)
    {
        using var key = Registry.CurrentUser.CreateSubKey(RunKeyPath, writable: true);
        if (enabled)
        {
            var exePath = Environment.ProcessPath;
            if (!string.IsNullOrWhiteSpace(exePath))
            {
                key.SetValue(RunValueName, $"\"{exePath}\" --minimized");
            }
        }
        else
        {
            key.DeleteValue(RunValueName, throwOnMissingValue: false);
        }
    }
}
