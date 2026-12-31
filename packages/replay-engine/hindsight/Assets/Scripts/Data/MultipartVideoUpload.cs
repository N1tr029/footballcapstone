using System;
using System.IO;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

namespace Hindsight.Data
{
    /// <summary>A file-backed multipart body; memory does not grow with video size.</summary>
    public sealed class MultipartVideoUpload : IDisposable
    {
        public string Path { get; }
        public string ContentType { get; }

        MultipartVideoUpload(string path, string boundary)
        {
            Path = path;
            ContentType = "multipart/form-data; boundary=" + boundary;
        }

        public static async Task<MultipartVideoUpload> CreateAsync(string videoPath, string temporaryDirectory,
            CancellationToken cancellationToken)
        {
            Directory.CreateDirectory(temporaryDirectory);
            string boundary = "hindsight-" + Guid.NewGuid().ToString("N");
            string path = System.IO.Path.Combine(temporaryDirectory, boundary + ".multipart");
            string name = System.IO.Path.GetFileName(videoPath).Replace("\"", "_")
                .Replace("\\", "_").Replace("\r", "_").Replace("\n", "_");
            byte[] header = Encoding.UTF8.GetBytes($"--{boundary}\r\nContent-Disposition: form-data; name=\"autoAnalyze\"\r\n\r\ntrue\r\n" +
                $"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\nContent-Type: application/octet-stream\r\n\r\n");
            byte[] footer = Encoding.UTF8.GetBytes($"\r\n--{boundary}--\r\n");
            try
            {
                using (var source = new FileStream(videoPath, FileMode.Open, FileAccess.Read, FileShare.Read, 65536, true))
                using (var output = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.None, 65536, true))
                {
                    await output.WriteAsync(header, 0, header.Length, cancellationToken).ConfigureAwait(false);
                    await source.CopyToAsync(output, 65536, cancellationToken).ConfigureAwait(false);
                    await output.WriteAsync(footer, 0, footer.Length, cancellationToken).ConfigureAwait(false);
                }
                return new MultipartVideoUpload(path, boundary);
            }
            catch
            {
                File.Delete(path);
                throw;
            }
        }

        public void Dispose() => File.Delete(Path);
    }
}
