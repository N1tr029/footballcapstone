#if HINDSIGHT_TEST_MEETINGS
using System;
using System.IO;
using System.Linq;
using TMPro;
using UnityEngine.UI;
using Hindsight.Cameras;
using Hindsight.Data;
using Hindsight.Playback;
using Hindsight.UI;
using UnityEngine;

namespace Hindsight
{
    // Compiled only in the offline test player. The two camera views of the
    // same play have different speeds and use separate native and VP9 readers.
    internal static class MeetingBenchmark
    {
        public static string Root => Environment.GetEnvironmentVariable("MEETING_CHECK") ??
            throw new InvalidOperationException("Supply an isolated MEETING_CHECK directory.");
        public static string Library => Path.Combine(Root, Mode=="create" ? "first" : "recovered");
        static string Mode => Environment.GetEnvironmentVariable("MEETING_STEP");
        const float Fps = 30000f/1001;
        const int Start = 2918, End = 2950, SecondStart = 3492-3150, SecondEnd = 3596-3150;
        static void Check(bool ok, string message)
        {
            if (!ok) throw new InvalidOperationException(message);
            Debug.Log("[Meeting] " + message);
        }

        static async Awaitable WaitFor(Func<bool> ready, string action)
        {
            double deadline = Time.realtimeSinceStartupAsDouble + 10;
            do
            {
                await Awaitable.NextFrameAsync();
                if (Time.realtimeSinceStartupAsDouble > deadline) throw new TimeoutException(action);
            } while (!ready());
        }

        static async Awaitable CheckSituation(ReviewWorkspace room, PlaybackController player)
        {
            var list=room.Playlist;
            var sample=new MeetingRep{down="3",distance="2",ballSpot="Own 49",period="4",clock="1:45",margin="-4"};
            var shortCall=PlaySituation.Read(sample);
            Check(shortCall.Valid && shortCall.Target=="Opp 49" && shortCall.Clock.Contains("field goal"),"Across midfield and down four");
            sample.distance="12";
            Check(PlaySituation.Read(sample).Offense!=shortCall.Offense,"Third and long changes the call");
            sample.ballSpot="Opp 8";
            Check(!PlaySituation.Read(sample).Valid,"Reject target beyond goal");
            sample.distance="Goal";
            Check(PlaySituation.Read(sample).Target=="Goal line   ·   8 yd","Goal to go");
            sample.clock="0:73";
            Check(!PlaySituation.Read(sample).Valid,"Reject invalid clock");
            room.Watch(new OriginalFilm {Id="situation-test",Name="San Francisco at Seattle",
                LocalPath=Environment.GetEnvironmentVariable("RECORDING")});
            await WaitFor(()=>player.CanPlay && !player.WaitingForFootage && room.Preview.PresentedTime>=0,"Open local recording");
            player.Scrub(32);player.MarkIn();player.Scrub(197);player.MarkOut();player.Scrub(80);
            void Click(string name)
            {
                var b=room.GetComponentsInChildren<Button>().Last(t=>t.name==name && t.interactable);
                b.onClick.Invoke();
            }
            TMP_InputField Input(string name)=>room.GetComponentsInChildren<TMP_InputField>().First(x=>x.name==name);
            async Awaitable Capture(string name)
            {
                for(int i=0;i<5;i++)await Awaitable.NextFrameAsync();
                await Awaitable.EndOfFrameAsync();
                var px=ScreenCapture.CaptureScreenshotAsTexture();
                File.WriteAllBytes(Path.Combine(Root,name+".jpg"),px.EncodeToJPG(92));
                UnityEngine.Object.Destroy(px);
            }
            if(Mode=="reopen-situation")
            {
                Check(list.Count==1 && list.GetRep(0).margin=="-4","Saved rep survived relaunch");
                list.ShowSituation();
                Check(Input("6 or Goal").text=="6" && Input("Own 35 / Opp 8").text=="Own 47","Loop context survived relaunch");
                list.Close();
                player.Scrub(80);player.MarkIn();player.Scrub(223);player.MarkOut();
                list.ShowSituation();
                Check(Input("6 or Goal").text=="","Different range has no inherited down");
                return;
            }
            Check(list.Count==0,"Isolated library");
            await Capture("before");
            Click("Situation");Click("3");
            Input("6 or Goal").text="6";Input("Own 35 / Opp 8").text="Own 47";
            Input("1–4 / OT").text="4";Input("2:04").text="1:45";Input("-4 / 0 / +3").text="-4";
            await Capture("situation");
            Click("Save situation");
            Check(!list.IsOpen,"Saved and returned to film");
            await Capture("saved");
            Check(await list.SaveAsync("Third down"),"Create rep with situation");
            var rep=list.GetRep(0);
            Check(rep.down=="3" && rep.distance=="6" && rep.ballSpot=="Own 47" && rep.margin=="-4","Saved rep retained situation");
            var path=Path.Combine(Root,"reps.csv");
            Check(list.ExportCsv(path),"Export rep");
            var copy=MeetingCsv.Import(new System.Collections.Generic.List<MeetingRep>{rep},File.ReadAllText(path))[0];
            Check(copy.period=="4" && copy.clock=="1:45" && copy.margin=="-4" && copy.ballSpot=="Own 47","Context CSV round trip");
            list.Open();
            list.Details(0);
            await Capture("details");
            Click("Situation");
            Input("6 or Goal").text="12";Click("Save situation");
            Check(list.GetRep(0).distance=="12" && list.Undo() && list.GetRep(0).distance=="6","Edit and undo on one rep");
        }

        static async Awaitable CheckFilmRead(ReviewWorkspace room,PlaybackController player)
        {
            string clips=File.ReadAllText(Environment.GetEnvironmentVariable("MEETING_CLIPS"));
            var row=room.AcceptClips(clips).Single(c=>c.clip==Environment.GetEnvironmentVariable("MEETING_CLIP"));
            var read=row.filmRead;
            var score=read?.scoreboard;
            Check(read?.Movement==true && score?.Confirmed==true,"Clip has confirmed scoreboard and movement");
            string path=Environment.GetEnvironmentVariable("RECORDING");
            room.Watch(new OriginalFilm{Id=row.sourceVideoId, Name=row.displayTitle, LocalPath=path});
            await WaitFor(()=>player.CanPlay && !player.WaitingForFootage && room.Preview.PresentedTime>=0,"Open original");
            player.Scrub(read.snapSourceFrame);
            await WaitFor(()=>Math.Abs(room.Preview.PresentedTime-room.Preview.TargetTime)<.1,"Film reached snap");
            room.AcceptClips(clips);
            room.Playlist.ShowSituation();
            TMP_InputField Field(string name)=>room.GetComponentsInChildren<TMP_InputField>().Single(f=>f.name==name);
            void Click(string name)=>room.GetComponentsInChildren<Button>().Last(b=>b.name==name && b.interactable).onClick.Invoke();
            Check(Field("6 or Goal").text==score.distance && Field("2:04").text==score.clock &&
                Field("-4 / 0 / +3").text==(score.hasMargin?score.margin.ToString():""), "Automatic clock, distance and score margin");
            var call=room.GetComponentsInChildren<TextMeshProUGUI>().Single(t=>t.text.StartsWith("At least ") || t.text.StartsWith("The defender "));
            Check(call.text.Contains("yd"),"Measured post-snap movement shown");
            for(int i=0;i<8;i++)await Awaitable.NextFrameAsync();
            await Awaitable.EndOfFrameAsync();
            var px=ScreenCapture.CaptureScreenshotAsTexture();
            File.WriteAllBytes(Path.Combine(Root,"automatic.jpg"),px.EncodeToJPG(94));
            UnityEngine.Object.Destroy(px);
            Field("6 or Goal").text="2";
            Click("Use film");
            Check(Field("6 or Goal").text==score.distance,"Restore automatic values");
            Click($"+{read.seconds:0.0}s");
            Check(!room.Playlist.IsOpen && Mathf.Abs(player.CurrentFrame-read.readSourceFrame)<.51f,"Jump to observed movement");
            await WaitFor(()=>room.Preview.HighlightVisible && Math.Abs(room.Preview.PresentedTime-room.Preview.TargetTime)<.02,"Show defender on original frame");
            await Awaitable.EndOfFrameAsync();
            var marked=ScreenCapture.CaptureScreenshotAsTexture();
            File.WriteAllBytes(Path.Combine(Root,"defender.jpg"),marked.EncodeToJPG(94));
            UnityEngine.Object.Destroy(marked);
            room.Playlist.ShowSituation();Click("Snap");
            Check(Mathf.Abs(player.CurrentFrame-read.snapSourceFrame)<.51f,"Return to snap");
            player.Scrub(read.readSourceFrame+read.fps);
            await WaitFor(()=>!room.Preview.HighlightVisible,"Remove stale defender box");
            player.Scrub(row.window[0]);player.MarkIn();player.Scrub(row.window[1]-1);player.MarkOut();
            player.Scrub(read.snapSourceFrame);
            Check(await room.Playlist.SaveAsync("Film read"),"Save automatic context");
            var rep=room.Playlist.GetRep(0);
            Check(rep.distance==score.distance && rep.filmRead?.kind==read.kind,"Saved rep has measured defense");
            player.ClearLoop();
            player.Scrub(row.window[1]+3);
            Check(room.ClipAtPlayhead()!=row.clip || player.LastFrame<=row.window[1],"Read is isolated to its clip");
        }

        // Use the shipped review controls and recorded catch/tackle fixture so
        // camera framing and uniforms can be compared between player builds.
        static async Awaitable CheckReplay(ReviewWorkspace room, PlaybackController player)
        {
            var loader = player.GetComponent<PlayLoader>();
            var rig = player.GetComponent<CameraRig>();
            await loader.SwitchSourceAsync(PlayLoader.SourceKind.StreamingAssets);
            int index = loader.Plays.ToList().FindIndex(p => p.id == "2022090800_2860");
            Check(index >= 0, "Found the offline tackle fixture");
            await loader.LoadAtAsync(index);
            var track = player.Timeline;
            Check(track?.TackleIndex == 83 && track.TackledPlayer >= 0, "Loaded the recorded tackle");
            room.transform.Find("Review library").GetComponentsInChildren<Button>()
                .First(b => b.name == "Close").onClick.Invoke();
            Check(!room.IsNavigationOpen, "Entered replay");
            var runner = player.PlayerViews[track.TackledPlayer];
            async Awaitable Capture(string name, float frame, CameraRig.View camera, int subject)
            {
                player.Scrub(frame);
                rig.FollowPlayer(subject < 0 ? 0 : track.Players[subject].nflId);
                rig.SetView(camera);
                await Awaitable.NextFrameAsync();
                await Awaitable.EndOfFrameAsync();
                var photo = ScreenCapture.CaptureScreenshotAsTexture();
                File.WriteAllBytes(Path.Combine(Root, name + ".jpg"), photo.EncodeToJPG(96));
                UnityEngine.Object.Destroy(photo);
                Check(rig.ActiveCamera.isActiveAndEnabled && Mathf.Abs(player.CurrentFrame-frame) < .01f, name);
            }
            Check(rig.Current == CameraRig.View.Offense, "Replay opened behind the offense");
            await Capture("offense",track.SnapIndex-2,CameraRig.View.Offense,-1);
            var eye = rig.ActiveCamera.transform;
            var opening = eye.position;
            var forward = eye.forward;
            Check(opening.y > 6 && forward.y < -.25f, "Elevated view over the pocket");
            bool InFrame(PlayerView view)
            {
                var feet = rig.ActiveCamera.WorldToViewportPoint(view.transform.position);
                var helmet = rig.ActiveCamera.WorldToViewportPoint(view.EyePosition);
                return feet.z>0 && feet.y>.01f && helmet.y<.99f && feet.x>.01f && feet.x<.99f;
            }
            Check(player.PlayerViews.All(InFrame), "Entire recorded formation in view");
            rig.SwapSidelineAngle();
            await Awaitable.NextFrameAsync();
            await Awaitable.EndOfFrameAsync();
            Check(eye.forward.x*forward.x < 0, "Reverse angle from behind the defense");
            rig.PanVertical(1);
            rig.PanHorizontal(1);
            rig.Zoom(1);
            await Awaitable.NextFrameAsync();
            await Awaitable.EndOfFrameAsync();
            Check(Mathf.Abs(eye.position.z-opening.z)>1, "Slide across the formation");
            rig.SetView(CameraRig.View.Offense);
            await Awaitable.NextFrameAsync();
            await Awaitable.EndOfFrameAsync();
            Check((eye.position-opening).magnitude<.01f && Vector3.Dot(eye.forward,forward)>.999f,
                "Reset behind the offense");
            await Capture("read",track.Throw.Start-3,CameraRig.View.Offense,-1);
            await Capture("pursuit",76,CameraRig.View.Offense,-1);
            await Capture("formation", track.SnapIndex, CameraRig.View.TopDown, -1);
            await Capture("sideline", track.Throw.End, CameraRig.View.Broadcast, -1);
            room.ToggleFocus();
            await Capture("pocket", track.Throw.Start-3, CameraRig.View.ThirdPerson, track.Passer);
            await Capture("pov", track.Throw.Start-3, CameraRig.View.FirstPerson, track.Passer);
            await Capture("run", 68, CameraRig.View.ThirdPerson, track.TackledPlayer);
            Vector3 ball = runner.BallHoldPosition;
            // Rotate and close in using the same actions as the review panel.
            for (int i=0; i<4; ++i) { rig.PanHorizontal(1); rig.Zoom(1); }
            rig.PanVertical(-1);
            await Awaitable.NextFrameAsync();
            await Awaitable.EndOfFrameAsync();
            var close = ScreenCapture.CaptureScreenshotAsTexture();
            File.WriteAllBytes(Path.Combine(Root,"detail.jpg"),close.EncodeToJPG(96));
            UnityEngine.Object.Destroy(close);
            player.Scrub(76);
            await Awaitable.NextFrameAsync();
            await Awaitable.EndOfFrameAsync();
            var stride = ScreenCapture.CaptureScreenshotAsTexture();
            File.WriteAllBytes(Path.Combine(Root,"stride.jpg"),stride.EncodeToJPG(96));
            UnityEngine.Object.Destroy(stride);
            await Capture("wrap", 81, CameraRig.View.ThirdPerson, track.Contact.Lead);
            await Capture("finish", 84, CameraRig.View.Broadcast, -1);
            await Capture("rewind", 68, CameraRig.View.ThirdPerson, track.TackledPlayer);
            Check((runner.BallHoldPosition - ball).magnitude < .003f, "Reverse seek restored the carry");
            rig.SetView(CameraRig.View.Offense);
            double start = Time.realtimeSinceStartupAsDouble;
            const int samples = 150;
            for (int i=0;i<samples;i++)
            {
                player.Scrub(Mathf.Lerp(track.SnapIndex,track.LastFrame,i/(samples-1f)));
                await Awaitable.NextFrameAsync();
            }
            Debug.Log($"[Meeting] Full roster with {samples} rendered steps at {samples/(Time.realtimeSinceStartupAsDouble-start):F1} fps.");
            if (Environment.GetEnvironmentVariable("MEETING_CAPTURE_OFFENSE")=="1")
            {
                string output=Directory.CreateDirectory(Path.Combine(Root,"frames")).FullName;
                float startFrame=Mathf.Max(0,track.SnapIndex-track.FrameRate*1.25f);
                int count=Mathf.CeilToInt((track.LastFrame-startFrame)*30f/track.FrameRate);
                for(int i=0;i<=count;i++)
                {
                    player.Scrub(Mathf.Min(track.LastFrame,startFrame+i*track.FrameRate/30f));
                    await Awaitable.NextFrameAsync();
                    await Awaitable.EndOfFrameAsync();
                    var photo=ScreenCapture.CaptureScreenshotAsTexture();
                    File.WriteAllBytes(Path.Combine(output,$"{i:D4}.jpg"),photo.EncodeToJPG(96));
                    UnityEngine.Object.Destroy(photo);
                }
            }
        }

        public static async void Run(ReviewWorkspace room, PlaybackController player)
        {
            try
            {
                var list = room.Playlist;
                var screen = room.Preview;
                bool Ready() => player.CanPlay && !player.WaitingForFootage && screen.PresentedTime >= 0;
                bool At(int frame) => Ready() && Math.Abs(screen.PresentedTime * Fps - frame) < .55;
                if(Mode=="replay")
                {
                    await CheckReplay(room, player);
                    Debug.Log("[Meeting] DONE");
                    Application.Quit();
                    return;
                }
                if(Mode=="review-film")
                {
                    await CheckFilmRead(room,player);
                    Debug.Log("[Meeting] DONE");
                    Application.Quit();
                    return;
                }
                if(Mode=="situation" || Mode=="reopen-situation")
                {
                    await CheckSituation(room,player);
                    Debug.Log("[Meeting] DONE");
                    Application.Quit();
                    return;
                }
                string backup = Path.Combine(Root, "backup");
                string[] labels = {"Tackle", "Catch", "First steps"};
                int[] starts = {Start, 1650, 4100}, ends = {End, 1740, 4220};
                if (Mode=="create")
                {
                    Check(list.Count==0, "Empty library");
                    room.Watch(new OriginalFilm { Id=Guid.NewGuid().ToString("N"), Name="SF at Seattle",
                        LocalPath=Environment.GetEnvironmentVariable("RECORDING") });
                    await WaitFor(Ready, "Opening full recording");
                    for (int i=0; i<labels.Length; ++i)
                    {
                        player.Scrub(starts[i]); player.MarkIn();
                        player.Scrub(ends[i]); player.MarkOut();
                        Check(await list.SaveAsync(labels[i]), "Save " + labels[i] + " " + list.Error);
                        var rep=list.GetRep(i);
                        rep.prompt="Where is the defender?"; rep.notes="Pause on " + labels[i]; rep.tags="film";
                        Check(list.SaveDetails(i,rep), "Save details " + i);
                        player.ClearLoop();
                    }
                    string csv=Path.Combine(Root, "breakdown.csv");
                    Check(list.ExportCsv(csv) && list.ImportCsv(csv), "CSV round trip");
                    Check(await list.AttachAngleAsync(0, Path.Combine(Root,"angleB.mp4"),
                        (SecondStart-Start)/Fps,(SecondEnd-End)/Fps), "Attach alternate camera " + list.Error);
                    Check(await list.ExportMeetingAsync(backup), "Export meeting " + list.Error);
                }
                else if (Mode=="restore")
                {
                    Check(list.Count==0, "Separate empty library");
                    Check(await list.RestoreMeetingAsync(backup), "Restore meeting " + list.Error);
                }
                else Check(Mode=="reopen", "Offline relaunch");
                Check(list.Count==3 && list.Filter("tags=film").Length==3, "Three tagged reps");
                list.Filter("");
                for (int i=0; i<3; ++i)
                {
                    var r=list.GetRep(i);
                    Check(r.label==labels[i] && r.notes=="Pause on "+labels[i] && r.prompt=="Where is the defender?" &&
                        r.inFrame==starts[i] && r.outFrame==ends[i], "Preserved order, frames and notes " + i);
                }
                list.Play(0);
                await WaitFor(()=>list.CurrentIndex==0 && player.HasLoop && Ready(), "Start first rep");
                foreach (int step in new[]{8,16,24})
                {
                    int main=Start+step;
                    int other=SecondStart+step*(SecondEnd-SecondStart)/(End-Start);
                    player.Scrub(main);
                    await WaitFor(()=>At(main), "Seek primary " + main);
                    Check(list.SwitchAngle(), "Switch to alternate camera");
                    await WaitFor(()=>list.OnAngle && At(other), "Alternate camera frame " + other);
                    double before = Time.realtimeSinceStartupAsDouble;
                    Check(list.SwitchAngle(), "Return to recording");
                    await WaitFor(()=>!list.OnAngle && At(main), "Original frame " + main);
                    double elapsed = Time.realtimeSinceStartupAsDouble-before;
                    Check(elapsed<.85, $"Return to frame {main} in {elapsed:F3} s");
                }
                for (int i=1; i<3; ++i)
                {
                    Check(list.StepRep(1), "Next rep " + i);
                    await WaitFor(()=>list.CurrentIndex==i && player.HasLoop && Ready(), "Playing rep " + i);
                }
                Debug.Log("[Meeting] DONE");
                Application.Quit();
            }
            catch (Exception e)
            {
                Debug.LogError("[Meeting] FAILED " + e);
                Application.Quit(1);
            }
        }
    }
}
#endif
