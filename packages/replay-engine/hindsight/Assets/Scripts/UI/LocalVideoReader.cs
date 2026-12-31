using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Text.RegularExpressions;
using System.Threading;

namespace Hindsight.UI
{
    // A local decoder for formats that AVFoundation cannot play. Keep the
    // original on disk and stream just a few decoded pictures into memory.
    internal sealed class LocalVideoReader : IDisposable
    {
        public const int Width = 1280, Height = 720;
        readonly string exe, path;
        readonly object gate = new();
        readonly Queue<byte[]> pool = new(), ready = new();
        readonly Thread worker;
        Process process;
        int requested, next, current = -1, generation;
        bool closed;
        public float Rate { get; private set; }
        public double Length { get; private set; }
        public volatile bool Failed;

        public LocalVideoReader(string exe, string source)
        {
            this.exe = exe;
            path = Path.GetFullPath(source);
            for (int i = 0; i < 5; ++i) pool.Enqueue(new byte[Width * Height * 3]);
            worker = new Thread(Decode) { IsBackground = true, Name = "Hindsight local film" };
            worker.Start();
        }

        public bool Read(double seconds, Action<byte[], double> display)
        {
            byte[] picture = null;
            int index;
            lock (gate)
            {
                if (closed || Rate <= 0 || Length <= 0) return false;
                requested = Math.Clamp((int)Math.Round(seconds * Rate), 0, Math.Max(0,(int)Math.Round(Length * Rate)-1));
                if (requested == current) return true;
                if (requested < next || requested - next > Math.Max(8, Rate * .65))
                {
                    while (ready.Count > 0) pool.Enqueue(ready.Dequeue());
                    next = requested;
                    ++generation;
                }
                while (ready.Count > 0 && next <= requested)
                {
                    if (picture != null) pool.Enqueue(picture);
                    picture = ready.Dequeue();
                    current = next++;
                }
                index = current;
                Monitor.PulseAll(gate);
            }
            if (picture != null)
            {
                try { display(picture, index / (double)Rate); }
                finally { lock (gate) { pool.Enqueue(picture); Monitor.PulseAll(gate); } }
            }
            return index == requested;
        }

        void Header(object sender, DataReceivedEventArgs e)
        {
            string line = e.Data;
            if (line == null) return;
            lock (gate)
            {
                if (Length <= 0 && line.Contains("Duration:"))
                {
                    var m = Regex.Match(line, @"Duration: (\d+):(\d+):([\d.]+)");
                    if (m.Success) Length = int.Parse(m.Groups[1].Value)*3600d + int.Parse(m.Groups[2].Value)*60d +
                        double.Parse(m.Groups[3].Value, CultureInfo.InvariantCulture);
                }
                if (Rate <= 0 && line.Contains("Video: rawvideo"))
                {
                    var m = Regex.Match(line, @"([\d.]+) fps");
                    if (m.Success && float.TryParse(m.Groups[1].Value, NumberStyles.Float,
                        CultureInfo.InvariantCulture, out var fps) && fps > 0 && fps <= 240) Rate = fps;
                }
            }
        }

        Process Open(double seconds)
        {
            string input = path.Replace("\\","\\\\").Replace("\"","\\\"");
            var args = "-hide_banner -nostdin -nostats -loglevel info -protocol_whitelist file,pipe -threads 3 -ss " +
                seconds.ToString("F6", CultureInfo.InvariantCulture) + " -i \"" + input + "\" -map 0:v:0 -an -sn -dn " +
                "-vf scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1,vflip " +
                "-pix_fmt rgb24 -c:v rawvideo -threads:v 1 -f rawvideo pipe:1";
            var proc = new Process { StartInfo = new ProcessStartInfo(exe, args) {
                UseShellExecute = false, RedirectStandardOutput = true, RedirectStandardError = true, CreateNoWindow = true } };
            proc.ErrorDataReceived += Header;
            proc.Start();
            proc.BeginErrorReadLine();
            return proc;
        }

        void Decode()
        {
            try
            {
                while (true)
                {
                    int version;
                    double start;
                    lock (gate)
                    {
                        if (closed) return;
                        version = generation;
                        start = Rate <= 0 ? 0 : next / (double)Rate;
                    }
                    using var proc = Open(start);
                    try
                    {
                        lock (gate) process = proc;
                        var stream = proc.StandardOutput.BaseStream;
                        bool decoded = false;
                        while (true)
                        {
                            byte[] frame;
                            lock (gate)
                            {
                                while (!closed && version == generation && pool.Count == 0) Monitor.Wait(gate);
                                if (closed) return;
                                if (version != generation) break;
                                frame = pool.Dequeue();
                            }
                            int read = 0;
                            while (read < frame.Length)
                            {
                                int n = stream.Read(frame,read,frame.Length-read);
                                if (n == 0) break;
                                read += n;
                            }
                            lock (gate)
                            {
                                if (version != generation) { pool.Enqueue(frame); break; }
                                if (read == frame.Length) { ready.Enqueue(frame); decoded = true; continue; }
                                pool.Enqueue(frame);
                                if (!decoded) { Failed = true; return; }
                                // A variable-rate recording can have a short tail.
                                if (Rate > 0) Length = (next + ready.Count) / (double)Rate;
                                while (!closed && version == generation) Monitor.Wait(gate);
                                break;
                            }
                        }
                    }
                    finally
                    {
                        lock (gate) process = null;
                        Stop(proc);
                    }
                }
            }
            catch (Exception) { Failed = true; }
        }

        static void Stop(Process proc)
        {
            try { if (proc != null && !proc.HasExited) proc.Kill(); }
            catch (InvalidOperationException) { }
            catch (System.ComponentModel.Win32Exception) { }
        }

        public void Dispose()
        {
            lock (gate)
            {
                closed = true;
                Stop(process);
                Monitor.PulseAll(gate);
            }
        }
    }
}
