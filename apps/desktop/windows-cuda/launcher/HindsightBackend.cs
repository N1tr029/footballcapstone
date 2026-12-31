// Hindsight SpeedLab local service wrapper for the 64-bit Windows Unity player.
// Built with the .NET Framework 4.x compiler. No machine-wide installation.
using System;
using System.IO;
using System.Text;
using System.Diagnostics;
using System.ComponentModel;
using System.Collections.Generic;
using System.Runtime.InteropServices;

internal static class LocalBackend
{
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern IntPtr CreateJobObject(IntPtr attributes, string name);
    [DllImport("kernel32.dll", SetLastError = true)]
    static extern bool SetInformationJobObject(IntPtr job, int infoClass, IntPtr data, uint size);
    [DllImport("kernel32.dll", SetLastError = true)]
    static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);

    // Include the launcher itself before starting Python, so the venv redirector
    // and its children cannot race process assignment. The non-inheritable handle
    // is kept for the launcher lifetime and closes automatically at process exit.
    static void OwnChildren()
    {
        IntPtr job = CreateJobObject(IntPtr.Zero, null);
        if (job == IntPtr.Zero) throw new Win32Exception();
        // x64 JOBOBJECT_EXTENDED_LIMIT_INFORMATION. LimitFlags at offset 16.
        byte[] limits = new byte[144];
        BitConverter.GetBytes((uint)0x2000).CopyTo(limits, 16); // KILL_ON_JOB_CLOSE
        IntPtr ptr = Marshal.AllocHGlobal(limits.Length);
        try
        {
            Marshal.Copy(limits, 0, ptr, limits.Length);
            if (!SetInformationJobObject(job, 9, ptr, (uint)limits.Length) ||
                !AssignProcessToJobObject(job, Process.GetCurrentProcess().Handle))
                throw new Win32Exception();
        }
        finally { Marshal.FreeHGlobal(ptr); }
    }

    static string Quote(string value)
    {
        var text = new StringBuilder("\"");
        int slashes = 0;
        foreach (char ch in value)
        {
            if (ch == '\\') { slashes++; continue; }
            if (ch == '"') text.Append('\\', slashes * 2 + 1);
            else text.Append('\\', slashes);
            text.Append(ch);
            slashes = 0;
        }
        return text.Append('\\', slashes * 2).Append('"').ToString();
    }

    static string Normalize(string path)
    {
        return Path.GetFullPath(path).TrimEnd('\\', '/');
    }

    static string LabRoot(string start)
    {
        for (var dir = new DirectoryInfo(start); dir != null; dir = dir.Parent)
            if (File.Exists(Path.Combine(dir.FullName, @"cuda\venv\Scripts\python.exe")) &&
                File.Exists(Path.Combine(dir.FullName, @"source\apps\desktop\backend.py")))
                return dir.FullName;
        throw new DirectoryNotFoundException("Expected cuda\\venv and source\\apps\\desktop beneath the same lab root.");
    }

    static string Remap(string option, string value, string library)
    {
        string persistent = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),
                                         @"AppData\LocalLow\Hindsight\Hindsight");
        string target = Normalize(value);
        if (option == "--data-dir" && String.Equals(target, Normalize(persistent), StringComparison.OrdinalIgnoreCase))
            return library;
        if (option == "--log-file" && String.Equals(target, Normalize(Path.Combine(persistent, "backend.log")),
                                                   StringComparison.OrdinalIgnoreCase))
            return Path.Combine(library, "backend.log");
        return value;
    }


    // Pin the installed executable after checking the Ollama Inc. signature.
    const string OllamaHash = "7D8D05B2DAD1811FE0B4A7A5B9372E78F8775E74233D99C635EBD0586BBA625E";

    sealed class Blob
    {
        public string mediaType { get; set; }
        public string digest { get; set; }
        public long size { get; set; }
        public bool Present(string models)
        {
            if (size <= 0 || digest == null ||
                !System.Text.RegularExpressions.Regex.IsMatch(digest, @"\Asha256:[a-f0-9]{64}\z")) return false;
            var file=new FileInfo(Path.Combine(models,"blobs",digest.Replace(':','-')));
            return file.Exists && file.Length==size;
        }
    }
    sealed class Manifest
    {
        public Blob config { get; set; }
        public Blob[] layers { get; set; }
    }

    static bool ModelInstalled(string models)
    {
        var file=new FileInfo(Path.Combine(models,@"manifests\registry.ollama.ai\library\qwen3.5\9b"));
        if (!file.Exists || file.Length > 1048576) return false;
        var parser = new System.Web.Script.Serialization.JavaScriptSerializer();
        var model = parser.Deserialize<Manifest>(File.ReadAllText(file.FullName));
        if (model==null || model.config==null || !model.config.Present(models) || model.layers==null) return false;
        bool weights=false, projector=false;
        foreach(var item in model.layers)
        {
            if (item==null || !item.Present(models)) return false;
            if (item.mediaType=="application/vnd.ollama.image.model") weights=true;
            if (item.mediaType=="application/vnd.ollama.image.projector") projector=true;
        }
        return weights && projector;
    }

    static bool Verified(string file, string expected)
    {
        if (!File.Exists(file)) return false;
        using (var stream = File.OpenRead(file))
        using (var sha = System.Security.Cryptography.SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(stream)).Replace("-","") == expected;
    }

    // Accept only the normal Unity launch with the original data and log paths.
    // Help, preflight, unknown options and custom data folders never qualify.
    static bool DefaultLaunch(string[] args)
    {
        string persistent = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),
                                         @"AppData\LocalLow\Hindsight\Hindsight");
        bool data=false, log=false, port=false;
        for (int i=0; i<args.Length; i++)
        {
            string arg=args[i];
            int eq=arg.IndexOf('=');
            string option=eq<0 ? arg : arg.Substring(0,eq);
            if (eq<0 && i+1>=args.Length) return false;
            string value=eq<0 ? args[++i] : arg.Substring(eq+1);
            if (option=="--data-dir" && !data)
            {
                if (!String.Equals(Normalize(value), Normalize(persistent), StringComparison.OrdinalIgnoreCase)) return false;
                data=true;
            }
            else if (option=="--log-file" && !log)
            {
                if (!String.Equals(Normalize(value), Normalize(Path.Combine(persistent,"backend.log")), StringComparison.OrdinalIgnoreCase)) return false;
                log=true;
            }
            else if (option=="--port" && !port)
            {
                int number;
                if (!Int32.TryParse(value,out number) || number<1 || number>65535 || number==11434) return false;
                port=true;
            }
            else return false;
        }
        return data && log && port;
    }

    static void StartLocalVision(string lab)
    {
        try
        {
            var ip=System.Net.NetworkInformation.IPGlobalProperties.GetIPGlobalProperties();
            foreach (var listener in ip.GetActiveTcpListeners())
                if (listener.Port==11434) return;
            var home=Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            var root=Path.Combine(home, @"Hindsight\vision-9b");
            if (!String.Equals(Normalize(Path.Combine(lab,@"..\vision-9b")), Normalize(root), StringComparison.OrdinalIgnoreCase)) return;
            string binary=Path.Combine(root,@"runtime\ollama.exe");
            string models=Path.Combine(root,"models");
            if (!Verified(binary,OllamaHash) || !ModelInstalled(models)) return;
            var vision=new ProcessStartInfo(binary,"serve");
            vision.WorkingDirectory=root;
            vision.UseShellExecute=false;
            vision.CreateNoWindow=true;
            vision.WindowStyle=ProcessWindowStyle.Hidden;
            var env=vision.EnvironmentVariables;
            env["OLLAMA_MODELS"]=models;
            env["OLLAMA_HOST"]="127.0.0.1:11434";
            env["OLLAMA_NO_CLOUD"]="1";
            env["OLLAMA_NUM_PARALLEL"]="1";
            env["OLLAMA_MAX_LOADED_MODELS"]="1";
            env["USERPROFILE"]=env["HOME"]=Path.Combine(root,"profile");
            env["LOCALAPPDATA"]=Path.Combine(root,@"profile\AppData\Local");
            env["APPDATA"]=Path.Combine(root,@"profile\AppData\Roaming");
            foreach(string folder in new[]{env["USERPROFILE"],env["LOCALAPPDATA"],env["APPDATA"]})
                Directory.CreateDirectory(folder);

            // Leave a listener that started during validation untouched.
            foreach (var listener in ip.GetActiveTcpListeners())
                if (listener.Port==11434) return;
            using (var started=Process.Start(vision)) { }
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine("Optional local vision startup skipped: "+ex.Message);
        }
    }

    static int Run(string[] args)
    {
        string folder = AppDomain.CurrentDomain.BaseDirectory;
        string lab = LabRoot(folder);
        string root = Path.Combine(lab, "source");
        string cuda = Path.Combine(lab, "cuda");
        string scripts = Path.Combine(cuda, @"venv\Scripts");
        string player = Path.Combine(folder, "_internal");
        string library = Path.Combine(lab, "Library");
        var options = new List<string>();
        options.Add(Quote(Path.Combine(root, @"apps\desktop\backend.py")));
        bool check = false;
        for (int i=0; i<args.Length; i++)
        {
            string arg = args[i];
            if (arg == "--launcher-check") { check = true; continue; }
            int split = arg.IndexOf('=');
            string option = split < 0 ? arg : arg.Substring(0, split);
            if (option == "--data-dir" || option == "--log-file")
            {
                if (split < 0 && i+1 == args.Length) throw new ArgumentException("Missing path for " + option);
                string value = split < 0 ? args[++i] : arg.Substring(split+1);
                arg = option + "=" + Remap(option, value, library);
            }
            options.Add(Quote(arg));
        }
        var info = new ProcessStartInfo(Path.Combine(scripts, "python.exe"), string.Join(" ",options));
        // Retain the caller's working directory for explicitly relative paths.
        info.UseShellExecute = false;
        info.CreateNoWindow = true;
        info.RedirectStandardOutput = true;
        info.RedirectStandardError = true;
        var env = info.EnvironmentVariables;
        env.Remove("PYTHONHOME");
        env["PYTHONPATH"] = String.Join(";",Path.Combine(root,@"apps\api"),Path.Combine(root,@"packages\tracking"),
                                       Path.Combine(root,@"packages\counterfactual"));
        env["PYTHONNOUSERSITE"] = "1";
        env["PYTHONDONTWRITEBYTECODE"] = "1";
        env["PYTHONPYCACHEPREFIX"] = Path.Combine(cuda,"bytecode");
        env["PYTHONUNBUFFERED"] = "1";
        env["PYTHONUTF8"] = "1";
        env["VIRTUAL_ENV"] = Path.Combine(cuda,"venv");
        env["HINDSIGHT_DESKTOP"] = "1";
        env["HINDSIGHT_CUDA"] = "1";
        env["HINDSIGHT_JERSEY_OCR"] = Path.Combine(player, "jersey-ocr.exe");
        env["HINDSIGHT_FFMPEG_EXE"] = Path.Combine(player, "ffmpeg.exe");
        env["PATH"] = scripts + ";" + player + ";" + env["PATH"];
        env["YOLO_OFFLINE"] = "true";
        env["YOLO_AUTOINSTALL"] = "false";
        env["ULTRALYTICS_OFFLINE"] = "true";
        env["YOLO_CONFIG_DIR"] = Path.Combine(cuda, "ultralytics");
        env["TORCH_HOME"] = Path.Combine(cuda, "torch");
        env["TORCHINDUCTOR_CACHE_DIR"] = Path.Combine(cuda, "torch-cache");
        env["MPLCONFIGDIR"] = Path.Combine(cuda, "mpl");
        env["XDG_CACHE_HOME"] = Path.Combine(cuda, "cache");
        env["CUDA_CACHE_PATH"] = Path.Combine(cuda, "cudacache");
        env["NUMBA_CACHE_DIR"] = Path.Combine(cuda, "numba-cache");
        env["TEMP"] = env["TMP"] = Path.Combine(cuda, "tmp");
        if (check)
        {
            Console.WriteLine(Quote(info.FileName)+" "+info.Arguments);
            Console.WriteLine("Helper folder " + player);
            Console.WriteLine("CUDA " + env["HINDSIGHT_CUDA"]);
            Console.WriteLine("Bytecode " + env["PYTHONPYCACHEPREFIX"]);
            Console.WriteLine("Vision disabled for launcher checks.");
            return 0;
        }
        Directory.CreateDirectory(env["TEMP"]);
        OwnChildren();
        if (DefaultLaunch(args)) StartLocalVision(lab);
        using (var child = new Process())
        {
            child.StartInfo = info;
            child.OutputDataReceived += (sender,e) => { if (e.Data != null) Console.Out.WriteLine(e.Data); };
            child.ErrorDataReceived += (sender,e) => { if (e.Data != null) Console.Error.WriteLine(e.Data); };
            child.Start();
            child.BeginOutputReadLine();
            child.BeginErrorReadLine();
            child.WaitForExit();
            return child.ExitCode;
        }
    }

    public static int Main(string[] args)
    {
        try { return Run(args); }
        catch (Exception ex) { Console.Error.WriteLine("Hindsight launcher: " + ex.Message); return 1; }
    }
}
