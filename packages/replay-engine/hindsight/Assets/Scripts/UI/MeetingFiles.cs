using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using UnityEngine;

namespace Hindsight.UI
{
    /// <summary>Portable meeting folders contain only relative media names.
    /// Verify the complete payload before publishing an imported manifest.</summary>
    public static class MeetingFiles
    {
        public static void Atomic(string path, string value, bool backup = false)
        {
            string parent = Path.GetDirectoryName(Path.GetFullPath(path));
            Directory.CreateDirectory(parent);
            string next = path + ".tmp";
            using (var stream = new FileStream(next, FileMode.Create, FileAccess.Write, FileShare.None))
            {
                byte[] bytes = new UTF8Encoding(false).GetBytes(value);
                stream.Write(bytes,0,bytes.Length);
                stream.Flush(true);
            }
            if (File.Exists(path)) File.Replace(next,path,backup ? path + ".bak" : null);
            else File.Move(next,path);
        }

        public static MeetingReel Read(string manifest,out bool recovered)
        {
            recovered = false;
            bool any = false;
            foreach (string candidate in new[]{manifest,manifest+".bak",manifest+".tmp"})
            {
                if (!File.Exists(candidate)) continue;
                any = true;
                try
                {
                    var reel = MeetingReel.Parse(File.ReadAllText(candidate));
                    recovered = candidate != manifest;
                    return reel;
                }
                catch (Exception) { }
            }
            if (any) throw new InvalidDataException("Unable to recover the meeting index.");
            return new MeetingReel();
        }

        const string Index = "meeting.json";
        const string Checks = "SHA256.txt";

        static string Digest(string path)
        {
            using var file = File.OpenRead(path);
            using var hash = SHA256.Create();
            return BitConverter.ToString(hash.ComputeHash(file)).Replace("-","").ToLowerInvariant();
        }

        static string RegularFile(string folder, string name)
        {
            string path = Path.Combine(folder,name);
            if (!File.Exists(path) || (File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0)
                throw new InvalidDataException("A meeting file is missing or linked.");
            return path;
        }

        public static Task Export(string folder, string library, MeetingReel reel, CancellationToken token = default)
        {
            string json = JsonUtility.ToJson(reel,true);
            var copy = MeetingReel.Parse(json);
            string csv = MeetingCsv.Encode(copy.reps);
            string[] media = copy.Media();
            return Task.Run(() =>
            {
                string destination = Path.GetFullPath(folder).TrimEnd(Path.DirectorySeparatorChar);
                if (string.IsNullOrWhiteSpace(destination) || File.Exists(destination) ||
                    (Directory.Exists(destination) && Directory.EnumerateFileSystemEntries(destination).Any()))
                    throw new IOException("Choose a new or empty export folder.");
                string staging = destination + ".partial-" + Guid.NewGuid().ToString("N");
                Directory.CreateDirectory(staging);
                try
                {
                    token.ThrowIfCancellationRequested();
                    File.WriteAllText(Path.Combine(staging,Index),json);
                    File.WriteAllText(Path.Combine(staging,"breakdown.csv"),csv);
                    var lines = new List<string>();
                    foreach (string name in media.Concat(new[]{Index,"breakdown.csv"}))
                    {
                        token.ThrowIfCancellationRequested();
                        var target = Path.Combine(staging,name);
                        if (!File.Exists(target)) File.Copy(RegularFile(library,name),target);
                        lines.Add(Digest(target)+"  "+name);
                    }
                    File.WriteAllLines(Path.Combine(staging,Checks),lines);
                    token.ThrowIfCancellationRequested();
                    if (Directory.Exists(destination)) Directory.Delete(destination);
                    Directory.Move(staging,destination);
                }
                finally { if (Directory.Exists(staging)) Directory.Delete(staging,true); }
            },token);
        }

        public static async Task<MeetingReel> Import(string folder,string library,CancellationToken token = default)
        {
            string index = RegularFile(folder,Index);
            if (new FileInfo(index).Length > 64L*1024*1024) throw new InvalidDataException("Meeting index is too large.");
            var hashes = new Dictionary<string,string>();
            foreach (var line in File.ReadLines(RegularFile(folder,Checks)))
            {
                if (line.Length < 67) throw new InvalidDataException("Invalid checksum file.");
                hashes.Add(line.Substring(66),line.Substring(0,64));
            }
            string Verified(string name)
            {
                string path = RegularFile(folder,name);
                if (!hashes.TryGetValue(name,out var expected) || expected != Digest(path))
                    throw new InvalidDataException("The backup failed verification. Local reps were preserved.");
                return path;
            }
            var restored = MeetingReel.Parse(File.ReadAllText(Verified(Index)));
            Verified("breakdown.csv");
            string[] media = restored.Media();
            var remap = await Task.Run(() =>
            {
                Directory.CreateDirectory(library);
                var copied = new Dictionary<string,string>();
                try
                {
                    foreach (string name in media)
                    {
                        token.ThrowIfCancellationRequested();
                        string src = Verified(name);
                        string key = Guid.NewGuid().ToString("N")+Path.GetExtension(name);
                        copied.Add(name,key);
                        string dest = Path.Combine(library,key);
                        File.Copy(src,dest);
                        if (Digest(dest)!=hashes[name]) throw new IOException("A video could not be restored.");
                    }
                    token.ThrowIfCancellationRequested();
                    return copied;
                }
                catch
                {
                    foreach (var name in copied.Values) File.Delete(Path.Combine(library,name));
                    throw;
                }
            },token).ConfigureAwait(false);
            foreach (var rep in restored.reps)
            {
                rep.media = remap[rep.media];
                if (rep.HasAngle) rep.angleMedia = remap[rep.angleMedia];
            }
            return restored;
        }
    }
}
