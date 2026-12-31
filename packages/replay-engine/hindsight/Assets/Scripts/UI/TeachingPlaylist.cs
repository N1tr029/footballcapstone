using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Hindsight.Data;
using Hindsight.Playback;
using TMPro;
using UnityEngine;
using UnityEngine.Networking;
using UnityEngine.UI;
using UnityEngine.Video;
using Rep = Hindsight.UI.MeetingRep;

namespace Hindsight.UI
{
    /// <summary>Local coaching meeting. The recording clock is independent
    /// of the analysis job and of the synchronized preview's clip window.</summary>
    public sealed partial class TeachingPlaylist : MonoBehaviour
    {
        const int PageSize = 5;
        ReviewWorkspace workspace;
        PlaybackController playback;
        PlayLoader loader;
        VideoUploadPanel uploader;
        ScreenWhiteboard Board => GetComponentInParent<Canvas>()?.GetComponent<ScreenWhiteboard>();
        bool busy, readFailure, sequence, angle, recovered, ask, switching, wasPlaying;
        float atSwitch;
        int savedMainFrame = -1, savedAngleFrame = -1;
        Rep current, opening;
        MeetingReel reel = new();
        readonly List<string> undo = new();
        string directory, query = "";
        int page;
        string Manifest => Path.Combine(directory, "playlist.json");
        public int Count => reel.reps.Count;
        public bool IsOpen => overlay != null && overlay.gameObject.activeSelf;
        public bool OnAngle => angle && CurrentBounds;
        public int CurrentIndex => current == null ? -1 : reel.reps.IndexOf(current);
        public string Error { get; private set; }
        public Rep GetRep(int index) => reel.reps[index].Clone();
        public string NowPlaying => CurrentBounds ?
            (sequence ? $"Playlist  {CurrentIndex+1} / {Count}" : "Rep") + "  ·  " + current.label + (angle ? "  ·  Camera B" : "") : null;
        bool CurrentBounds => current != null && playback.HasLoop && playback.Film?.LocalPath == FileFor(current,angle)
            && Mathf.Abs(playback.LoopInFrame - StartTime(current)*playback.FrameRate)<=.51f
            && Mathf.Abs(playback.LoopOutFrame - End(current)*playback.FrameRate)<=.51f;
        float StartTime(Rep r) => angle ? r.start+r.angleOffset : r.start;
        float End(Rep r) => angle ? r.end+r.endOffset : r.end;
        string FileFor(Rep r,bool secondary=false) => Path.Combine(directory,secondary?r.angleMedia:r.media);
        public bool CanSave => !busy && !readFailure && !OnAngle && playback.HasLoop && playback.CanPlay &&
            (playback.Film != null || (playback.Timeline?.Play.IsFilm == true && !playback.Timeline.Play.suggested &&
            !playback.Timeline.Play.simulated && !string.IsNullOrEmpty(playback.Timeline.Play.sourceVideo?.videoId)));

        public void Init(ReviewWorkspace owner, PlaybackController controller, PlayLoader data, VideoUploadPanel upload)
        {
            workspace=owner; playback=controller; loader=data; uploader=upload;
#if HINDSIGHT_TEST_MEETINGS
            directory=Path.Combine(MeetingBenchmark.Library,"Teaching");
#else
            directory=Path.Combine(Application.persistentDataPath,"Teaching");
#endif
            try
            {
                reel=MeetingFiles.Read(Manifest,out recovered);
                if (File.Exists(Manifest+".bak") && !recovered)
                {
                    try { undo.Add(JsonUtility.ToJson(MeetingReel.Parse(File.ReadAllText(Manifest+".bak")))); }
                    catch(Exception) { /* A bad backup must not hide the active meeting. */ }
                }
            }
            catch(Exception){readFailure=true;}
            Build();
            BuildSituation();
            playback.FilmReady+=Restore;
            playback.LoopWrapped+=Next;
            playback.PlayChanged+=SelectionChanged;
            uploader.FilmSaved+=Identify;
        }

        void OnDestroy()
        {
            if(playback!=null)
            {
                playback.FilmReady-=Restore;
                playback.LoopWrapped-=Next;
                playback.PlayChanged-=SelectionChanged;
            }
            if(uploader!=null)uploader.FilmSaved-=Identify;
        }

        bool Fail(string text)
        {
            Error=text;
            if(status!=null) status.text=ReviewUi.Safe(text);
            if(detailError!=null)detailError.text=ReviewUi.Safe(text);
            return false;
        }

        bool Commit(Action<List<Rep>> change, bool remember=true)
        {
            if(readFailure)return Fail("Repair the meeting index or restore a backup first.");
            string before=JsonUtility.ToJson(reel);
            string active=current?.id;
            try
            {
                change(reel.reps);
                foreach(var rep in reel.reps)rep.Check();
                MeetingFiles.Atomic(Manifest,JsonUtility.ToJson(reel),!recovered);
                if(remember)
                {
                    undo.Add(before);
                    if(undo.Count>20)undo.RemoveAt(0);
                }
                recovered=false;
                Error=null;
                return true;
            }
            catch(Exception e)
            {
                reel=MeetingReel.Parse(before);
                return Fail(e.Message);
            }
            finally { current=active==null?null:reel.reps.Find(r=>r.id==active); }
        }

        public bool Undo()
        {
            if (busy || undo.Count==0)return false;
            var previous=MeetingReel.Parse(undo[undo.Count-1]);
            if (!Commit(list=>{list.Clear();list.AddRange(previous.reps);},false))return false;
            undo.RemoveAt(undo.Count-1);
            sequence=false;
            Refresh();
            return true;
        }

        void Identify(OriginalFilm film,string prior)
        {
            MigrateSituations(prior,film.Id);
            if (!reel.reps.Exists(r=>r.source==prior))return;
            Commit(list=>{foreach(var r in list)if(r.source==prior)r.source=film.Id;},false);
        }

        // Metadata edits never replace the backing video, its clock or a
        // stable play ID. Assignments are staff-entered and never inferred.
        public bool SaveDetails(int index, Rep details)
        {
            if(busy || index<0 || index>=Count || details==null)return false;
            Rep edited=GetRep(index);
            if(edited.id!=details.id)return Fail("The selected play has changed.");
            foreach(var field in MeetingCsv.Details)MeetingCsv.Set(edited,field,MeetingCsv.Value(details,field));
            edited.label=details.label;edited.gameId=details.gameId;
            if(edited.HasAngle){edited.angleOffset=details.angleOffset;edited.endOffset=details.endOffset;}
            if (!Commit(list=>list[index]=edited))return false;
            Refresh();
            return true;
        }

        public int[] Filter(string value)
        {
            query=value??"";
            page=0;
            if(search.text!=query)search.SetTextWithoutNotify(query);
            Refresh();
            return Visible();
        }
        int[] Visible() => Enumerable.Range(0,Count).Where(i=>reel.reps[i].Matches(query)).ToArray();

        public bool ExportCsv(string path)
        {
            try { MeetingFiles.Atomic(path,MeetingCsv.Encode(reel.reps)); return true; }
            catch(Exception e){return Fail(e.Message);}
        }
        public bool ImportCsv(string path,Dictionary<string,string> mapping=null)
        {
            if(busy)return false;
            try
            {
                var imported=MeetingCsv.Import(reel.reps,File.ReadAllText(path),mapping);
                if(!Commit(list=>{list.Clear();list.AddRange(imported);}))return false;
                Filter("");return true;
            }
            catch(Exception e){return Fail(e.Message);}
        }

        // Record the notes and edits inside the meeting. Existing machine-local
        // notes are merged on restore; never overwrite competing player edits.
        static string CorrectionFile(Rep r) => Path.Combine(Application.persistentDataPath,"PlayerAssignments",
            Hash128.Compute(r.source+"/"+r.clip)+".json");
        static void CaptureContext(Rep r)
        {
            r.moments=FilmNotes.ForMeeting(r.source,r.start,r.end);
            if(!string.IsNullOrEmpty(r.clip) && File.Exists(CorrectionFile(r)))r.corrections=File.ReadAllText(CorrectionFile(r));
        }
        public async Awaitable<bool> ExportMeetingAsync(string folder)
        {
            if(busy||Count==0)return Fail("Save at least one rep before export.");
            busy=true;Refresh();
            try
            {
                var copy=MeetingReel.Parse(JsonUtility.ToJson(reel));
                foreach(var rep in copy.reps)
                {
                    CaptureContext(rep);
                    if(rep.fps<=0)
                    {
                        var meta=await Probe(FileFor(rep));
                        rep.SetFrames(meta.rate,meta.last);
                    }
                }
                await MeetingFiles.Export(folder,directory,copy,destroyCancellationToken);
                return true;
            }
            catch(Exception e){return Fail(e.Message);}
            finally{if(this!=null){busy=false;Refresh();}}
        }

        public async Awaitable<bool> RestoreMeetingAsync(string folder)
        {
            if(busy)return false;
            busy=true;Refresh();
            try
            {
                var restored=await MeetingFiles.Import(folder,directory,destroyCancellationToken);
                bool wasDamaged=readFailure;
                readFailure=false;
                if(!Commit(list=>{list.Clear();list.AddRange(restored.reps);}))
                {readFailure=wasDamaged;return false;}
                sequence=false;current=null;
                foreach(var r in reel.reps)
                {
                    try
                    {
                        FilmNotes.MergeMeeting(r.source,r.moments);
                        if(!string.IsNullOrEmpty(r.corrections) && !string.IsNullOrEmpty(r.clip) && !File.Exists(CorrectionFile(r)))
                            MeetingFiles.Atomic(CorrectionFile(r),r.corrections);
                    }
                    catch(Exception){Fail("Meeting restored. Some local notes or edits could not be merged.");}
                }
                Filter("");
                return true;
            }
            catch(Exception e){return Fail(e.Message);}
            finally{if(this!=null){busy=false;Refresh();}}
        }

        async Awaitable<(float rate,int last)> Probe(string path)
        {
            var reader=gameObject.AddComponent<VideoPlayer>();
            try
            {
                bool failed=false;
                reader.playOnAwake=false;
                reader.source=VideoSource.Url;
                reader.renderMode=VideoRenderMode.APIOnly;
                reader.audioOutputMode=VideoAudioOutputMode.None;
                reader.errorReceived+=(_,_)=>failed=true;
                reader.url=new Uri(Path.GetFullPath(path)).AbsoluteUri;
                reader.Prepare();
                float deadline=Time.realtimeSinceStartup+5;
                while(!reader.isPrepared && !failed && Time.realtimeSinceStartup<deadline)
                    await Awaitable.NextFrameAsync(destroyCancellationToken);
                if(reader.isPrepared && reader.frameRate>0 && reader.frameCount>=2 && reader.frameCount<=int.MaxValue)
                    return (reader.frameRate,(int)reader.frameCount-1);
                reader.Stop();
                // The same local decoder that plays VP9 must also be able
                // to save a tracked rep or attach a second VP9 recording.
                string exe=Path.Combine(Application.dataPath,"Resources/Backend/_internal/ffmpeg");
                if(File.Exists(exe))
                {
                    using var fallback=new LocalVideoReader(exe,path);
                    deadline=Time.realtimeSinceStartup+15;
                    while(!fallback.Failed && Time.realtimeSinceStartup<deadline)
                    {
                        if(fallback.Read(0,(_,_)=>{}))
                        {
                            double count=Math.Round(fallback.Length*fallback.Rate);
                            if(count>=2 && count<=int.MaxValue)return (fallback.Rate,(int)count-1);
                            break;
                        }
                        await Awaitable.NextFrameAsync(destroyCancellationToken);
                    }
                }
                throw new InvalidDataException("Unable to read the recording frame rate.");
            }
            finally{if(reader){reader.Stop();Destroy(reader);}}
        }

        static async Task Copy(string source, string target, CancellationToken token)
        {
            using var input = new FileStream(source, FileMode.Open, FileAccess.Read, FileShare.Read | FileShare.Delete, 65536, true);
            using var output = new FileStream(target, FileMode.CreateNew, FileAccess.Write, FileShare.None, 65536, true);
            await input.CopyToAsync(output, 65536, token).ConfigureAwait(false);
        }

        async Awaitable Cache(Rep rep, string path, string url)
        {
            var existing = reel.reps.Find(r => r.source == rep.source && File.Exists(FileFor(r)));
            if (existing != null) { rep.media = existing.media; return; }
            Directory.CreateDirectory(directory);
            string ext = Path.GetExtension(path ?? rep.name ?? "").ToLowerInvariant();
            if (ext is not (".mov" or ".m4v" or ".webm" or ".mkv" or ".avi")) ext = ".mp4";
            rep.media = Guid.NewGuid().ToString("N") + ext;
            string temp = FileFor(rep) + ".part";
            try
            {
                if (File.Exists(path)) await Copy(path, temp, destroyCancellationToken);
                else
                {
                    if (string.IsNullOrEmpty(url)) throw new FileNotFoundException();
                    using var request = UnityWebRequest.Get(loader.ApiBaseUrl + url);
                    request.downloadHandler = new DownloadHandlerFile(temp) { removeFileOnAbort = true };
                    request.timeout = 180;
                    using var registration = destroyCancellationToken.Register(request.Abort);
                    await request.SendWebRequest();
                    if (request.result != UnityWebRequest.Result.Success) throw new IOException();
                }
                if (new FileInfo(temp).Length == 0 || this == null) throw new IOException();
                File.Move(temp, FileFor(rep));
            }
            finally { DeleteCopy(temp); }
        }

        static void DeleteCopy(string path)
        {
            try { File.Delete(path); }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }

        public async Awaitable<bool> SaveAsync(string title)
        {
            if(!CanSave || string.IsNullOrWhiteSpace(title))return Fail("Name the rep and mark two distinct frames.");
            var film=playback.Film;
            var timeline=playback.Timeline;
            var source=timeline?.Play.sourceVideo;
            float offset=film!=null?0:source.Origin(timeline.SnapIndex,timeline.FrameRate);
            var r=new Rep
            {
                id=Guid.NewGuid().ToString("N"),label=title.Trim(),source=film?.Id??source?.videoId,
                name=film?.Name??loader.CurrentEntry?.sourceName,clip=timeline?.Play.clipName,
                start=Mathf.Max(0f,offset+playback.LoopInFrame/playback.FrameRate),
                end=offset+playback.LoopOutFrame/playback.FrameRate,speed=playback.SpeedIndex
            };
            if(string.IsNullOrEmpty(r.source)||r.end<=r.start)return false;
            CopySituation(SituationFor(SituationKey()),r);
            r.filmRead=CurrentFilmRead();
            r.clip??=workspace.ClipAtPlayhead();
            string url=film!=null?film.Url:"/video/uploads/"+UnityWebRequest.EscapeURL(r.source)+"/source";
            if(film!=null)
            {
                try { r.SetFrames(playback.FrameRate,(int)playback.LastFrame); }
                catch(InvalidDataException e){ return Fail(e.Message); }
            }
            var snapshot=film!=null && workspace.Preview.Mode==SourcePreview.Layout.Footage
                ? Board?.Capture(Mathf.RoundToInt(playback.CurrentFrame)) : null;
            if(snapshot!=null && snapshot.frame>=r.inFrame && snapshot.frame<=r.outFrame)r.drawings.Add(snapshot);
            busy=true;status.text="Saving a local copy of the recording…";Refresh();
            try
            {
                await Cache(r,workspace.Preview.RecordingPath??film?.LocalPath,url);
                if(film!=null)r.source=film.Id;
                var existing=reel.reps.Find(other=>other.source==r.source);
                r.recordingId=existing?.recordingId??Guid.NewGuid().ToString("N");
                r.gameId=existing?.gameId??r.recordingId;
                if(r.fps<=0)
                {
                    var meta=await Probe(FileFor(r));
                    r.SetFrames(meta.rate,meta.last);
                }
                CaptureContext(r);
                if(!Commit(list=>list.Add(r)))return false;
                Filter("");
                page=(Count-1)/PageSize;
                label.SetTextWithoutNotify("");
                status.text="Saved offline. Choose Details to add a question, assignment or second angle.";
                return true;
            }
            catch(Exception e){return Fail(e.Message);}
            finally{if(this!=null){busy=false;Refresh();}}
        }

        public async Awaitable<bool> AttachAngleAsync(int index,string videoPath,float offsetSeconds,float endOffsetSeconds)
        {
            if(busy || index<0 || index>=Count || !File.Exists(videoPath))return Fail("Choose an existing video file.");
            busy=true;Refresh();
            try
            {
                var meta=await Probe(videoPath);
                var r=GetRep(index);
                r.angleName=Path.GetFileName(videoPath);
                r.angleOffset=offsetSeconds;r.endOffset=endOffsetSeconds;
                r.angleId=Guid.NewGuid().ToString("N");
                r.angleFps=meta.rate;r.angleLastFrame=meta.last;
                var known=reel.reps.Find(other=>FileFor(other)==videoPath);
                if(known!=null){r.angleMedia=known.media;r.angleId=known.source;}
                else
                {
                    var camera=new Rep{source=r.angleId,name=r.angleName};
                    await Cache(camera,videoPath,null);
                    r.angleMedia=camera.media;
                }
                if(Commit(list=>list[index]=r))return true;
                if(known==null)DeleteCopy(FileFor(r,true));
                return false;
            }
            catch(Exception e){return Fail(e.Message);}
            finally{if(this!=null){busy=false;Refresh();}}
        }

        public void Play(int index,bool playAll=false)
        {
            if(busy || index<0 || index>=Count)return;
            sequence=playAll; switching=false;
            savedMainFrame=savedAngleFrame=-1;
            OpenVideo(reel.reps[index],false);
        }
        void OpenVideo(Rep rep,bool second)
        {
            if(!File.Exists(FileFor(rep,second)))
            {Open();Fail("This video is missing. Restore the meeting from its backup.");return;}
            CloseAll();
            angle=second;opening=rep;
            workspace.Watch(new OriginalFilm{Id=second?rep.angleId:rep.source,Name=second?rep.angleName:rep.name,LocalPath=FileFor(rep,second),
                AngleSwitch=switching});
            if(playback.CanPlay){Restore();workspace.Preview.SyncRep();}
        }
        public bool SwitchAngle()
        {
            if(!CurrentBounds || !current.HasAngle || busy || opening!=null || playback.WaitingForFootage)return false;
            if(!File.Exists(FileFor(current,!angle)))return Fail("Restore the missing camera file from your meeting backup.");
            // Map the displayed frame. The playback clock can lead a busy decoder.
            float seconds=workspace.Preview.PresentedTime>=0
                ? (float)workspace.Preview.PresentedTime : playback.CurrentFrame/playback.FrameRate;
            wasPlaying=playback.IsPlaying;
            if(!angle)
            {
                seconds=Mathf.Clamp(seconds,current.start,current.end);
                atSwitch=current.AngleTime(seconds);
                savedMainFrame=wasPlaying ? -1 : Mathf.RoundToInt(seconds*current.fps);
                savedAngleFrame=Mathf.RoundToInt(atSwitch*current.angleFps);
            }
            else
            {
                // Several main frames may map to one slower camera frame.
                // An unchanged paused round trip must return to the exact original.
                atSwitch=!wasPlaying && savedMainFrame>=0 && Mathf.RoundToInt(seconds*current.angleFps)==savedAngleFrame
                    ? savedMainFrame/current.fps : current.MainTime(seconds);
                savedMainFrame=savedAngleFrame=-1;
            }
            switching=true;
            OpenVideo(current,!angle);
            return true;
        }
        void SelectionChanged(PlayTimeline _)
        {
            current=null;
            if(opening!=null && playback.Film?.LocalPath!=FileFor(opening,angle))opening=null;
            if(opening==null)angle=false;
        }
        void Restore()
        {
            if(opening==null || playback.Film?.LocalPath!=FileFor(opening,angle))return;
            current=opening;opening=null;
            if(!angle && current.fps<=0)
                Commit(_=>current.SetFrames(playback.FrameRate,(int)playback.LastFrame),false);
            playback.SetSpeedIndex(current.speed);
            playback.ClearLoop();
            playback.Scrub(StartTime(current)*playback.FrameRate);playback.MarkIn();
            playback.Scrub(End(current)*playback.FrameRate);playback.MarkOut();
            if(switching)
            {
                if(wasPlaying)playback.SeekFrame(atSwitch*playback.FrameRate);
                else playback.Scrub(atSwitch*playback.FrameRate);
                switching=false;
            }
            else if(showLayer==null && ask && !string.IsNullOrWhiteSpace(current.prompt))Ask();
            if(showLayer!=null && !angle)
            {
                playback.Scrub(showLayer.frame);
                Board?.ShowLayer(showLayer);showLayer=null;
            }
        }

        public bool StepRep(int direction)
        {
            if(busy || direction==0)return false;
            int[] list=Visible();
            int next=Array.IndexOf(list,CurrentIndex)+Math.Sign(direction);
            if(next<0 || next>=list.Length)return false;
            Play(list[next],sequence);
            return true;
        }
        void Next()
        {
            if(!sequence || !CurrentBounds)return;
            if(!StepRep(1)){sequence=false;playback.Scrub(playback.LoopOutFrame);}
        }

        public bool Reveal(string response)
        {
            if(current==null || string.IsNullOrWhiteSpace(current.prompt) || string.IsNullOrWhiteSpace(response))return false;
            if(!Commit(_=>current.response=response.Trim()))return false;
            if(solution!=null)solution.text=string.IsNullOrWhiteSpace(current.answer)?"No staff answer supplied.":ReviewUi.Safe(current.answer);
            return true;
        }

        public void Move(int index,int direction)
        {
            int to=index+direction;
            if(busy||index<0||index>=Count||to<0||to>=Count)return;
            if(Commit(list=>{var r=list[index];list.RemoveAt(index);list.Insert(to,r);}))page=to/PageSize;
            Refresh();
        }
    }
}
