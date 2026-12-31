using System;
using System.Collections;
using System.IO;
using System.Linq;
using UnityEngine.UI;
using TMPro;
using Hindsight.Data;
using Hindsight.Playback;
using Hindsight.UI;
using UnityEngine;

namespace Hindsight
{
    /// <summary>Opt-in, end-to-end timing in the shipping desktop player.
    /// Supply a local video and a dedicated loopback service for a fresh library.
    /// No fixture data or precomputed tracks are loaded into the analysis job.</summary>
    internal sealed class UploadBenchmark
    {
        readonly string path;
        UploadBenchmark(string path) => this.path = path;

        internal static UploadBenchmark FromCommandLine(PlayLoader loader)
        {
            var args = Environment.GetCommandLineArgs();
            int flag = Array.IndexOf(args, "-hindsightBenchmark");
            if (flag < 0) return null;
            if (flag + 2 >= args.Length || !ushort.TryParse(args[flag + 1], out var port) ||
                port < 1024 || !File.Exists(args[flag + 2]))
            {
                Debug.LogError("[Upload timing] Expected -hindsightBenchmark <port> <video path>");
                return null;
            }
            loader.UseLocalService(port);
            return new UploadBenchmark(args[flag + 2]);
        }

        internal IEnumerator Run(ReviewWorkspace workspace, VideoUploadPanel upload, PlaybackController player,
            PlayLoader loader)
        {
            if (!workspace || !upload || upload.IsBusy || player.Film != null)
            {
                Debug.LogError("[Upload timing] A new upload could not start.");
                yield break;
            }
            var clock = System.Diagnostics.Stopwatch.StartNew();
            upload.Upload(path);
            bool displayed = false, available = false;
            while (upload.IsBusy && clock.Elapsed.TotalMinutes < 30)
            {
                if (!available && upload.HasAvailablePlay)
                {
                    available = true;
                    Debug.Log($"[Upload timing] First available play {clock.Elapsed.TotalMilliseconds:F0} ms");
                }
                if (!displayed && player.Film == upload.SelectedFilm && player.CanPlay &&
                    workspace.Preview.PresentedTime >= 0 && !player.WaitingForFootage)
                {
                    displayed = true;
                    Debug.Log($"[Upload timing] First frame {clock.Elapsed.TotalMilliseconds:F0} ms");
                    // Check that analysis won't steal the current moment.
                    player.Scrub(Mathf.Min(2 * player.FrameRate, player.LastFrame));
                }
                yield return null;
            }
            if (!displayed || string.IsNullOrEmpty(upload.ReadyClip) || player.Film != upload.SelectedFilm)
            {
                Debug.LogError("[Upload timing] Incomplete or interrupted review. " + upload.Status);
                yield break;
            }
            Debug.Log($"[Upload timing] Replay ready {clock.Elapsed.TotalMilliseconds:F0} ms");
            var deadline = clock.Elapsed.TotalSeconds + 60;
            while (loader.IsLoading && clock.Elapsed.TotalSeconds < deadline) yield return null;
            workspace.OpenReady(upload.ReadyClip);
            while (clock.Elapsed.TotalSeconds < deadline)
            {
                var preview = workspace.Preview;
                if (!loader.IsLoading && player.Timeline?.Play.clipName == upload.ReadyClip &&
                    preview.Mode == SourcePreview.Layout.Split && preview.PresentedTime >= 0 &&
                    Math.Abs(preview.PresentedTime - preview.TargetTime) < .1)
                {
                    yield return new WaitForEndOfFrame();
                    Debug.Log($"[Upload timing] Split view {clock.Elapsed.TotalMilliseconds:F0} ms at {preview.PresentedTime:F3}s");
                    var checks = Environment.GetEnvironmentVariable("HINDSIGHT_CHECK_SHOTS");
                    if (Directory.Exists(checks)) yield return CheckShots(workspace, upload, player, loader, checks);
                    yield break;
                }
                yield return null;
            }
            Debug.LogError("[Upload timing] Synchronized replay did not open.");
        }

        // Optional verification after the timed handoff. Open each item on
        // the original source clock, checking decoded pixels, not only JSON.
        IEnumerator CheckShots(ReviewWorkspace workspace, VideoUploadPanel upload, PlaybackController player,
            PlayLoader loader, string directory)
        {
            var preview = workspace.Preview;
            foreach (var item in upload.Candidates)
            {
                float end = Time.realtimeSinceStartup + 35f;
                workspace.Watch(upload.SelectedFilm);
                while ((preview.PresentedTime < 0 || player.WaitingForFootage) && Time.realtimeSinceStartup < end)
                    yield return null;
                bool film = item.state == "film";
                string detail = film ? "film" : "3D";
                if (film)
                {
                    workspace.WatchShot(upload.VideoId, Path.GetFileName(path), item.clip, item.startFrame, item.stopFrame, true);
                }
                else if (item.state == "ready")
                {
                    player.Scrub(item.startFrame);
                    workspace.OpenReady(item.clip);
                    while ((loader.IsLoading || player.Timeline?.Play.clipName != item.clip) && Time.realtimeSinceStartup < end)
                        yield return null;
                    var t = player.Timeline;
                    if (t == null || t.Play.clipName != item.clip)
                    {
                        Debug.LogError($"[Upload timing] Incomplete replay {item.number}");
                        yield break;
                    }
                    var contact = t.Contact;
                    player.Scrub(contact.FinishIndex >= 0 ? contact.FinishIndex : t.SnapIndex);
                    detail += $" finish={contact.FinishIndex} inferred={contact.Inferred}";
                }
                else
                {
                    Debug.Log($"[Upload timing] Shot {item.number} no track");
                    continue;
                }
                bool Confirmed() => (film ? preview.ShowingObservation && player.HasLoop :
                    preview.Mode == SourcePreview.Layout.Split && player.Timeline?.Play.clipName == item.clip)
                    && preview.PresentedTime >= 0 && Math.Abs(preview.PresentedTime - preview.TargetTime) < .1;
                while (!Confirmed() && Time.realtimeSinceStartup < end) yield return null;
                if (!Confirmed())
                {
                    Debug.LogError($"[Upload timing] Incomplete shot {item.number} {detail} at {preview.PresentedTime:F3}/{preview.TargetTime:F3}s");
                    yield break;
                }
                yield return new WaitForEndOfFrame();
                var pixels = ScreenCapture.CaptureScreenshotAsTexture();
                File.WriteAllBytes(Path.Combine(directory, $"shot-{item.number}.jpg"), pixels.EncodeToJPG(90));
                UnityEngine.Object.Destroy(pixels);
                Debug.Log($"[Upload timing] Shot {item.number} {detail} at {preview.PresentedTime:F3}s");
                if(!film && Environment.GetEnvironmentVariable("HINDSIGHT_CHECK_SITUATION")=="1")
                {
                    var read=loader.CurrentOriginalPlay?.filmRead;
                    var score=read?.scoreboard;
                    workspace.Playlist.ShowSituation();
                    yield return new WaitForEndOfFrame();
                    var captions=workspace.GetComponentsInChildren<TextMeshProUGUI>();
                    if(score?.Confirmed==true && (!captions.Any(t=>t.text.StartsWith("Scoreboard confirmed")) ||
                        !workspace.GetComponentsInChildren<TMP_InputField>().Any(f=>f.name=="6 or Goal" && f.text==score.distance)))
                        throw new InvalidDataException("The replay did not display the source scoreboard.");
                    var picture=ScreenCapture.CaptureScreenshotAsTexture();
                    File.WriteAllBytes(Path.Combine(directory,$"situation-{item.number}.jpg"),picture.EncodeToJPG(94));
                    UnityEngine.Object.Destroy(picture);
                    if(read?.Movement==true)
                    {
                        var jump=workspace.GetComponentsInChildren<Button>().First(b=>b.name==$"+{read.seconds:0.0}s");
                        jump.onClick.Invoke();
                        float target=player.Timeline.SnapIndex+read.seconds*player.FrameRate;
                        if(workspace.Playlist.IsOpen || Mathf.Abs(player.CurrentFrame-target)>.55f)
                            throw new InvalidDataException("Review did not seek to the observed movement.");
                    }
                    else workspace.Playlist.Close();
                    Debug.Log($"[Film read] {item.number} down={score?.down} distance={score?.distance} movement={read?.kind}");
                }
                if (!film && player.Timeline.HasSnap &&
                    Environment.GetEnvironmentVariable("HINDSIGHT_CHECK_FORMATION")=="1")
                {
                    player.Scrub(player.Timeline.SnapIndex);
                    preview.SetLayout(SourcePreview.Layout.Replay);
                    bool restoreFocus=!workspace.Focused;
                    if (restoreFocus) workspace.ToggleFocus();
                    yield return null;
                    yield return new WaitForEndOfFrame();
                    var picture=ScreenCapture.CaptureScreenshotAsTexture();
                    File.WriteAllBytes(Path.Combine(directory,$"formation-{item.number}.jpg"),picture.EncodeToJPG(96));
                    UnityEngine.Object.Destroy(picture);
                    var flight = player.Timeline.Throw;
                    if (flight.IsValid && Environment.GetEnvironmentVariable("HINDSIGHT_CHECK_FLIGHT")=="1")
                    {
                        foreach (var sample in new[] { ("release",flight.Start), ("air",(flight.Start+flight.End)/2), ("arrival",flight.End) })
                        {
                            player.Scrub(sample.Item2);
                            yield return null;
                            yield return new WaitForEndOfFrame();
                            var shot = ScreenCapture.CaptureScreenshotAsTexture();
                            File.WriteAllBytes(Path.Combine(directory,$"{sample.Item1}-{item.number}.jpg"),shot.EncodeToJPG(96));
                            UnityEngine.Object.Destroy(shot);
                        }
                        player.Scrub(player.Timeline.SnapIndex);
                    }
                    if (restoreFocus) workspace.ToggleFocus();
                    preview.SetLayout(SourcePreview.Layout.Split);
                }
            }
            Debug.Log("[Upload timing] Checked all shots");
        }
    }
}
