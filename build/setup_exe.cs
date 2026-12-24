// Lanes-Setup-<version>.exe: the whole download in one file. It unpacks to a temporary folder, opens the same setup
// window as the zip (Install, Update, Repair or Uninstall, whichever fits this PC), and clears the folder afterwards.
// Built by make_bundle.py with the C# compiler that is part of Windows. "--unpack <folder>" only unpacks, for tests.
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;

[assembly: AssemblyTitle("Lanes Setup")]
[assembly: AssemblyProduct("Lanes")]
[assembly: AssemblyVersion("@VERSION@.0")]
[assembly: AssemblyFileVersion("@VERSION@.0")]

static class Setup
{
    static void Unpack(string to, Action<int> tell)
    {
        string root = Path.GetFullPath(to).TrimEnd('\\') + "\\";
        using (Stream s = Assembly.GetExecutingAssembly().GetManifestResourceStream("lanes.zip"))
        using (ZipArchive z = new ZipArchive(s, ZipArchiveMode.Read))
        {
            int n = 0;
            foreach (ZipArchiveEntry e in z.Entries)
            {
                string name = e.FullName.Replace('/', '\\');
                name = name.Substring(name.IndexOf('\\') + 1);  // without the zip's own top folder: shorter paths
                string file = Path.GetFullPath(Path.Combine(root, name));
                if (!file.StartsWith(root, StringComparison.OrdinalIgnoreCase)) throw new IOException("Damaged download.");
                Directory.CreateDirectory(Path.GetDirectoryName(file));
                if (e.Name.Length > 0) e.ExtractToFile(file, true);
                tell(++n * 100 / z.Entries.Count);
            }
        }
    }

    static void Clear(string dir)
    {
        for (int i = 0; i < 20 && Directory.Exists(dir); i++)
        {
            try { Directory.Delete(dir, true); }
            catch (IOException) { Thread.Sleep(500); }
            catch (UnauthorizedAccessException) { Thread.Sleep(500); }
        }
    }

    [STAThread]
    static int Main(string[] args)
    {
        if (args.Length == 2 && args[0] == "--unpack") { Unpack(args[1], delegate { }); return 0; }
        Application.EnableVisualStyles();
        string dir = Path.Combine(Path.GetTempPath(), "LanesSetup-" + Guid.NewGuid().ToString("N").Substring(0, 8));
        Exception bad = null;
        bool done = false;
        using (Form f = new Form())
        {
            f.AutoScaleDimensions = new SizeF(96, 96);
            f.AutoScaleMode = AutoScaleMode.Dpi;
            f.Text = "Lanes Setup";
            f.Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            f.ClientSize = new Size(380, 96);
            f.FormBorderStyle = FormBorderStyle.FixedDialog;
            f.MaximizeBox = f.MinimizeBox = false;
            f.StartPosition = FormStartPosition.CenterScreen;
            f.BackColor = Color.FromArgb(43, 79, 205); f.ForeColor = Color.White;
            f.Font = new Font("Segoe UI", 10);
            Label l = new Label { Text = "Getting Lanes Setup ready", AutoSize = true, Location = new Point(20, 18) };
            ProgressBar b = new ProgressBar { Location = new Point(22, 52), Size = new Size(336, 14) };
            f.Controls.Add(l);
            f.Controls.Add(b);
            f.FormClosing += delegate(object s, FormClosingEventArgs e) { e.Cancel = !done; };  // a few seconds, never half-way
            f.Shown += delegate
            {
                Thread t = new Thread(delegate()
                {
                    int last = -1;
                    try { Unpack(dir, delegate(int p) { if (p != last) { last = p; f.BeginInvoke((Action)delegate { b.Value = p; }); } }); }
                    catch (Exception x) { bad = x; }
                    f.BeginInvoke((Action)delegate { done = true; f.Close(); });
                });
                t.IsBackground = true;
                t.Start();
            };
            Application.Run(f);
        }
        try
        {
            if (bad != null) throw bad;
            ProcessStartInfo i = new ProcessStartInfo(Path.Combine(dir, "py\\pythonw.exe"), "-B -s \"" + Path.Combine(dir, "app\\build\\setup_window.py") + "\"");
            i.UseShellExecute = false;
            i.WorkingDirectory = Path.GetTempPath();  // not the unpacked folder: that one is cleared afterwards
            i.EnvironmentVariables.Remove("PYTHONHOME");
            i.EnvironmentVariables.Remove("PYTHONPATH");
            using (Process p = Process.Start(i)) p.WaitForExit();
            return 0;
        }
        catch (Exception x)
        {
            MessageBox.Show("Lanes Setup couldn't start. Nothing was changed.\n\n" + x.Message, "Lanes Setup", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
        finally { Clear(dir); }
    }
}
