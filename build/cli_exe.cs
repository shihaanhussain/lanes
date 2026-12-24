// lanes.exe: the "lanes" command. It hands its arguments, untouched, to Lanes' own Python and returns its exit code.
// lanes.txt beside it says where Python, cli.py and Lanes' folder are. Built by make_bundle.py with Windows' C# compiler.
using System;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Reflection;

[assembly: AssemblyTitle("Lanes command line")]
[assembly: AssemblyProduct("Lanes")]
[assembly: AssemblyVersion("@VERSION@.0")]
[assembly: AssemblyFileVersion("@VERSION@.0")]

static class Cli
{
    static string Tail(string line)  // everything after the program's own name, exactly as typed
    {
        int i = 0;
        bool quoted = false;
        for (; i < line.Length; i++)
        {
            if (line[i] == '"') quoted = !quoted;
            else if (!quoted && (line[i] == ' ' || line[i] == '\t')) break;
        }
        return line.Substring(i);
    }

    static int Main()
    {
        try
        {
            string[] at = File.ReadAllLines(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "lanes.txt"));
            ProcessStartInfo s = new ProcessStartInfo(at[0], "-B -s -E \"" + at[1] + "\"" + Tail(Environment.CommandLine));
            s.UseShellExecute = false;
            s.EnvironmentVariables["LANES_HOME"] = at[2];
            Console.CancelKeyPress += delegate(object o, ConsoleCancelEventArgs e) { e.Cancel = true; };  // Python ends itself
            using (Process p = Process.Start(s)) { p.WaitForExit(); return p.ExitCode; }
        }
        catch (Exception e)
        {
            if (!(e is IOException || e is Win32Exception || e is IndexOutOfRangeException || e is UnauthorizedAccessException)) throw;
            Console.Error.WriteLine("Lanes isn't complete. Turn its command line off and on again in Lanes' Settings.");
            return 3;
        }
    }
}
