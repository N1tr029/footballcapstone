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
        string checksRoot;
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
            checksRoot=Environment.GetEnvironmentVariable("HINDSIGHT_CHECK_SHOTS");
            // Inspect a saved replay separately from upload timings. A saved
            // clip can never satisfy a benchmark's fresh-job checks.
            string inspect=Environment.GetEnvironmentVariable("HINDSIGHT_INSPECT_THROW");
            if (!string.IsNullOrEmpty(inspect) && Directory.Exists(checksRoot))
            {
                workspace.OpenReady(inspect);
                float deadline=Time.realtimeSinceStartup+45;
                // A single-clip library may already have that timeline
                // selected while OpenReady is still replacing it.
                while((loader.IsLoading || player.Timeline?.Play.clipName!=inspect) &&
                      Time.realtimeSinceStartup<deadline)
                    yield return null;
                string motion=Environment.GetEnvironmentVariable("HINDSIGHT_INSPECT_MOVEMENT");
                if(!loader.IsLoading && player.Timeline?.Play.clipName==inspect &&
                   (player.Timeline.Throw.IsValid || !string.IsNullOrEmpty(motion)))
                {
                    workspace.Preview.SetLayout(SourcePreview.Layout.Replay);
                    if(!workspace.Focused) workspace.ToggleFocus();
                    yield return null;
                    if(!string.IsNullOrEmpty(motion)) yield return RecordMovement(player,checksRoot,motion);
                    else yield return RecordThrow(player,checksRoot);
                }
                Debug.Log("[Throw check] Finished");
                yield break;
            }
            var args=Environment.GetCommandLineArgs();
            int batch=Array.IndexOf(args,"-hindsightQueue");
            if(batch<0)
            {
                yield return RunOne(workspace,upload,player,loader);
                yield break;
            }
            // Queue entries go through the ordinary upload button pipeline,
            // one at a time, and use a single fresh local service and player.
            if(batch+1>=args.Length || !Directory.Exists(checksRoot))yield break;
            var sources=File.ReadAllLines(args[batch+1]);
            if(sources.Length==0 || sources[0]!=path || sources.Any(f=>!File.Exists(f)))yield break;
            for(int i=0;i<sources.Length;i++)
            {
                var row=new UploadBenchmark(sources[i]){checksRoot=Path.Combine(checksRoot,$"{i+1:00}")};
                Directory.CreateDirectory(row.checksRoot);
                Debug.Log($"[Film queue] Begin {i+1}");
                yield return row.RunOne(workspace,upload,player,loader);
                Debug.Log($"[Film queue] End {i+1}");
                if(upload.IsBusy)yield break;
                yield return null;
            }
            Debug.Log("[Film queue] Finished");
        }

        IEnumerator RunOne(ReviewWorkspace workspace,VideoUploadPanel upload,PlaybackController player,PlayLoader loader)
        {
            if (!workspace || !upload || upload.IsBusy)
            {
                Debug.LogError("[Upload timing] A new upload could not start.");
                yield break;
            }
            var uiChecks=Environment.GetEnvironmentVariable("HINDSIGHT_CHECK_WORKSPACE")=="1"
                ? checksRoot:null;
            if(Directory.Exists(uiChecks))
            {
                yield return new WaitForEndOfFrame();
                Capture(uiChecks,"library");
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
                    var checks = checksRoot;
                    if(Directory.Exists(uiChecks))
                    {
                        Capture(uiChecks,"split");
                        workspace.ToggleTools();
                        yield return new WaitForEndOfFrame();
                        Capture(uiChecks,"tools");
                        var rig=loader.GetComponent<Hindsight.Cameras.CameraRig>();
                        if(rig!=null)
                        {
                            var old=rig.Current;
                            rig.SetView(Hindsight.Cameras.CameraRig.View.TopDown);
                            yield return null;
                            yield return new WaitForEndOfFrame();
                            Capture(uiChecks,"overhead");
                            rig.SetView(old);
                        }
                        workspace.ToggleTools();
                        workspace.ToggleNotes();
                        yield return new WaitForEndOfFrame();
                        Capture(uiChecks,"notes");
                        workspace.ToggleNotes();
                    }
                    if (Directory.Exists(checks)) yield return CheckShots(workspace, upload, player, loader, checks);
                    yield break;
                }
                yield return null;
            }
            Debug.LogError("[Upload timing] Synchronized replay did not open.");
        }

        // Optional verification after the timed handoff. Open each item on
        // the original source clock, checking decoded pixels, not only JSON.
        // Sample the actual skinned player at sub-tick times, with the
        // football in world coordinates. This also exercises random seeking.
        // A fixed orientation and an explicit play clock make captures from
        // two builds comparable even if their rendering rates differ.
        static IEnumerator RecordMovement(PlaybackController player,string directory,string subject)
        {
            var t=player.Timeline;
            var rig=player.GetComponent<Hindsight.Cameras.CameraRig>();
            bool ending=subject=="tackle";
            if(ending)
                Debug.Log($"[Movement check] {t.Contact.Kind} runner {t.Contact.Runner} lead {t.Contact.Lead} assist {t.Contact.Support} third {t.Contact.Third} start {t.Contact.ContactFrame} down {t.Contact.FinishIndex} inferred {t.Contact.Inferred}");
            int focus=ending ? t.Contact.Runner : long.TryParse(subject,out long id)
                ? Array.FindIndex(t.Players,p=>p.nflId==id) : t.FilmSnapper;
            if(!rig || focus<0 || player.PlayerViews[focus].Athlete==null) yield break;
            var log=new System.Text.StringBuilder("frame,id,yaw,x,z,observed,jog,sprint,shuffle,pedal,set,press,partner,leftY,rightY,ballX,ballY,ballZ,leftX,leftZ,rightX,rightZ,hipX,hipZ,helmetX,helmetY,helmetZ\n");
            Debug.Log($"[Movement check] Snap {t.SnapIndex} received {t.FilmSnapReceived}");
            rig.enabled=false;
            bool wide=subject=="line";
            var view=rig.ActiveCamera;
            var subjectView=player.PlayerViews[focus];
            float start=ending ? Mathf.Max(0,t.Contact.FinishIndex-1.3f*t.FrameRate) : t.SnapIndex;
            player.Scrub(start);
            yield return null;
            var origin=subjectView.transform.position;
            Vector3 eye=new Vector3(wide ? 2.4f : 1.8f,wide ? 3.65f : 1.97f,wide ? -7.8f : -5.4f);
            if(ending) eye=new Vector3(1.5f,2.18f,4.7f);
            view.fieldOfView=wide ? 48 : 42;
            int w=Mathf.Min(960,Screen.width), h=Mathf.Min(540,Screen.height);
            var shot=new Texture2D(w,h,TextureFormat.RGB24,false);
            int end=Mathf.Min(216,Mathf.FloorToInt((t.LastFrame-start)*60/t.FrameRate));
            for(int n=0;n<=end;n++)
            {
                float f=start+n*t.FrameRate/60;
                player.Scrub(f);
                Vector3 target=Vector3.Lerp(origin,subjectView.transform.position,wide ? .34f : 1f);
                target.y=1.0f;
                view.transform.SetPositionAndRotation(target+eye,Quaternion.LookRotation(-eye));
                yield return null;
                yield return new WaitForEndOfFrame();
                if(player.Timeline!=t || Mathf.Abs(player.CurrentFrame-f)>.001f)
                    throw new InvalidDataException("The replay changed during movement capture.");
                Vector3 football=player.Ball.transform.position;
                for(int p=0;p<t.Players.Length;p++)
                {
                    var v=player.PlayerViews[p];
                    if(!v.gameObject.activeInHierarchy || v.Athlete==null) continue;
                    var m=v.Athlete.CurrentMove;
                    var root=v.transform.position;
                    var pose=v.Athlete.Pose;
                    Vector3 World(System.Numerics.Vector3 pt) =>
                        v.transform.TransformPoint(Vector3.Scale(v.BuildScale,new Vector3(pt.X,pt.Y,pt.Z)));
                    Vector3 left=World(pose[5].Point),right=World(pose[11].Point),hip=World(pose[0].Point);
                    Vector3 helmet=World(pose[2].At(new System.Numerics.Vector3(0,.175f,.055f)));
                    int q=t.Contact.BlockPartner(p,f);
                    log.AppendLine(FormattableString.Invariant($"{n},{t.Players[p].nflId},{v.transform.eulerAngles.y:F2},{root.x:F4},{root.z:F4},{t.PlayerObserved(p,f)},{m.Jog:F3},{m.Fast:F3},{m.Side:F3},{m.Back:F3},{m.Guard:F3},{m.Press:F3},{(q<0 ? -1 : t.Players[q].nflId)},{pose[5].Point.Y:F4},{pose[11].Point.Y:F4},{football.x:F4},{football.y:F4},{football.z:F4},{left.x:F4},{left.z:F4},{right.x:F4},{right.z:F4},{hip.x:F4},{hip.z:F4},{helmet.x:F4},{helmet.y:F4},{helmet.z:F4}"));
                }
                shot.ReadPixels(new Rect((Screen.width-w)/2,(Screen.height-h)/2,w,h),0,0,false);
                File.WriteAllBytes(Path.Combine(directory,$"step-{n:000}.jpg"),shot.EncodeToJPG(95));
            }
            UnityEngine.Object.Destroy(shot);
            File.WriteAllText(Path.Combine(directory,"movement.csv"),log.ToString());
            rig.enabled=true;
        }

        static IEnumerator RecordThrow(PlaybackController player,string directory)
        {
            var t=player.Timeline;
            if(t.Passer<0 || player.PlayerViews[t.Passer].Athlete==null) yield break;
            var qb=player.PlayerViews[t.Passer];
            var rig=player.GetComponent<Hindsight.Cameras.CameraRig>();
            bool profile=rig && Environment.GetEnvironmentVariable("HINDSIGHT_THROW_PROFILE")=="1";
            var direction=t.BallPosition(t.Throw.End)-t.BallPosition(t.Throw.Start);
            var right=Vector3.Cross(Vector3.up,new Vector3(direction.x,0,direction.y).normalized);
            if(profile) rig.enabled=false;
            var values=new System.Text.StringBuilder("time,yaw,root,helmet,left,wrist,elbow,shoulder,pocket,ball,leftShoe,rightShoe\n");
            for(int n=0;n<=90;n++)
            {
                float dt=(n-60)/60f;
                float requested=Mathf.Clamp(t.Throw.Start+t.FrameRate*dt,0,t.LastFrame);
                player.Scrub(requested);
                if(profile)
                {
                    var eye=rig.ActiveCamera;
                    var point=qb.transform.position+Vector3.up*1.09f;
                    var armSide=right*5.1f+Vector3.up*.88f;
                    eye.fieldOfView=41;
                    eye.transform.SetPositionAndRotation(point+armSide,Quaternion.LookRotation(-armSide));
                }
                yield return null;
                yield return new WaitForEndOfFrame();
                if(player.Timeline!=t || Mathf.Abs(player.CurrentFrame-requested)>.001f)
                    throw new InvalidDataException("The active replay changed during the throw check.");
                var joints=qb.Athlete.Pose;
                Vector3 World(int k) {
                    var pt=joints[k].Point;
                    return qb.transform.TransformPoint(Vector3.Scale(qb.BuildScale,new Vector3(pt.X,pt.Y,pt.Z)));
                }
                values.Append(FormattableString.Invariant($"{dt:F5},{qb.transform.eulerAngles.y:F3}"));
                foreach(var v in new[]{qb.transform.position,World(2),World(8),World(14),World(13),World(12),
                                      qb.BallHoldPosition,player.Ball.transform.position,World(5),World(11)})
                    values.Append(FormattableString.Invariant($",{v.x:F5} {v.y:F5} {v.z:F5}"));
                values.Append('\n');
                var cam=Camera.main;
                var target=cam.WorldToScreenPoint(qb.transform.position+Vector3.up*1.08f);
                int side=Mathf.Min(512,Mathf.Min(Screen.width,Screen.height));
                int x=Mathf.Clamp(Mathf.RoundToInt(target.x)-side/2,0,Screen.width-side);
                int y=Mathf.Clamp(Mathf.RoundToInt(target.y)-side/2,0,Screen.height-side);
                var shot=new Texture2D(side,side,TextureFormat.RGB24,false);
                shot.ReadPixels(new Rect(x,y,side,side),0,0,false);
                File.WriteAllBytes(Path.Combine(directory,$"qb-{n:000}.jpg"),shot.EncodeToJPG(96));
                UnityEngine.Object.Destroy(shot);
            }
            File.WriteAllText(Path.Combine(directory,"throw.csv"),values.ToString());
            if(profile) rig.enabled=true;
            Debug.Log("[Throw check] Sampled 91 poses");
        }

        static void Capture(string directory,string name)
        {
            var frame=ScreenCapture.CaptureScreenshotAsTexture();
            File.WriteAllBytes(Path.Combine(directory,name+".jpg"),frame.EncodeToJPG(94));
            UnityEngine.Object.Destroy(frame);
        }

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
