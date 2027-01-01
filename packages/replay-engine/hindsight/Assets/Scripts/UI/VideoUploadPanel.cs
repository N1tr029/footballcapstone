using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using Hindsight.Data;
using TMPro;
using UnityEngine;
using UnityEngine.Networking;
using UnityEngine.UI;

namespace Hindsight.UI
{
    /// <summary>Upload footage, follow its automatic analysis, and open the resulting replay.</summary>
    public class VideoUploadPanel : MonoBehaviour
    {
        PlayLoader loader;
        GameObject panel;
        TextMeshProUGUI message;
        TextMeshProUGUI videoLabel;
        TextMeshProUGUI elapsedLabel;
        Button choose;
        Button resume;
        Button cancel;
        Button hide, watch, queueAction, queuePrev, queueNext;
        TextMeshProUGUI queueHint, queueLabel;
        RectTransform queueRow;
        QueuedPlay[] candidates = Array.Empty<QueuedPlay>();
        int selection;
        internal QueuedPlay[] Candidates => candidates;
        internal bool HasAvailablePlay => candidates.Length > 1 && Array.Exists(candidates, item => item.state == "ready");
        public string ReadyAt(float frame)
        {
            foreach (var item in candidates)
                if (item.state == "ready" && frame >= item.startFrame && frame < item.stopFrame)
                    return item.clip;
            return null;
        }

        void ShowQueue(QueuedPlay[] items, int delta = 0)
        {
            candidates = items ?? Array.Empty<QueuedPlay>();
            bool multi = candidates.Length > 1;
            queueRow.gameObject.SetActive(multi);
            queueHint.gameObject.SetActive(!multi);
            if (!multi) { selection=0; return; }
            selection = Mathf.Clamp(selection+delta, 0, candidates.Length-1);
            var item = candidates[selection];
            int seconds = (int)(item.startFrame / Math.Max(1d,item.fps));
            queueLabel.text = $"Play {item.number} / {candidates.Length}   ·   {seconds/60}:{seconds%60:00}";
            queuePrev.interactable = selection > 0;
            queueNext.interactable = selection+1 < candidates.Length;
            queueAction.GetComponentInChildren<TextMeshProUGUI>().text = item.state switch
            {
                "ready" => "Open replay", "film" => "Follow on film", "failed" => "Watch film", "running" => "Tracking…",
                _ => item.nextUp ? "Up next" : "Track next"
            };
            queueAction.interactable = item.state == "ready" || item.state == "film" || item.state == "failed" || (item.state == "queued" && !item.nextUp && IsBusy);
        }

        async void SelectPlay()
        {
            if (selection >= candidates.Length) return;
            var item = candidates[selection];
            if (item.state == "film" || item.state == "failed")
            {
                panel.SetActive(false);
                FindAnyObjectByType<ReviewWorkspace>().WatchShot(activeVideoId, filename, item.clip,
                    item.startFrame, item.stopFrame, item.state == "film");
                return;
            }
            if (item.state == "ready")
            {
                panel.SetActive(false);
                FindAnyObjectByType<ReviewWorkspace>().OpenReady(item.clip);
                return;
            }
            string ticket = pendingTicket;
            if (!IsBusy || string.IsNullOrEmpty(ticket)) return;
            try
            {
                var path = $"/video/jobs/{UnityWebRequest.EscapeURL(ticket)}/plays/{item.number}/next";
                using var request = UnityWebRequest.PostWwwForm(loader.ApiBaseUrl+path,"");
                await request.SendWebRequest();
                Check(request);
                if (!destroyed && ticket == pendingTicket)
                    ShowQueue(JsonUtility.FromJson<Job>(request.downloadHandler.text).playQueue);
            }
            catch (Exception) { if (!destroyed) SetStatus("Could not move that play. Check its current status."); }
        }
        string pendingTicket;
        string TicketKey => "Hindsight.UploadJob." + loader.ApiBaseUrl;
        string FilenameKey => TicketKey + ".Filename";
        string VideoKey => TicketKey + ".VideoId";
        string ClipKey => TicketKey + ".Clip";
        string filename;
        string activeVideoId, activeClip;
        double analysisStarted;
        bool analysisResumed;
        public bool IsBusy { get; private set; }
        public bool IsOpen => panel!=null&&panel.activeSelf;
        public void Open(){panel.SetActive(true);transform.SetAsLastSibling();FocusAction();}
        public string Status { get; private set; }
        public event Action<OriginalFilm> ReviewFilm;
        public event Action<OriginalFilm, string> FilmSaved;
        public string VideoId => activeVideoId;
        public string ReadyClip { get; private set; }
        public OriginalFilm SelectedFilm { get; private set; }
        bool destroyed;

#if UNITY_STANDALONE_OSX && !UNITY_EDITOR
        [DllImport("HindsightFilePicker")] static extern IntPtr HindsightChooseVideo();
        [DllImport("HindsightFilePicker")] static extern void HindsightFreePath(IntPtr path);
#endif
#if UNITY_STANDALONE_WIN && !UNITY_EDITOR
        [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
        class OpenFileName
        {
            public int size = Marshal.SizeOf<OpenFileName>();
            public IntPtr owner, instance;
            public string filter = "Video files\0*.mp4;*.mov;*.m4v;*.avi;*.mkv;*.webm\0All files\0*.*\0\0";
            public IntPtr customFilter;
            public int maxCustomFilter, filterIndex = 1;
            public IntPtr file;
            public int maxFile = 32768;
            public IntPtr fileTitle;
            public int maxFileTitle;
            public string initialDirectory, title = "Upload football footage";
            public int flags = 0x00080000 | 0x00001000 | 0x00000800 | 0x00000008; // Explorer, file/path must exist
            public short fileOffset, extensionOffset;
            public string defaultExtension;
            public IntPtr customData, hook;
            public string templateName;
            public IntPtr reserved;
            public int reserved2, flagsEx;
        }
        [DllImport("comdlg32.dll", CharSet = CharSet.Unicode, ExactSpelling = true, SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        static extern bool GetOpenFileNameW([In, Out] OpenFileName dialog);
#endif

        public void Init(PlayLoader playLoader)
        {
            loader = playLoader;
            Build();
            panel.SetActive(false);
            pendingTicket = PlayerPrefs.GetString(TicketKey, "");
            SetFilename(PlayerPrefs.GetString(FilenameKey, ""));
            activeVideoId=PlayerPrefs.GetString(VideoKey, "");activeClip=PlayerPrefs.GetString(ClipKey, "");
            resume.gameObject.SetActive(!string.IsNullOrEmpty(pendingTicket));
            if (!string.IsNullOrEmpty(pendingTicket)) ResumePending(false);
        }

        public void Toggle()
        {
            panel.SetActive(!panel.activeSelf);
            if (panel.activeSelf) { transform.SetAsLastSibling(); FocusAction(); }
        }

        void FocusAction() => (IsBusy ? hide : resume.gameObject.activeSelf ? resume : choose).Select();

        public bool IsAnalyzingClip(string clip,string videoId) => IsBusy &&
            ((!string.IsNullOrEmpty(activeVideoId)&&activeVideoId==videoId)||(!string.IsNullOrEmpty(clip)&&activeClip==clip));

        async Awaitable ResolveFilenameAsync()
        {
            if(!string.IsNullOrEmpty(filename)||string.IsNullOrEmpty(activeVideoId))return;
            using var request=UnityWebRequest.Get(loader.ApiBaseUrl+"/video/clips");
            try
            {
                await request.SendWebRequest();
                if(request.result!=UnityWebRequest.Result.Success)return;
                var clips=JsonUtility.FromJson<ClipLabels>(request.downloadHandler.text)?.clips;
                var clip=Array.Find(clips??Array.Empty<ClipLabel>(),c=>c.sourceVideoId==activeVideoId&&!string.IsNullOrEmpty(c.sourceFilename));
                if(clip!=null){SetFilename(clip.sourceFilename);SaveTicket(pendingTicket);}
            }
            catch(OperationCanceledException){throw;}
            catch(Exception){ /* A missing display label must not interrupt analysis. */ }
        }

        void SetFilename(string value)
        {
            filename=value ?? "";
            videoLabel.text=string.IsNullOrEmpty(filename)?"Your video will appear in Video uploads.":filename;
        }

        void Update()
        {
            if(elapsedLabel==null)return;
            watch.gameObject.SetActive(SelectedFilm != null || !string.IsNullOrEmpty(activeVideoId));
            if(!IsBusy||analysisStarted<=0){elapsedLabel.text="";return;}
            int seconds=Math.Max(0,(int)(DateTimeOffset.UtcNow.ToUnixTimeSeconds()-analysisStarted));
            elapsedLabel.text=$"Elapsed {seconds/60}:{seconds%60:00} · "+(analysisResumed?"Resumed saved analysis.":"Processing on this computer.");
        }

        static string ProgressMessage(Progress progress)
        {
            string stage=progress?.stage;
            string text=stage switch
            {
            "scan" => "Finding the plays in your video…",
            "detection" => "Finding players throughout the clip…",
            "calibration" => "Matching the video to the football field…",
            "roster" => "Separating teams and checking player identities…",
            "tracking" => "Following players and recovering missed positions…",
            "jerseys" => "Checking visible jersey numbers…",
            "ball" => "Checking the ball, throw and arrival…",
            _ => "Analyzing your video…"
            };
            if(stage=="tracking"&&progress?.message?.Contains("backward")==true)
                text="Checking earlier frames to recover missed players…";
            if(stage=="tracking"||stage=="detection")
            {
                var count=System.Text.RegularExpressions.Regex.Match(progress?.message??"",@"(\d+)/(\d+) frames");
                if(count.Success)text+=$"\n{count.Groups[1].Value} of {count.Groups[2].Value} frames in this step.";
            }
            return text;
        }

        void OnDestroy() => destroyed = true;

        void WatchOriginal()
        {
            var film = SelectedFilm;
            if (film == null && !string.IsNullOrEmpty(activeVideoId))
                film = new OriginalFilm { Id = activeVideoId, Name = string.IsNullOrEmpty(filename) ? VideoPlaySource.UploadName(activeVideoId) : filename,
                    Url = "/video/uploads/" + UnityWebRequest.EscapeURL(activeVideoId) + "/source" };
            if (film == null) return;
            panel.SetActive(false);
            ReviewFilm?.Invoke(film);
        }

        public void PickVideo()
        {
            string path = null;
#if UNITY_EDITOR
            path = UnityEditor.EditorUtility.OpenFilePanelWithFilters("Upload football footage", "", new[] { "Video", "mp4,mov,m4v,avi,mkv" });
#elif UNITY_STANDALONE_OSX
            IntPtr result = HindsightChooseVideo();
            if (result != IntPtr.Zero)
            {
                path = Marshal.PtrToStringUTF8(result);
                HindsightFreePath(result);
            }
#elif UNITY_STANDALONE_WIN
            var dialog = new OpenFileName{file=Marshal.AllocHGlobal(32768*2)};
            try{Marshal.WriteInt16(dialog.file,0);if(GetOpenFileNameW(dialog))path=Marshal.PtrToStringUni(dialog.file);}
            finally{Marshal.FreeHGlobal(dialog.file); }
#else
            SetStatus("Use the browser review desk to upload video on this platform.");
#endif
            if (!string.IsNullOrEmpty(path)) Upload(path);
        }

        public async void Reanalyze(string clip)
        {
            if(IsBusy)return;
            ShowQueue(null); ReadyClip = null; SelectedFilm = null;
            SetFilename(clip);activeClip=clip;activeVideoId="";analysisStarted=DateTimeOffset.UtcNow.ToUnixTimeSeconds();analysisResumed=false;
            panel.SetActive(true);transform.SetAsLastSibling();IsBusy=true;choose.interactable=false;
            resume.gameObject.SetActive(false);
            try
            {
                using var request=UnityWebRequest.PostWwwForm(loader.ApiBaseUrl+"/video/clips/"+UnityWebRequest.EscapeURL(clip)+"/reanalyze","");
                await request.SendWebRequest();Check(request);
                SaveTicket(JsonUtility.FromJson<RunTicket>(request.downloadHandler.text).jobId);
                cancel.gameObject.SetActive(true);await Poll(pendingTicket);
            }
            catch(OperationCanceledException){}
            catch(Exception error){if(!destroyed)SetStatus("Could not rebuild clip: "+error.Message);}
            finally{IsBusy=false;if(!destroyed){choose.interactable=true;cancel.gameObject.SetActive(false);resume.gameObject.SetActive(!string.IsNullOrEmpty(pendingTicket));}}
        }
        [Serializable] class RunTicket{public string jobId;}

        internal async void Upload(string path)
        {
            if (IsBusy) return;
            IsBusy = true;
            SetFilename(Path.GetFileName(path));analysisStarted=DateTimeOffset.UtcNow.ToUnixTimeSeconds();
            analysisResumed=false;
            ShowQueue(null); activeClip="";activeVideoId="";SelectedFilm = null;
            choose.interactable = false;
            resume.gameObject.SetActive(false);
            cancel.gameObject.SetActive(false);
            try
            {
                ReadyClip = null;
                var info = new FileInfo(path);
                // This provisional key also keeps notes accessible after a
                // failed upload when the same local recording is selected.
                SelectedFilm = new OriginalFilm
                {
                    Name = filename, LocalPath = info.FullName,
                    Id = "local-" + Hash128.Compute(info.FullName + "/" + info.Length + "/" + info.LastWriteTimeUtc.Ticks)
                };
                panel.SetActive(false);
                ReviewFilm?.Invoke(SelectedFilm);
                SetStatus("Connecting to local analysis…");
                var runtime = loader.GetComponent<DesktopRuntime>();
                if (runtime != null && runtime.Status?.backendReady != true && !await runtime.EnsureAsync(loader.ApiBaseUrl))
                    throw new IOException("Local analysis is offline. You can still review this file.");
                if (destroyed) return;
                SetStatus("Preparing upload…");
                string ticket;
                using (var body = await MultipartVideoUpload.CreateAsync(path, Application.temporaryCachePath, destroyCancellationToken))
                using (var request = new UnityWebRequest(loader.ApiBaseUrl + "/video/uploads", "POST"))
                {
                    request.uploadHandler = new UploadHandlerFile(body.Path);
                    request.downloadHandler = new DownloadHandlerBuffer();
                    request.SetRequestHeader("Content-Type", body.ContentType);
                    var operation = request.SendWebRequest();
                    while (!operation.isDone && !destroyed)
                    {
                        SetStatus($"Uploading video… {Mathf.Max(0f, request.uploadProgress):P0}");
                        await Awaitable.NextFrameAsync(destroyCancellationToken);
                    }
                    Check(request);
                    var response=JsonUtility.FromJson<UploadResponse>(request.downloadHandler.text);
                    ticket=response?.analysisJobId;activeVideoId=response?.videoId;
                    if (!string.IsNullOrEmpty(activeVideoId))
                    {
                        SelectedFilm.Url = response.sourceUrl;
                        string prior = SelectedFilm.Id;
                        SelectedFilm.Id = activeVideoId;
                        FilmSaved?.Invoke(SelectedFilm, prior);
                    }
                }
                if (string.IsNullOrEmpty(ticket)) throw new Exception("The API returned no automatic-analysis job.");
                SaveTicket(ticket);
                cancel.gameObject.SetActive(true);
                SetStatus("Finding plays and starting automatic tracking… You can hide this window while it runs.");
                await Poll(ticket);
            }
            catch (OperationCanceledException) { }
            catch (Exception error) { if (!destroyed) SetStatus("Could not finish: " + error.Message); }
            finally
            {
                IsBusy = false;
                if (!destroyed) { choose.interactable = true; cancel.gameObject.SetActive(false);
                    resume.gameObject.SetActive(!string.IsNullOrEmpty(pendingTicket)); }
            }
        }

        void SaveTicket(string ticket)
        {
            pendingTicket = ticket;
            if (string.IsNullOrEmpty(ticket))
            {PlayerPrefs.DeleteKey(TicketKey);PlayerPrefs.DeleteKey(FilenameKey);PlayerPrefs.DeleteKey(VideoKey);PlayerPrefs.DeleteKey(ClipKey);}
            else
            {PlayerPrefs.SetString(TicketKey,ticket);PlayerPrefs.SetString(FilenameKey,filename??"");PlayerPrefs.SetString(VideoKey,activeVideoId??"");PlayerPrefs.SetString(ClipKey,activeClip??"");}
            PlayerPrefs.Save();
        }

        async void ResumePending(bool retry)
        {
            if (IsBusy || string.IsNullOrEmpty(pendingTicket)) return;
            IsBusy = true; choose.interactable = false;
            ReadyClip = null;
            activeVideoId = PlayerPrefs.GetString(VideoKey, "");
            activeClip = PlayerPrefs.GetString(ClipKey, "");
            if (SelectedFilm?.Id != activeVideoId) SelectedFilm = null;
            SetFilename(PlayerPrefs.GetString(FilenameKey, ""));
            cancel.gameObject.SetActive(true); resume.gameObject.SetActive(false);
            try
            {
                // Let the normal startup initialization begin before resuming a
                // saved upload; loader ownership protects their ordering.
                await Awaitable.NextFrameAsync(destroyCancellationToken);
                if (retry)
                {
                    using var request = UnityWebRequest.PostWwwForm(loader.ApiBaseUrl + "/video/jobs/" + pendingTicket + "/retry", "");
                    await request.SendWebRequest(); Check(request);
                    SaveTicket(JsonUtility.FromJson<Job>(request.downloadHandler.text).id);
                }
                await Poll(pendingTicket);
            }
            catch (OperationCanceledException) { }
            catch (Exception error) { if (!destroyed) SetStatus("Could not finish: " + error.Message); }
            finally
            {
                IsBusy = false;
                if (!destroyed) { choose.interactable = true; cancel.gameObject.SetActive(false);
                    resume.gameObject.SetActive(!string.IsNullOrEmpty(pendingTicket)); }
            }
        }

        async void CancelAnalysis()
        {
            if (!IsBusy || string.IsNullOrEmpty(pendingTicket)) return;
            try
            {
                using var request = UnityWebRequest.PostWwwForm(loader.ApiBaseUrl + "/video/jobs/" + pendingTicket + "/cancel", "");
                await request.SendWebRequest(); Check(request);
                SetStatus("Stopping at the next analysis checkpoint…");
            }
            catch (Exception error) { if (!destroyed) SetStatus("Could not cancel: " + error.Message); }
        }

        async Awaitable Poll(string ticket)
        {
            int reconnects = 0;
            while (!destroyed)
            {
                Job job;
                bool reconnect = false;
                using (var request = UnityWebRequest.Get(loader.ApiBaseUrl + "/video/jobs/" + UnityWebRequest.EscapeURL(ticket)))
                {
                    await request.SendWebRequest();
                    reconnect = request.result == UnityWebRequest.Result.ConnectionError;
                    if (!reconnect) Check(request);
                    job = reconnect ? null : JsonUtility.FromJson<Job>(request.downloadHandler.text);
                }
                if (reconnect)
                {
                    // A cold bundled service can take longer than thirty seconds
                    // to start after an OS restart. Keep the saved job attached.
                    if (++reconnects > 90) throw new Exception("The backend is unavailable. Your ticket is saved; use Resume analysis when it returns.");
                    SetStatus("Reconnecting to analysis… Your job is saved.");
                    await Awaitable.WaitForSecondsAsync(2f, destroyCancellationToken); continue;
                }
                reconnects = 0;
                if (job == null) throw new Exception("The API returned an empty job.");
                if(job.started>0)analysisStarted=job.started;
                analysisResumed=job.attempt>1;
                if(!string.IsNullOrEmpty(job.videoId))activeVideoId=job.videoId;
                await ResolveFilenameAsync();
                ShowQueue(job.playQueue);
                if (job.state == "failed") throw new Exception(job.error ?? "Automatic analysis failed.");
                if (job.state == "cancelled")
                {
                    if (candidates.Length < 2) SaveTicket("");
                    ShowQueue(null);
                    SetStatus(string.IsNullOrEmpty(pendingTicket) ? "Analysis cancelled." :
                        "Analysis stopped. Resume to finish the remaining plays. Completed replays are in Videos.");
                    return;
                }
                if (job.state == "done")
                {
                    ResultPlay playable = Array.Find(job.result?.plays ?? Array.Empty<ResultPlay>(), p => p.hasTrack);
                    if(playable==null && job.result?.hasTrack==true)playable=new ResultPlay{clip=job.result.clip,hasTrack=true,analysisReady=job.result.analysisReady};
                    if (candidates.Length > 1 || Array.Exists(candidates, c => c.state == "film"))
                    {
                        ReadyClip = playable?.clip;
                        SaveTicket("");
                        int ready = Array.FindAll(candidates, c => c.state == "ready").Length;
                        int film = Array.FindAll(candidates, c => c.state == "film").Length;
                        SetStatus($"{ready} of {candidates.Length} shots have 3D replay. {film} have film-only tracking. Open Videos to review.");
                        return;
                    }
                    if (playable == null)
                    {
                        SaveTicket("");
                        var reasons = new List<string>();
                        foreach (var play in job.result?.plays ?? Array.Empty<ResultPlay>())
                            reasons.AddRange(play.problems ?? Array.Empty<string>());
                        throw new Exception(reasons.Count > 0 ? string.Join("; ", reasons) : "No field shot could be tracked from this video.");
                    }
                    // Never interrupt a coach marking up the original footage
                    // or reviewing another recording when tracking finishes.
                    ReadyClip = playable.clip;
                    SaveTicket("");
                    SetStatus(playable.analysisReady
                        ? "Replay ready. Show suggested play from the replay."
                        : "Replay ready. The clip lacks enough evidence for a model review; the replay lists the reasons.");
                    return;
                }
                string count = candidates.Length > 1 ?
                    $"{Array.FindAll(candidates,c=>c.state == "ready").Length} of {candidates.Length} ready. " : "";
                SetStatus(job.cancelRequested?"Stopping at the next analysis checkpoint…":count + ProgressMessage(job.progress));
                await Awaitable.WaitForSecondsAsync(candidates.Length>1 ? .65f : .25f, destroyCancellationToken);
            }
        }

        static void Check(UnityWebRequest request)
        {
            if (request.result != UnityWebRequest.Result.Success)
                throw new Exception($"{request.error}. {request.downloadHandler?.text}");
        }

        void SetStatus(string value)
        {
            Status = value;
            message.text = value;
        }

        void Build()
        {
            panel = new GameObject("Upload video", typeof(RectTransform));
            panel.transform.SetParent(transform, false);
            var rect = (RectTransform)panel.transform;
            rect.anchorMin = Vector2.zero; rect.anchorMax = Vector2.one;
            rect.offsetMin = rect.offsetMax = Vector2.zero;
            panel.AddComponent<Image>().color = UiStyle.Scrim;
            var box = ReviewUi.Panel(rect,"Upload panel",0,0,680,430);
            box.anchorMin = box.anchorMax = new Vector2(.5f, .5f);
            box.pivot=new Vector2(.5f,.5f);box.anchoredPosition=Vector2.zero;
            Label(box, "Upload football video", 26, new Vector2(24, -20), new Vector2(390, 44));
            watch = ReviewUi.Button(box, "Watch original", 454, 20, 202, 44, WatchOriginal);
            videoLabel=Label(box,"",22,new Vector2(24,-78),new Vector2(632,64));
            videoLabel.color=ReviewUi.Mint;videoLabel.overflowMode=TextOverflowModes.Ellipsis;
            message = Label(box, "Choose a video to watch, slow down, loop and annotate right away. Tracking runs in the background.\n\n" +
                "Close views and obstructed footage may lack usable field coordinates or pass evidence.",
                21, new Vector2(24, -152), new Vector2(632, 120));
            elapsedLabel=Label(box,"",17,new Vector2(24,-282),new Vector2(632,28));
            queueHint = Label(box,"Review the original while tracking runs. Ready clips appear in Videos.",17,new Vector2(24,-316),new Vector2(632,46));
            queueRow = ReviewUi.Rect(box,"Review queue",24,316,632,42);
            queuePrev = ReviewUi.Button(queueRow,"‹",0,0,48,42,()=>ShowQueue(candidates,-1));
            queueNext = ReviewUi.Button(queueRow,"›",58,0,48,42,()=>ShowQueue(candidates,1));
            queueLabel = ReviewUi.Text(queueRow,"",128,0,305,42,20,ReviewUi.Mint);
            queueLabel.alignment = TextAlignmentOptions.MidlineLeft;
            queueAction = ReviewUi.Button(queueRow,"Track next",442,0,190,42,SelectPlay,true);
            ShowQueue(null);
            choose = ReviewUi.Button(box,"Choose video…",24,368,192,42,PickVideo,true);
            resume = ReviewUi.Button(box,"Resume analysis",232,368,208,42,() => ResumePending(true));
            resume.gameObject.SetActive(false);
            cancel = ReviewUi.Button(box,"Cancel analysis",232,368,208,42,CancelAnalysis);
            cancel.gameObject.SetActive(false);
            hide=ReviewUi.Button(box,"Hide",488,368,168,42,Toggle);
        }

        static TextMeshProUGUI Label(Transform parent, string value, float size, Vector2 at, Vector2 dimensions)
        {
            var go = new GameObject(value, typeof(RectTransform)); go.transform.SetParent(parent, false);
            var r = (RectTransform)go.transform; r.anchorMin = r.anchorMax = r.pivot = new Vector2(0, 1);
            r.anchoredPosition = at; r.sizeDelta = dimensions;
            var text = go.AddComponent<TextMeshProUGUI>(); text.text = value; text.fontSize = size;
            text.color = UiStyle.Text; text.raycastTarget = false;text.richText=false;
            return text;
        }

        [Serializable] class ClipLabels { public ClipLabel[] clips; }
        [Serializable] class ClipLabel { public string sourceVideoId,sourceFilename; }
        [Serializable] class UploadResponse { public string analysisJobId,videoId,sourceUrl; }
        [Serializable] internal class QueuedPlay
        {
            public int number, startFrame, stopFrame;
            public double fps;
            public string state, clip;
            public bool nextUp;
        }
        [Serializable] class Job { public QueuedPlay[] playQueue; public string id; public string state; public string error,videoId; public double started; public int attempt; public bool cancelRequested; public Progress progress; public Result result; }
        [Serializable] class Progress { public string stage; public string message; }
        [Serializable] class Result { public string clip;public bool hasTrack,analysisReady; public ResultPlay[] plays; }
        [Serializable] class ResultPlay { public string clip; public bool hasTrack; public bool analysisReady; public string[] problems; }
    }
}
