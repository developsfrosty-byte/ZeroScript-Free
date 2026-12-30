// SPDX-License-Identifier: GPL-3.0-or-later
// ZeroScript Native Windows Launcher v3.0.0
using System;
using System.Diagnostics;
using System.IO;
using System.Net.Sockets;
using System.Runtime.InteropServices;
using System.Text;

class Program {
    const int APP_PORT = 17614;
    const int STD_OUTPUT_HANDLE = -11;

    [DllImport("kernel32.dll", SetLastError = true)]
    static extern IntPtr GetStdHandle(int nStdHandle);

    [DllImport("kernel32.dll", SetLastError = true)]
    static extern bool WriteFile(IntPtr hFile, byte[] lpBuffer, uint nNumberOfBytesToWrite, out uint lpNumberOfBytesWritten, IntPtr lpOverlapped);

    static void WriteCheck(string msg) {
        try {
            byte[] bytes = Encoding.UTF8.GetBytes(msg + "\n");
            IntPtr h = GetStdHandle(STD_OUTPUT_HANDLE);
            if (h != IntPtr.Zero && h != new IntPtr(-1)) {
                uint written;
                WriteFile(h, bytes, (uint)bytes.Length, out written, IntPtr.Zero);
            }
        } catch { }
    }

    static bool IsServerAlive() {
        try {
            using (var client = new TcpClient()) {
                var ar = client.BeginConnect("127.0.0.1", APP_PORT, null, null);
                if (!ar.AsyncWaitHandle.WaitOne(450)) return false;
                client.EndConnect(ar);
                client.ReceiveTimeout = 800;
                client.SendTimeout = 800;
                var stream = client.GetStream();
                byte[] req = Encoding.ASCII.GetBytes("GET /api/status HTTP/1.1\r\nHost: 127.0.0.1:" + APP_PORT + "\r\nConnection: close\r\n\r\n");
                stream.Write(req, 0, req.Length);
                byte[] buf = new byte[512];
                int n = stream.Read(buf, 0, buf.Length);
                if (n <= 0) return false;
                string txt = Encoding.UTF8.GetString(buf, 0, n);
                return txt.Contains("200") && txt.Contains("bridge");
            }
        } catch {
            return false;
        }
    }

    static void SendOpenWindow() {
        try {
            using (var client = new TcpClient()) {
                var ar = client.BeginConnect("127.0.0.1", APP_PORT, null, null);
                if (!ar.AsyncWaitHandle.WaitOne(500)) return;
                client.EndConnect(ar);
                var stream = client.GetStream();
                byte[] req = Encoding.ASCII.GetBytes("POST /api/window/open HTTP/1.1\r\nHost: 127.0.0.1:" + APP_PORT + "\r\nContent-Type: application/json\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}");
                stream.Write(req, 0, req.Length);
            }
        } catch { }
    }

    static string FindPython() {
        string[] candidates = new string[] { "pythonw.exe", "python.exe", "py.exe" };
        string pathEnv = Environment.GetEnvironmentVariable("PATH") ?? "";
        string[] dirs = pathEnv.Split(';');
        foreach (string c in candidates) {
            foreach (string d in dirs) {
                try {
                    string full = Path.Combine(d.Trim(), c);
                    if (File.Exists(full)) return full;
                } catch { }
            }
        }
        return "pythonw.exe";
    }

    [STAThread]
    static int Main(string[] args) {
        foreach (string a in args) {
            if (a == "--check") {
                WriteCheck("ZeroScript Native Launcher v3.0.0 OK");
                return 0;
            }
        }

        string exeDir = AppDomain.CurrentDomain.BaseDirectory;
        if (IsServerAlive()) {
            SendOpenWindow();
            return 0;
        }

        string appPy = Path.Combine(exeDir, "app.py");
        if (!File.Exists(appPy)) {
            return 1;
        }

        try {
            var psi = new ProcessStartInfo();
            psi.FileName = FindPython();
            psi.Arguments = "\"" + appPy + "\"";
            psi.WorkingDirectory = exeDir;
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            Process.Start(psi);
        } catch {
            return 1;
        }
        return 0;
    }
}

