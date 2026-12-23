// Clip Fixer.exe: starts the app without a console, shows it in a window of its own, and stops it when that window closes.
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("Clip Fixer")]
[assembly: AssemblyProduct("Clip Fixer")]
[assembly: AssemblyVersion("VERSION")]

static class Launcher
{
    static string Browser()
    {
        foreach (string exe in new[] { "msedge.exe", "chrome.exe" })
            foreach (RegistryKey root in new[] { Registry.CurrentUser, Registry.LocalMachine })
                using (RegistryKey k = root.OpenSubKey(@"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\" + exe))
                {
                    string path = k == null ? null : k.GetValue("") as string;
                    if (path != null && File.Exists(path.Trim('"'))) return path.Trim('"');
                }
        return null;
    }

    static Process Window(string url, string data)
    {
        string browser = Browser();
        if (browser == null) { Process.Start(new ProcessStartInfo(url) { UseShellExecute = true }); return null; }
        return Process.Start(new ProcessStartInfo(browser, "--app=" + url + " --user-data-dir=\"" + Path.Combine(data, "window") + "\" --no-first-run --no-default-browser-check --disable-background-mode --autoplay-policy=no-user-gesture-required --window-size=1400,900") { UseShellExecute = false });
    }

    static void Say(string text) { MessageBox.Show(text, "Clip Fixer", MessageBoxButtons.OK, MessageBoxIcon.Information); }

    [STAThread]
    static void Main()
    {
        string here = AppDomain.CurrentDomain.BaseDirectory, python = Path.Combine(here, @"runtime\python.exe"), server = Path.Combine(here, @"app\server.py");
        if (!File.Exists(python) || !File.Exists(server))
        {
            Say("Some files are missing. If you opened this inside the zip, first right-click the zip, choose Extract All, and start Clip Fixer from the new folder.");
            return;
        }
        string data = Environment.GetEnvironmentVariable("CLIP_FIXER_DATA") ?? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Clip Fixer");
        string port = Path.Combine(data, "port");
        bool first;
        using (new Mutex(true, "ClipFixer-" + data.ToLowerInvariant().Replace('\\', '/'), out first))
        {
            if (!first)   // already open: another window on the same app
            {
                if (File.Exists(port)) Window("http://127.0.0.1:" + File.ReadAllText(port), data);
                return;
            }
            Directory.CreateDirectory(data);
            File.Delete(port);
            ProcessStartInfo info = new ProcessStartInfo(python, "\"" + server + "\" --parent " + Process.GetCurrentProcess().Id) { UseShellExecute = false, CreateNoWindow = true, WorkingDirectory = here };
            info.EnvironmentVariables.Remove("PYTHONPATH");
            info.EnvironmentVariables.Remove("PYTHONHOME");
            info.EnvironmentVariables["PYTHONNOUSERSITE"] = "1";
            Process app = Process.Start(info);
            for (int i = 0; i < 900 && !File.Exists(port) && !app.HasExited; i++) Thread.Sleep(100);   // the first start is slow while Windows checks the files
            if (!File.Exists(port))
            {
                Stop(app);
                Say("Clip Fixer could not start. The reason is in this file:\n" + Path.Combine(data, "log.txt"));
                return;
            }
            Process window = Window("http://127.0.0.1:" + File.ReadAllText(port), data);
            if (window != null) { window.WaitForExit(); WaitForWindow(Path.Combine(data, @"window\lockfile")); }
            else Say("Clip Fixer is open in your browser. Press OK here when you are done, to stop it.");
            Stop(app);
            File.Delete(port);
        }
    }

    // Edge may restart itself, so its process is no proof. It holds this file for as long as a window is open.
    static void WaitForWindow(string held)
    {
        for (int gone = 0; gone < 6; gone++)
        {
            Thread.Sleep(500);
            if (!File.Exists(held)) continue;
            try { File.Delete(held); } catch (IOException) { gone = -1; } catch (UnauthorizedAccessException) { gone = -1; }
        }
    }

    static void Stop(Process app)   // with everything it started, such as a render
    {
        if (app.HasExited) return;
        using (Process kill = Process.Start(new ProcessStartInfo("taskkill", "/T /F /PID " + app.Id) { UseShellExecute = false, CreateNoWindow = true })) kill.WaitForExit();
    }
}
