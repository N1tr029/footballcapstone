using System;
using System.Collections.Generic;
using Hindsight.Cameras;
using Hindsight.Data;
using Hindsight.Playback;
using TMPro;
using UnityEngine;
using UnityEngine.Networking;
using UnityEngine.UI;

namespace Hindsight.UI
{
    public class ReviewWorkspace : MonoBehaviour
    {
        public Transform AppBar {get;private set;}
        public Transform ContextBar {get;private set;}
        PlayLoader loader;PlaybackController playback;CameraRig cameras;DesktopRuntime runtime;VideoUploadPanel uploader;SourcePreview preview;
        RectTransform home,settings,content,whatIfNotice;TextMeshProUGUI connection,setupText,teamText,countText,countHint,reviewText,reviewHeading,errorText,cameraHint;
        public bool IsWhatIfNoticeOpen => whatIfNotice != null && whatIfNotice.gameObject.activeSelf;
        TextMeshProUGUI libraryTitle,libraryIntro,libraryContext,libraryContextDetail;
        Button uploadsTab,dataTab,headerUploads,headerData,closeLibrary,allPlays,suggestedPlays,uploadAction;Button[] cameraButtons,cameraAdjustButtons;
        RectTransform cameraAdjustRoot,followPickerRoot;
        bool uploadWasBusy;
        UploadRow[] recordings = Array.Empty<UploadRow>();
        ClipRow[] tracked = Array.Empty<ClipRow>();
        Button filmAction;
        TextMeshProUGUI filmActionLabel;
        bool SameUpload => playback.Film != null && (playback.Film == uploader.SelectedFilm ||
            (!string.IsNullOrEmpty(uploader.VideoId) && uploader.VideoId == playback.Film.Id));
        string ReadyClip
        {
            get
            {
                if (playback.Film == null || preview.FilmOnly) return null;
                if (SameUpload && uploader.IsBusy) return uploader.ReadyAt(playback.CurrentFrame);
                string first = SameUpload ? uploader.ReadyClip : null;
                foreach (var row in tracked)
                {
                    if (row.sourceVideoId != playback.Film.Id) continue;
                    first ??= row.clip;
                    if (row.window is { Length: >= 2 } && playback.CurrentFrame >= row.window[0] &&
                        playback.CurrentFrame < row.window[1]) return row.clip;
                }
                return first;
            }
        }
        ClipRow SituationClip(string id, float frame)
        {
            if(string.IsNullOrEmpty(id))return null;
            foreach(var rows in new[]{tracked,repairs})
                foreach(var row in rows)
                    if(row.sourceVideoId==id && row.window is { Length: >= 2 } &&
                       frame>=row.window[0] && frame<row.window[1])return row;
            return null;
        }
        public string ClipAtPlayhead() => SituationClip(playback.Film?.Id,playback.CurrentFrame)?.clip;
        public FilmRead FilmReadAt(string id,float frame) => SituationClip(id,frame)?.filmRead;
        public string FilmStatus
        {
            get
            {
                if (!string.IsNullOrEmpty(Playlist?.NowPlaying)) return Playlist.NowPlaying;
                if (SameUpload && uploader.IsBusy)
                {
                    string status = uploader.Status ?? "Preparing analysis…";
                    int newline = status.IndexOf('\n');
                    return newline < 0 ? status : status.Substring(0, newline);
                }
                if (preview.FilmOnly) return "Following a person in this shot. Field position unavailable.";
                if (!string.IsNullOrEmpty(ReadyClip)) return "Replay ready. Switch to compare both views.";
                if (SameUpload && !string.IsNullOrEmpty(uploader.Status)) return "Tracking incomplete. The original remains available.";
                return "Original video  ·  Frame stepping, loops and notes available";
            }
        }
        PlayLoader.SourceKind libraryKind=PlayLoader.SourceKind.Video;
        public TeachingPlaylist Playlist { get; private set; }
        Button repsButton;
        TextMeshProUGUI repsTitle;
        public bool CanShowPlaylist => !uploader.IsOpen && !settings.gameObject.activeSelf && !IsWhatIfNoticeOpen;
        public bool IsNavigationOpen => Playlist?.IsOpen == true || IsWhatIfNoticeOpen || home.gameObject.activeSelf || settings.gameObject.activeSelf || uploader.IsOpen;
        ClipRow[] repairs=Array.Empty<ClipRow>();bool fetchingRepairs,suggestedOnly;
        Button review,setupButton,swapAngleButton;string filter="",lastError,setupError;bool busy;float refreshAt;string setupTicket;

        Button examplesTab, focusButton, labelsButton;
        TextMeshProUGUI focusContext;
        Button helpButton;
        Button[] layouts;
        RectTransform tools;
        public bool Focused {get; private set;}
        public SourcePreview Preview => preview;
        public bool HideTools => Focused || preview.Mode == SourcePreview.Layout.Footage;

        public void ToggleFocus()
        {
            if(!playback.CanPlay || IsNavigationOpen)return;
            Focused = !Focused;
            focusButton.GetComponentInChildren<TextMeshProUGUI>().text = Focused ? "Exit focus   F" : "Focus   F";
        }

        public void CycleLayout()
        {
            if(preview.Available)preview.SetLayout((SourcePreview.Layout)(((int)preview.Mode + 1) % 3));
        }

        public void RevealReconstruction()
        {
            if(preview.Mode == SourcePreview.Layout.Footage) preview.SetLayout(SourcePreview.Layout.Split);
        }

        public void FitTools(float height)
        {
            tools.gameObject.SetActive(!HideTools);
            tools.localScale = Vector3.one * Mathf.Clamp((height - 98) / 820f, .6f, 1);
            ((RectTransform)ContextBar).sizeDelta = new Vector2(HideTools ? -36 : -406,84);
        }

        public void Init(PlayLoader l,PlaybackController p,CameraRig rig,VideoUploadPanel upload)
        {
            loader=l;playback=p;cameras=rig;uploader=upload;runtime=l.GetComponent<DesktopRuntime>()??l.gameObject.AddComponent<DesktopRuntime>();
            foreach(var camera in new[]{cameras.TopDown,cameras.Broadcast,cameras.Follow})camera.rect=new Rect(0,.21f,.8f,.60f); // height is refit to the UI by PlaybackHud.LateUpdate
            var bar=ReviewUi.Panel(transform,"Application navigation",0,0,1920,72,ReviewUi.Ink);
            AppBar=bar;bar.anchorMin=new Vector2(0,1);bar.anchorMax=Vector2.one;bar.sizeDelta=new Vector2(0,72);
            ReviewUi.Text(bar,"HINDSIGHT",26,19,190,36,25,ReviewUi.Mint);
            headerUploads=ReviewUi.Button(bar,"Videos",212,14,110,44,OpenMyVideos);
            headerData=ReviewUi.Button(bar,"Data",332,14,98,44,OpenData);
            layouts=new[]{
                ReviewUi.Button(bar,"Footage",480,14,134,44,()=>preview.SetLayout(SourcePreview.Layout.Footage)),
                ReviewUi.Button(bar,"Split view",624,14,134,44,()=>preview.SetLayout(SourcePreview.Layout.Split)),
                ReviewUi.Button(bar,"3D replay",768,14,134,44,()=>preview.SetLayout(SourcePreview.Layout.Replay))};
            filmAction = ReviewUi.Button(bar, "Analysis progress", 480,14,422,44, FilmAction);
            filmActionLabel = filmAction.GetComponentInChildren<TextMeshProUGUI>();
            filmAction.gameObject.SetActive(false);
            focusButton=ReviewUi.Button(bar,"Focus   F",924,14,154,44,ToggleFocus);
            repsButton = ReviewUi.Button(bar,"Reps   T",1090,14,128,44,() => Playlist.Open());
            repsTitle = repsButton.GetComponentInChildren<TextMeshProUGUI>();
            repsTitle.fontSize = 18;
            connection=ReviewUi.Text(bar,"Connecting…",1240,24,240,28,15,UiStyle.TextMuted);
            uploadAction=ReviewUi.Button(bar,"Upload video",0,14,180,44,OpenUpload,true);Right(uploadAction,210);
            helpButton=ReviewUi.Button(bar,"Settings & help",0,14,170,44,OpenHelp);
            Right(helpButton,24);
            focusContext=ReviewUi.Text(bar,"",1100,12,0,48,18,ReviewUi.Mint);
            focusContext.rectTransform.anchorMax = Vector2.one;
            focusContext.rectTransform.sizeDelta = new Vector2(-1124,48);
            focusContext.alignment = TextAlignmentOptions.MidlineRight;
            focusContext.textWrappingMode = TextWrappingModes.NoWrap;
            focusContext.enableAutoSizing=true;focusContext.fontSizeMin=13;focusContext.fontSizeMax=18;
            var contextBar=ReviewUi.Panel(transform,"Current game and clip",18,86,1494,84);
            contextBar.anchorMin=new Vector2(0,1);contextBar.anchorMax=Vector2.one;
            contextBar.sizeDelta=new Vector2(-406,84);ContextBar=contextBar;

            var panel=tools=ReviewUi.Panel(transform,"Replay tools",0,88,350,820);
            panel.anchorMin=panel.anchorMax=panel.pivot=Vector2.one;panel.anchoredPosition=new Vector2(-18,-88);
            ReviewUi.Text(panel,"CAMERA VIEW",22,20,140,28,16,ReviewUi.Mint);
            cameraButtons=new[]{
                ReviewUi.Button(panel,"Overhead",22,58,145,42,()=>cameras.SetView(CameraRig.View.TopDown)),
                ReviewUi.Button(panel,"Sideline",183,58,145,42,()=>cameras.SetView(CameraRig.View.Broadcast)),
                ReviewUi.Button(panel,"Player POV",22,112,145,42,()=>cameras.SetView(CameraRig.View.FirstPerson)),
                ReviewUi.Button(panel,"Follow player",183,112,145,42,()=>cameras.SetView(CameraRig.View.ThirdPerson)),
                ReviewUi.Button(panel,"Behind offense",173,9,155,40,()=>cameras.SetView(CameraRig.View.Offense))};
            foreach (var b in cameraButtons) b.GetComponentInChildren<TextMeshProUGUI>().fontSize = 18;
            cameraAdjustRoot=ReviewUi.Rect(panel,"Camera pan and zoom",22,162,306,84);
            cameraAdjustButtons=new[]
            {
                ReviewUi.Button(cameraAdjustRoot,"↑",34,0,34,28,()=>cameras.PanVertical(1)),
                ReviewUi.Button(cameraAdjustRoot,"←",0,28,34,28,()=>cameras.PanHorizontal(-1)),
                ReviewUi.Button(cameraAdjustRoot,"↓",34,56,34,28,()=>cameras.PanVertical(-1)),
                ReviewUi.Button(cameraAdjustRoot,"→",68,28,34,28,()=>cameras.PanHorizontal(1)),
                ReviewUi.Button(cameraAdjustRoot,"− Zoom",112,24,90,36,()=>cameras.Zoom(-1)),
                ReviewUi.Button(cameraAdjustRoot,"Zoom +",210,24,96,36,()=>cameras.Zoom(1))
            };
            foreach(var button in cameraAdjustButtons)button.GetComponentInChildren<TextMeshProUGUI>().fontSize=button.GetComponentInChildren<TextMeshProUGUI>().text.Contains("Zoom")?14:18;
            swapAngleButton=ReviewUi.Button(panel,"Swap angle",22,254,306,36,()=>cameras.SwapSidelineAngle());
            followPickerRoot=ReviewUi.Rect(panel,"Choose player",22,254,306,38);
            followPickerRoot.gameObject.AddComponent<FollowPicker>().Init(playback,cameras,22);
            cameraHint=ReviewUi.Text(panel,"",22,298,305,42,17,UiStyle.TextMuted);
            reviewHeading=ReviewUi.Text(panel,"SUGGESTED PLAY",22,352,305,28,16,ReviewUi.Mint);
            reviewText=ReviewUi.Text(panel,"Choose a play to see its suggestion status.",22,392,305,112,19,UiStyle.TextMuted);
            review=ReviewUi.Button(panel,"Show suggested play",22,516,306,48,ShowCurrentWhatIf,true);
            ReviewUi.Button(panel,"Explore other what-ifs",22,576,306,44,OpenExplore);
            var trackingButton=ReviewUi.Button(panel,"Tracking info",22,638,178,38,ShowEvidence);
            trackingButton.GetComponentInChildren<TextMeshProUGUI>().fontSize=17;
            labelsButton=ReviewUi.Button(panel,"Labels",214,638,114,38,cameras.ToggleLabels);
            labelsButton.GetComponentInChildren<TextMeshProUGUI>().fontSize = 16;
            teamText=ReviewUi.Text(panel,"",22,692,180,72,18);
            countText=ReviewUi.Text(panel,"",204,684,120,32,22);
            countHint=ReviewUi.Text(panel,"",22,764,305,24,15,UiStyle.TextMuted);
            countHint.enableAutoSizing=true;countHint.fontSizeMin=12;countHint.fontSizeMax=15;
            errorText=ReviewUi.Text(panel,"",22,790,305,22,13,new Color(1,.6f,.5f));
            BuildHome();BuildSettings();
            var previewRoot=new GameObject("Source preview",typeof(RectTransform));previewRoot.transform.SetParent(transform,false);
            var rect=(RectTransform)previewRoot.transform;rect.anchorMin=Vector2.zero;rect.anchorMax=Vector2.one;rect.sizeDelta=Vector2.zero;
            previewRoot.transform.SetAsFirstSibling();preview=previewRoot.AddComponent<SourcePreview>();preview.Init(loader,playback);
            Playlist = gameObject.AddComponent<TeachingPlaylist>();
            Playlist.Init(this, playback, loader, uploader);
            uploader.ReviewFilm += Watch;
            loader.IndexChanged+=RefreshList;loader.PlayLoaded+=OnPlay;loader.LoadFailed+=OnError;runtime.Changed+=RefreshRuntime;
            setupTicket=PlayerPrefs.GetString("Hindsight.SetupTicket","");home.gameObject.SetActive(true);RefreshList();RefreshRuntime();
        }
        static void Right(Button button,float right)
        {var r=(RectTransform)button.transform;r.anchorMin=r.anchorMax=r.pivot=Vector2.one;r.anchoredPosition=new Vector2(-right,-14);}

        void BuildHome()
        {
            home=ReviewUi.Panel(transform,"Review library",0,0,1920,1080,new Color32(9,17,24,253));
            home.anchorMin=Vector2.zero;home.anchorMax=Vector2.one;home.offsetMin=home.offsetMax=Vector2.zero;
            var box=ReviewUi.Panel(home,"Library",0,0,1260,820);box.anchorMin=box.anchorMax=box.pivot=new Vector2(.5f,.5f);box.anchoredPosition=Vector2.zero;
            var navigation=ReviewUi.Panel(box,"Library sections",0,0,264,820,ReviewUi.Ink);
            ReviewUi.Text(navigation,"HINDSIGHT",26,30,220,40,27,ReviewUi.Mint);
            ReviewUi.Text(navigation,"YOUR REVIEW LIBRARY",26,82,220,28,14,UiStyle.TextMuted);
            uploadsTab=ReviewUi.Button(navigation,"Video uploads",24,148,216,50,OpenMyVideos);
            dataTab=ReviewUi.Button(navigation,"Data",24,212,216,50,OpenData);
            ReviewUi.Button(navigation,"+ Upload video",24,294,216,48,OpenUpload,true);
            ReviewUi.Button(navigation,"Teaching playlist",24,354,216,48,()=>Playlist.Open());
            ReviewUi.Text(navigation,"FILM STUDY",26,416,212,26,15,ReviewUi.Mint);
            examplesTab=ReviewUi.Button(navigation,"Sample replays",24,456,216,50,()=>OpenLibrary(PlayLoader.SourceKind.VideoExamples));
            ReviewUi.Text(navigation,"Explore tracked plays from example footage in 3D.",26,530,212,110,18,UiStyle.TextMuted);
            ReviewUi.Button(navigation,"Settings & help",24,732,216,46,OpenHelp);
            libraryTitle=ReviewUi.Text(box,"Video uploads",302,30,740,48,34,ReviewUi.Mint);
            libraryIntro=ReviewUi.Text(box,"",302,88,912,50,21,UiStyle.TextMuted);
            closeLibrary=ReviewUi.Button(box,"Close",1104,30,124,44,CloseHome);
            var context=ReviewUi.Panel(box,"Collection",302,154,912,82,new Color32(32,49,62,255));
            libraryContext=ReviewUi.Text(context,"",20,10,870,32,23);
            libraryContextDetail=ReviewUi.Text(context,"",20,46,870,26,16,UiStyle.TextMuted);
            var input=ReviewUi.Panel(box,"Search",302,252,590,48,new Color32(35,51,63,255));
            var search=input.gameObject.AddComponent<TMP_InputField>();
            var text=ReviewUi.Text(input,"",14,4,562,40,20);var placeholder=ReviewUi.Text(input,"Search games, videos or plays…",14,4,562,40,19,UiStyle.TextMuted);
            search.textViewport=input;search.textComponent=text;search.placeholder=placeholder;search.onValueChanged.AddListener(value=>{filter=value;RefreshList();});
            allPlays=ReviewUi.Button(box,"All plays",906,252,132,48,()=>{suggestedOnly=false;RefreshList();});
            suggestedPlays=ReviewUi.Button(box,"Suggested",1050,252,164,48,()=>{suggestedOnly=true;RefreshList();});
            var viewport=ReviewUi.Panel(box,"Plays and clips",302,320,912,420,new Color32(15,26,35,255));viewport.gameObject.AddComponent<RectMask2D>();
            var scroll=viewport.gameObject.AddComponent<ScrollRect>();scroll.horizontal=false;scroll.movementType=ScrollRect.MovementType.Clamped;
            content=ReviewUi.Rect(viewport,"Replay list",0,0,912,420);content.anchorMin=new Vector2(0,1);content.anchorMax=Vector2.one;scroll.viewport=viewport;scroll.content=content;
            ReviewUi.Text(box,"Select a play or clip. Press Space to play and the arrow keys to step through it.",302,764,912,32,17,UiStyle.TextMuted);
        }
        void BuildSettings()
        {
            settings=ReviewUi.Panel(transform,"Settings and help",0,0,1920,1080,new Color32(9,17,24,250));
            settings.anchorMin=Vector2.zero;settings.anchorMax=Vector2.one;settings.offsetMin=settings.offsetMax=Vector2.zero;
            var box=ReviewUi.Panel(settings,"Help",0,0,850,700);box.anchorMin=box.anchorMax=box.pivot=new Vector2(.5f,.5f);box.anchoredPosition=Vector2.zero;
            ReviewUi.Text(box,"Settings & help",32,26,650,52,34,ReviewUi.Mint);ReviewUi.Button(box,"Close",686,30,130,44,CloseHelp);
            ReviewUi.Text(box,"Review an upload immediately. Pause to draw or save notes. When tracking finishes, open the synchronized replay. V changes the layout. F hides tools.\n\nSelect a player from the sideline or overhead view to inspect their path. Set a loop with I and O, then clear it with X.\n\nData and sample replays use tracking only. Player poses and contact are reconstructed. Suggested plays are model estimates.",32,96,780,264,21);
            setupText=ReviewUi.Text(box,"Checking analysis setup…",32,370,780,76,21,UiStyle.TextMuted);
            setupButton=ReviewUi.Button(box,"Set up analysis",32,462,780,48,Setup,true);
            ReviewUi.Button(box,"Try an example video",32,528,780,46,()=>{settings.gameObject.SetActive(false);OpenLibrary(PlayLoader.SourceKind.VideoExamples);});
            ReviewUi.Text(box,"Space: play/pause · arrows: frame by frame · S: original / suggested\nL: library · U: upload · H: help · C: camera · Esc: close",32,630,780,64,18,UiStyle.TextMuted);
            settings.gameObject.SetActive(false);
        }
        public void OpenHome()=>OpenLibrary(loader.CurrentPlay==null?PlayLoader.SourceKind.Video:loader.CurrentKind);
        public void OpenMyVideos()=>OpenLibrary(PlayLoader.SourceKind.Video);
        public void OpenData()=>OpenLibrary(runtime.Status?.backendReady==true?PlayLoader.SourceKind.Backend:PlayLoader.SourceKind.StreamingAssets);
        void OpenLibrary(PlayLoader.SourceKind kind)
        {
            if(loader.IsLoading||busy||Playlist.IsOpen)return;
            if(playback.CanPlay)playback.Scrub(playback.CurrentFrame);
            libraryKind=kind;home.gameObject.SetActive(true);home.SetAsLastSibling();
            if (kind == PlayLoader.SourceKind.Video && playback.Film != null) RefreshList();
            else if (loader.CurrentKind != kind || loader.Index == null) Switch(kind);
            else RefreshList();
            RefreshRepairs();
        }
        void CloseHome(){if(playback.Film!=null || loader.CurrentPlay!=null)home.gameObject.SetActive(false);}
        public void OpenHelp(){if(playback.CanPlay)playback.Scrub(playback.CurrentFrame);settings.gameObject.SetActive(true);settings.SetAsLastSibling();RefreshRuntime();}
        void CloseHelp(){settings.gameObject.SetActive(false);}
        public void OpenUpload()
        {
            if(playback.Film==null && playback.CanPlay)playback.Scrub(playback.CurrentFrame);
            home.gameObject.SetActive(false);settings.gameObject.SetActive(false);uploader.Open();
        }
        async void Switch(PlayLoader.SourceKind source)
        {
            if(busy||loader.IsLoading)return;busy=true;libraryKind=source;RefreshList();
            try
            {
                if(source!=PlayLoader.SourceKind.StreamingAssets&&runtime.Status?.backendReady!=true)
                {libraryIntro.text="Analysis is reconnecting. Data is available offline; check Settings & help.";return;}
                await loader.SwitchSourceAsync(source);RefreshList();RefreshRepairs();
            }
            finally{busy=false;}
        }
        void RefreshList()
        {
            if(content==null || !home.gameObject.activeSelf)return;
            foreach(Transform child in content)Destroy(child.gameObject);
            bool uploads=libraryKind==PlayLoader.SourceKind.Video;
            bool example=libraryKind==PlayLoader.SourceKind.VideoExamples;
            bool data=!uploads&&!example;
            libraryTitle.text=uploads?"Video uploads":example?"Example videos":"Data";
            libraryIntro.text=uploads?"Your uploaded videos and the clips created from each one.":example?"Try video analysis with example footage. Your uploads stay separate.":"Choose a game and review plays from its tracking data.";
            closeLibrary.interactable=playback.Film!=null||loader.CurrentPlay!=null;
            SelectTab(uploadsTab,uploads);SelectTab(dataTab,data);SelectTab(examplesTab,example);
            allPlays.gameObject.SetActive(data);suggestedPlays.gameObject.SetActive(data);SelectTab(allPlays,!suggestedOnly);SelectTab(suggestedPlays,suggestedOnly);
            bool current=loader.CurrentKind==libraryKind;
            libraryContext.text=data?(current?loader.CurrentCollection:"Opening game…"):example?"Example footage":"Uploaded videos";
            var sources=new HashSet<string>();if(current)foreach(var entry in loader.Plays)sources.Add(entry.sourceId??entry.sourceName??entry.id);
            if(uploads)
            {
                foreach(var film in recordings) sources.Add(film.videoId);
                foreach(var row in tracked) sources.Add(string.IsNullOrEmpty(row.sourceVideoId) ? row.clip : row.sourceVideoId);
            }
            if(uploads)foreach(var clip in repairs)sources.Add(string.IsNullOrEmpty(clip.sourceVideoId)?clip.clip:clip.sourceVideoId);
            int readyCount = current ? loader.Plays.Count : 0;
            if (uploads) foreach (var row in tracked)
                if (!current || !Array.Exists(loader.Index?.plays ?? Array.Empty<PlayIndexEntry>(), entry => entry.id == row.clip)) readyCount++;
            int analyzing=Array.FindAll(repairs,c=>uploader.IsAnalyzingClip(c.clip,c.sourceVideoId)).Length;
            string pendingDetail=analyzing>0?$"{analyzing} analyzing · {repairs.Length-analyzing} awaiting tracking":$"{repairs.Length} awaiting tracking";
            libraryContextDetail.text=data?(current?$"{loader.Plays.Count} plays · Game {loader.Index?.gameId}":"Loading tracking data…"):example?"Select an example clip below":$"{Plural(sources.Count,"video")} · {Plural(readyCount,"ready clip")} · {pendingDetail}";
            float y=0;string lastSource=null;int shown=0;
            if (uploads)
            {
                foreach (var recording in recordings)
                {
                    string id = recording.videoId;
                    string label = string.IsNullOrEmpty(recording.filename) ? VideoPlaySource.UploadName(id) : recording.filename;
                    if (!string.IsNullOrEmpty(filter) && label.IndexOf(filter,StringComparison.OrdinalIgnoreCase)<0) continue;
                    bool processing = uploader.IsAnalyzingClip(null, id);
                    var row = ReviewUi.Button(content, "", 10, y+4,884,78, () => WatchUpload(id, label));
                    ReviewUi.Text(row.transform, ReviewUi.Safe(label),16,8,646,28,21);
                    ReviewUi.Text(row.transform, processing ? "Original footage  ·  Tracking in progress" : "Original footage  ·  Full recording",16,42,646,27,16,UiStyle.TextMuted);
                    ReviewUi.Text(row.transform,"Watch original",676,24,192,32,18,ReviewUi.Mint);
                    y+=90;shown++;
                }
                // A job can finish after the library index was loaded. Expose
                // its new clips without changing the coach's active selection.
                foreach (var row in tracked)
                {
                    if (current && Array.Exists(loader.Index?.plays ?? Array.Empty<PlayIndexEntry>(), entry => entry.id == row.clip)) continue;
                    string title = row.displayTitle ?? row.clip;
                    if (!string.IsNullOrEmpty(filter) && title.IndexOf(filter,StringComparison.OrdinalIgnoreCase)<0) continue;
                    var button = ReviewUi.Button(content, "",10,y+4,884,78,()=>OpenReady(row.clip));
                    ReviewUi.Text(button.transform, ReviewUi.Safe(title),16,8,646,28,21);
                    ReviewUi.Text(button.transform, "Reconstructed replay",16,42,646,27,16,UiStyle.TextMuted);
                    ReviewUi.Text(button.transform, "Open replay",676,24,192,32,18,ReviewUi.Mint);
                    y+=90;shown++;
                }
            }
            if(current)for(int i=0;i<loader.Plays.Count;i++)
            {
                int index=i;var entry=loader.Plays[i];string title=entry.description??entry.id;
                string searchText=title+" "+entry.sourceName+" "+entry.clipLabel+" "+entry.playId+" "+loader.CurrentCollection;
                if(!string.IsNullOrEmpty(filter)&&searchText.IndexOf(filter,StringComparison.OrdinalIgnoreCase)<0)continue;
                if(data&&suggestedOnly&&!loader.HasSuggested(entry.id)&&loader.ReviewWithoutReplay(entry.id)==null)continue;
                if(!data&&(entry.sourceId??entry.sourceName)!=lastSource)
                {
                    lastSource=entry.sourceId??entry.sourceName;ReviewUi.Text(content,ReviewUi.Safe(entry.sourceName??"Video"),16,y+10,866,30,20,ReviewUi.Mint);y+=52;
                }
                var button=ReviewUi.Button(content,"",10,y+4,884,78,()=>Choose(index));
                if(entry.id==loader.CurrentRecordedId)button.GetComponent<Image>().color=new Color32(40,71,72,255);
                string heading=data?$"Play {entry.playId}  ·  Q{entry.quarter} {entry.gameClock}":entry.clipLabel??title;
                string detail=data?title:example?"Example video · Reconstructed replay":"Uploaded video · Reconstructed replay";
                ReviewUi.Text(button.transform,ReviewUi.Safe(heading),16,8,628,28,21);
                ReviewUi.Text(button.transform,ReviewUi.Safe(detail),16,42,628,27,16,UiStyle.TextMuted);
                ReviewUi.Text(button.transform,loader.HasSuggested(entry.id)?"Suggested ready":loader.ReviewWithoutReplay(entry.id)!=null?"Suggestion ready":loader.OriginalTargetSupported(entry.id)?"Original supported":"Replay available",664,24,204,32,16,loader.HasSuggested(entry.id)||loader.ReviewWithoutReplay(entry.id)!=null?ReviewUi.Mint:UiStyle.TextMuted);
                y+=90;shown++;
            }
            if(uploads)foreach(var clip in repairs)
            {
                string name=clip.clip;string title=string.IsNullOrEmpty(clip.displayTitle)?name:clip.displayTitle;
                if(!string.IsNullOrEmpty(filter)&&title.IndexOf(filter,StringComparison.OrdinalIgnoreCase)<0)continue;
                string parentId=string.IsNullOrEmpty(clip.sourceVideoId)?name:clip.sourceVideoId;
                bool inProgress=uploader.IsAnalyzingClip(name,clip.sourceVideoId);
                if(parentId!=lastSource){lastSource=parentId;ReviewUi.Text(content,ReviewUi.Safe(string.IsNullOrEmpty(clip.sourceFilename)?VideoPlaySource.UploadName(parentId):clip.sourceFilename),16,y+10,866,30,20,ReviewUi.Mint);y+=52;}
                var card=ReviewUi.Panel(content,"Clip awaiting tracking",10,y+4,884,78);
                ReviewUi.Text(card,ReviewUi.Safe(title),16,6,468,30,20);ReviewUi.Text(card,clip.hasFilmTracks?"Film only · Follow detected people":inProgress?"Analyzing automatically…":"Tracking needed",16,42,468,25,16,UiStyle.TextMuted);
                ReviewUi.Button(card,clip.hasFilmTracks?"Follow on film":"Watch",500,16,164,46,()=> {
                    if (!string.IsNullOrEmpty(clip.sourceVideoId) && clip.window is { Length: >= 2 })
                        WatchShot(clip.sourceVideoId, clip.sourceFilename, name, clip.window[0], clip.window[1], clip.hasFilmTracks);
                    else if (!string.IsNullOrEmpty(clip.sourceVideoId)) WatchUpload(clip.sourceVideoId, clip.sourceFilename);
                    else Watch(new OriginalFilm {Id="clip-"+name,Name=title, Url="/video/clips/"+UnityWebRequest.EscapeURL(name)+"/source-preview.mp4"});
                });
                var analyze=ReviewUi.Button(card,inProgress?"View progress":"Analyze",678,16,190,46,()=>{if(inProgress){OpenUpload();return;}if(runtime.Status?.analysisReady!=true){OpenHelp();return;}home.gameObject.SetActive(false);uploader.Reanalyze(name);});
                analyze.interactable=!uploader.IsBusy||inProgress;y+=90;shown++;
            }
            content.sizeDelta=new Vector2(0,Mathf.Max(420,y+8));
            if(shown==0)ReviewUi.Text(content,loader.IsLoading||loader.Index==null||!current?"Opening your library…":!string.IsNullOrEmpty(filter)?"No matching plays or clips.":uploads?(uploader.IsBusy?"Analyzing your video…\nIts clips will appear here automatically.":"No uploaded videos yet.\nChoose + Upload video to get started."):suggestedOnly?"No suggested plays are available for this game.":"No plays are available.",24,32,850,140,24,UiStyle.TextMuted);
        }
        static string Plural(int count,string label)=>count+" "+label+(count==1?"":"s");
        static void SelectTab(Button button,bool selected)
        {
            button.GetComponent<Image>().color=selected?ReviewUi.Mint:new Color32(41,60,74,255);
            var text=button.GetComponentInChildren<TextMeshProUGUI>();text.color=selected?ReviewUi.Ink:UiStyle.Text;text.fontStyle=selected?FontStyles.Bold:FontStyles.Normal;
        }
        public void Watch(OriginalFilm film)
        {
            home.gameObject.SetActive(false);
            settings.gameObject.SetActive(false);
            CloseWhatIfNotice();
            lastError = null;
            if (playback.Film == null || film.Id != playback.Film.Id || film.LocalPath != playback.Film.LocalPath) preview.OpenFilm(film);
        }

        void WatchUpload(string id, string name)
        {
            if (playback.Film?.Id == id) { CloseHome(); return; }
            if (uploader.SelectedFilm?.Id == id && System.IO.File.Exists(uploader.SelectedFilm.LocalPath))
            {
                Watch(uploader.SelectedFilm);
                return;
            }
            Watch(new OriginalFilm { Id = id, Name = string.IsNullOrEmpty(name) ? VideoPlaySource.UploadName(id) : name,
                Url = "/video/uploads/" + UnityWebRequest.EscapeURL(id) + "/source" });
        }

        internal void WatchShot(string id, string name, string clip, int start, int stop, bool follow)
        {
            WatchUpload(id, name);
            preview.OpenShot(clip, start, stop, follow);
        }

        void FilmAction()
        {
            if (ReadyClip != null) OpenReady(ReadyClip);
            else if (SameUpload || uploader.IsBusy) OpenUpload();
            else OpenMyVideos();
        }

        internal async void OpenReady(string clip)
        {
            if (loader.IsLoading) return;
            try
            {
                await loader.OpenUploadedClipAsync(clip);
                if (this != null) CloseHome();
            }
            catch (Exception e) { if (this != null) lastError = e.Message; }
        }

        async void RefreshRepairs()
        {
            if(fetchingRepairs||runtime.Status?.backendReady!=true)return;fetchingRepairs=true;
            try
            {
                using (var videos = UnityWebRequest.Get(loader.ApiBaseUrl+"/video/uploads"))
                {
                    await videos.SendWebRequest();
                    if (this == null) return;
                    if (videos.result == UnityWebRequest.Result.Success)
                    {
                        recordings = JsonUtility.FromJson<UploadRows>(videos.downloadHandler.text)?.videos ?? Array.Empty<UploadRow>();
                        RefreshList();
                    }
                }
                using var request=UnityWebRequest.Get(loader.ApiBaseUrl+"/video/clips");await request.SendWebRequest();Check(request);
                if (this == null) return;
                AcceptClips(request.downloadHandler.text);
            }
            catch(Exception){repairs=Array.Empty<ClipRow>();}
            finally{fetchingRepairs=false;}
        }
        [Serializable] class UploadRows{public UploadRow[] videos;}
        [Serializable] class UploadRow{public string videoId,filename;}
        [Serializable] class ClipRows{public ClipRow[] clips;}
        internal ClipRow[] AcceptClips(string json)
        {
            var rows=JsonUtility.FromJson<ClipRows>(json)?.clips??Array.Empty<ClipRow>();
            tracked=Array.FindAll(rows,c=>c.hasTrack);
            repairs=Array.FindAll(rows,c=>!c.hasTrack);
            RefreshList();
            return rows;
        }
        [Serializable] internal class ClipRow{public FilmRead filmRead;public string clip,displayTitle,sourceVideoId,sourceFilename;public int[] window;public bool hasTrack,hasRawTrack,hasFilmTracks;}
        async void Choose(int index)
        {
            if(loader.IsLoading)return;
            if(index!=loader.CurrentIndex || loader.CurrentSuggestedId!=null)await loader.LoadAtAsync(index);
            if(index==loader.CurrentIndex)CloseHome();
        }
        void OnError(string message){lastError=message;}
        void OnPlay(PlayData play)
        {
            CloseWhatIfNotice();lastError=null;
            if(play==null){teamText.text="Choose a video to review.";countText.text="—";RefreshList();RefreshRepairs();return;}

            lastError=null;var groups=new SortedDictionary<string,List<PlayerInfo>>(StringComparer.OrdinalIgnoreCase);
            foreach(var player in play.players){string club=player.club??"unknown";if(!groups.ContainsKey(club))groups[club]=new();groups[club].Add(player);}
            string teams="";
            foreach(var pair in groups)
            {
                var kit=TeamColors.ForPlayer(pair.Value[0],play);string name=pair.Key=="teamA"?"Team A":pair.Key=="teamB"?"Team B":pair.Key=="unknown"?"Unassigned":pair.Key;
                teams+=$"<color=#{ColorUtility.ToHtmlStringRGB(Color.Lerp(kit.Jersey,Color.white,.4f))}>{ReviewUi.Safe(name)}</color>  <b>{pair.Value.Count}</b>\n";
            }
            teamText.text=teams;RefreshList();if(loader.CurrentKind==PlayLoader.SourceKind.Video)RefreshRepairs();
        }
        static string Blocker(PlayData play)
        {
            if(play.analysisReady)return play.analysisMode == "spatial"
                ? "Review the space around the carrier and the available lanes."
                : "Review the throw and compare the model’s receiver choice.";
            string all=string.Join(" ",play.analysisBlockers??Array.Empty<string>()).ToLowerInvariant();
            if(play.trackingQuality?.cameraWarnings?.Length > 0)
                return "Field alignment is uncertain. Check the original footage before comparing spacing.";
            if(all.Contains("team")||all.Contains("role")||all.Contains("identity"))return "Team sides or player identities are not clear enough yet. The replay is still available.";
            if(all.Contains("carrier"))return "The ball carrier could not be tracked consistently. The replay is still available.";
            if(all.Contains("field")||all.Contains("coordinate")||all.Contains("registration"))return "The field view could not be measured reliably enough to compare space.";
            if(all.Contains("ball")||all.Contains("throw"))return "There is not enough reliable ball or carrier evidence for a suggestion.";
            return "Tracking needs a clearer team view or decision point before the model can suggest a change.";
        }
        static string SuggestionSummary(PlayTimeline timeline)
        {
            if(timeline.Play.scenario!=null && !string.IsNullOrEmpty(timeline.Play.scenario.title))
                return ReviewUi.Safe(timeline.Play.scenario.title)+"\nIllustration; reactions and outcomes are not predicted.";
            var recommendation=timeline.Play.recommendation;
            if(recommendation?.method=="short_motion_spatial_review")
                return ReviewUi.Safe(recommendation.reason)+"\n"+ReviewUi.Safe(recommendation.caveat);
            string estimate=recommendation?.caveat?.StartsWith("low confidence",StringComparison.OrdinalIgnoreCase)==true?"Low confidence model estimate.":"Model estimate.";
            if(recommendation?.decision=="target_was_reasonable")return "Original target looks reasonable.\n"+estimate;
            var player=Array.Find(timeline.Players,p=>p.nflId==recommendation?.targetNflId);
            string name=player==null?null:!string.IsNullOrEmpty(player.name)?player.name:player.trackId;
            return (string.IsNullOrEmpty(name)?"Alternative for this play.":"Suggested receiver: "+ReviewUi.Safe(name))+"\n"+estimate+"\nPlayer reactions are not predicted.";
        }
        public void ShowCurrentWhatIf()
        {
            if(loader.IsLoading||loader.CurrentPlay==null)return;
            RevealReconstruction();
            if(loader.CurrentPlay.reviewOnly&&loader.CurrentPlay.recommendation!=null)
            {
                var current=loader.CurrentPlay.recommendation;
                ShowWrittenSuggestion(new SuggestedEntry {decision=current.decision,reason=current.reason,caveat=current.caveat});
                return;
            }
            var report=loader.CurrentSuggestedId==null?loader.ReviewWithoutReplay(loader.CurrentRecordedId):null;
            if(report!=null){ShowWrittenSuggestion(report);return;}
            if(loader.TryToggleCurrentWhatIf())return;
            if(loader.OriginalTargetSupported(loader.CurrentRecordedId))return;
            if(whatIfNotice!=null)Destroy(whatIfNotice.gameObject);
            whatIfNotice=ReviewUi.Panel(transform,"What-if unavailable",0,0,1920,1080,new Color(0,0,0,.78f));
            whatIfNotice.anchorMin=Vector2.zero;whatIfNotice.anchorMax=Vector2.one;whatIfNotice.offsetMin=whatIfNotice.offsetMax=Vector2.zero;
            var box=ReviewUi.Panel(whatIfNotice,"Current play review",0,0,700,360);
            box.anchorMin=box.anchorMax=box.pivot=new Vector2(.5f,.5f);box.anchoredPosition=Vector2.zero;
            string title=loader.CurrentIndex>=0?loader.Plays[loader.CurrentIndex].description:loader.CurrentRecordedId;
            ReviewUi.Text(box,"SUGGESTED PLAY UNAVAILABLE",30,26,640,38,25,ReviewUi.Mint);
            ReviewUi.Text(box,ReviewUi.Safe(title),30,82,640,55,23);
            string reason=loader.CurrentPlay.analysisReady
                ? "A model alternative has not been generated for this play. Your replay stays open."
                : Blocker(loader.CurrentPlay);
            ReviewUi.Text(box,reason,30,155,640,90,22,UiStyle.TextMuted);
            ReviewUi.Button(box,"Back to original play",30,278,640,50,CloseWhatIfNotice,true);
            whatIfNotice.SetAsLastSibling();
        }
        void CloseWhatIfNotice(){if(whatIfNotice!=null)whatIfNotice.gameObject.SetActive(false);}
        PlayTimeline gapTimeline;
        int gapIndex;
        void ShowEvidence()
        {
            var timeline = playback.Timeline;
            var play = loader.CurrentOriginalPlay;
            if (timeline == null || play == null || loader.IsLoading) return;
            if (playback.IsPlaying) playback.TogglePlay();
            if (whatIfNotice != null) Destroy(whatIfNotice.gameObject);
            whatIfNotice = ReviewUi.Panel(transform, "Tracking info", 0, 0, 1920, 1080, new Color(0,0,0,.78f));
            whatIfNotice.anchorMin = Vector2.zero;
            whatIfNotice.anchorMax = Vector2.one;
            whatIfNotice.offsetMin = whatIfNotice.offsetMax = Vector2.zero;
            var gaps = TrackingGap.Find(timeline);
            if (gapTimeline != timeline) { gapTimeline = timeline; gapIndex = 0; }
            var box = ReviewUi.Panel(whatIfNotice, "Source details", 0, 0, 820, gaps.Count>0 ? 720 : 568);
            box.anchorMin = box.anchorMax = box.pivot = new Vector2(.5f,.5f);
            box.anchoredPosition = Vector2.zero;
            ReviewUi.Text(box, "ORIGINAL PLAY    /    TRACKING", 34, 28, 756, 35, 20, ReviewUi.Mint);
            var q = play.trackingQuality;
            string title, detail, reminder;
            if (play.IsFilm && q != null && q.rosterSize > 0)
            {
                title = $"{q.meanObservedPlayers:0.0} of {q.rosterSize} players observed per frame on average";
                detail = q.cameraWarnings?.Length > 0
                    ? "Field alignment is uncertain. Model review is paused.\n" + ReviewUi.Safe(q.cameraWarnings[0]) + "\n"
                    : "Gaps are filled for replay. Players can switch identities when they cross.\n\n";
                if (q.missingAtThrow != null && q.missingAtArrival != null &&
                    Array.Exists(play.frames, f => f.@event == "pass_arrived" ||
                        (f.events != null && Array.IndexOf(f.events, "pass_arrived") >= 0)))
                    detail += $"Missing at release   {q.missingAtThrow.Length}      /      Missing at arrival   {q.missingAtArrival.Length}\n";
                detail += $"Ball positions for analysis   {q.analysisBallFrames} / {q.totalFrames} frames, including estimates\n";
                detail += $"Auto-read numbers   {q.jerseyNumbersFound}      /      " +
                    (play.filmKits?.Length == 2 ? "Colors estimated from film" : "Default uniform colors");
                reminder = timeline.Contact.Inferred
                    ? "The tackle is inferred from the players’ paths. Check the finish in the original footage before grading contact."
                    : "Use the film to confirm assignments, footwork and contact. The replay reconstructs body movement from player paths.";
            }
            else
            {
                title = play.IsFilm ? "Tracking coverage unavailable" : "Tracking data replay";
                detail = $"The original play contains {play.players.Length} players across {play.frames.Length} frames.\n\n" +
                    "The replay estimates body position, footwork and contact from player movement. A suggested play illustrates an alternative.";
                reminder = "Use the replay for spacing and timing. Verify technique on the original film.";
            }
            ReviewUi.Text(box, title, 34, 78, 752, 72, 28);
            ReviewUi.Text(box, detail, 34, 164, 752, 198, 21);
            ReviewUi.Text(box, reminder, 34, 370, 752, 96, 21, ReviewUi.Mint);
            if (gaps.Count > 0)
            {
                var summary = ReviewUi.Text(box, "", 34, 472, 752, 78, 20);
                void Select(int delta)
                {
                    gapIndex = (gapIndex+delta+gaps.Count)%gaps.Count;
                    var gap = gaps[gapIndex];
                    var player = timeline.Players[gap.Player];
                    string role = gap.Player == timeline.Receiver ? "Target" : gap.Player == timeline.Passer ? "Passer" : player.club;
                    string label = ReviewUi.Safe(role + " " + player.NumberLabel);
                    string end = gap.Stop == timeline.FrameCount ? "through end" : $"to {gap.Stop/timeline.FrameRate:0.00}s";
                    summary.text = $"Gap {gapIndex+1} / {gaps.Count}    ·    {label}    ·    {gap.First/timeline.FrameRate:0.00}s {end}\n" +
                        $"Observed in {gap.Measured} of {gap.LoopOut-gap.LoopIn+1} loop samples. Check for a camera exit or overlap.";
                }
                void LoopGap()
                {
                    CloseWhatIfNotice();
                    if (playback.Timeline != timeline) return;
                    var gap = gaps[gapIndex];
                    if (preview.Available) preview.SetLayout(SourcePreview.Layout.Split);
                    cameras.SetView(CameraRig.View.Broadcast);
                    cameras.FollowPlayer(timeline.Players[gap.Player].nflId);
                    if (!cameras.ShowLabels) cameras.ToggleLabels();
                    playback.Scrub(gap.LoopIn);
                    playback.MarkIn();
                    playback.Scrub(gap.LoopOut);
                    playback.MarkOut();
                }
                Select(0);
                ReviewUi.Button(box,"Previous gap",34,554,190,48,()=>Select(-1));
                ReviewUi.Button(box,"Next gap",234,554,190,48,()=>Select(1));
                ReviewUi.Button(box,playback.HasLoop ? "Replace loop with gap" : "Loop this gap",434,554,352,48,LoopGap,true);
            }
            int footer = gaps.Count > 0 ? 636 : 484;
            bool filter = play.IsFilm && !timeline.Play.simulated && !timeline.Play.suggested;
            if (filter)
                ReviewUi.Button(box, playback.HideEstimates ? "Show estimated players" : "Hide estimated players",
                    34, footer, 360, 50, () => { playback.ToggleEstimates(); CloseWhatIfNotice(); });
            ReviewUi.Button(box, "Back to review", filter ? 410 : 34, footer, filter ? 376 : 752, 50, CloseWhatIfNotice, gaps.Count==0);
            whatIfNotice.SetAsLastSibling();
        }
        static string WrittenCall(SuggestedEntry report)=>report.decision switch {
            "suggest_pass_next_time"=>"Consider a pass next time",
            "suggest_run_play"=>"Consider a run",
            "suggest_punt"=>"Consider a punt",
            "consider_alternative"=>"Consider another receiver",
            "consider_earlier_pass"=>"Consider an earlier pass",
            "consider_run_lane"=>"Consider another run lane",
            "no_clear_spatial_improvement"=>"No clear change suggested",
            _=>"Model recommendation"};

        void ShowWrittenSuggestion(SuggestedEntry report)
        {
            if(playback.CanPlay)playback.Scrub(playback.CurrentFrame);
            if(whatIfNotice!=null)Destroy(whatIfNotice.gameObject);
            whatIfNotice=ReviewUi.Panel(transform,"Suggested play",0,0,1920,1080,new Color(0,0,0,.78f));
            whatIfNotice.anchorMin=Vector2.zero;whatIfNotice.anchorMax=Vector2.one;whatIfNotice.offsetMin=whatIfNotice.offsetMax=Vector2.zero;
            var box=ReviewUi.Panel(whatIfNotice,"Recommendation without replay",0,0,800,570);
            box.anchorMin=box.anchorMax=box.pivot=new Vector2(.5f,.5f);box.anchoredPosition=Vector2.zero;
            ReviewUi.Text(box,report.decision=="no_clear_spatial_improvement"?"MODEL REVIEW":"SUGGESTED PLAY",30,26,740,38,27,ReviewUi.Mint);
            ReviewUi.Text(box,ReviewUi.Safe(loader.CurrentCollection+" · "+loader.CurrentSelection),30,82,740,46,23);
            ReviewUi.Text(box,WrittenCall(report),30,144,740,40,26);
            ReviewUi.Text(box,ReviewUi.Safe(report.reason),30,202,740,90,22);
            ReviewUi.Text(box,"Recommendation available; no alternate replay was generated.\n\n"+ReviewUi.Safe(report.caveat),30,310,740,160,20,UiStyle.TextMuted);
            ReviewUi.Button(box,"Back to this play",30,494,740,48,CloseWhatIfNotice,true);
        }

        async void OpenExplore()
        {
            if(loader.IsLoading||loader.CurrentPlay==null)return;
            RevealReconstruction();
            if(playback.CanPlay)playback.Scrub(playback.CurrentFrame);
            if(whatIfNotice!=null)Destroy(whatIfNotice.gameObject);
            whatIfNotice=ReviewUi.Panel(transform,"Explore your what-if",0,0,1920,1080,new Color(0,0,0,.8f));
            whatIfNotice.anchorMin=Vector2.zero;whatIfNotice.anchorMax=Vector2.one;whatIfNotice.offsetMin=whatIfNotice.offsetMax=Vector2.zero;
            var box=ReviewUi.Panel(whatIfNotice,"Your choices",0,0,920,770);
            box.anchorMin=box.anchorMax=box.pivot=new Vector2(.5f,.5f);box.anchoredPosition=Vector2.zero;
            ReviewUi.Text(box,"EXPLORE YOUR WHAT-IF",30,24,850,40,29,ReviewUi.Mint);
            ReviewUi.Text(box,ReviewUi.Safe(loader.CurrentCollection+" · "+loader.CurrentSelection),30,78,850,50,23);
            var status=ReviewUi.Text(box,"Finding choices for this play…",30,136,850,60,20,UiStyle.TextMuted);
            ReviewUi.Button(box,"Back to replay",30,690,860,48,CloseWhatIfNotice);
            string id=loader.CurrentRecordedId;var kind=loader.CurrentKind;var owner=whatIfNotice;
            try
            {
                var choices=await WhatIfClient.Options(WhatIfClient.Route(loader));
                if(this==null||owner!=whatIfNotice||id!=loader.CurrentRecordedId||kind!=loader.CurrentKind)return;
                status.text=choices.reason;
                if(!choices.available)return;
                ReviewUi.Text(box,"WHAT IF WE PASSED TO…",30,214,850,30,18,ReviewUi.Mint);
                var receivers=choices.receivers??Array.Empty<PlayerInfo>();
                for(int i=0;choices.passAvailable && i<receivers.Length && i<10;i++)
                {
                    var receiver=receivers[i];string name=!string.IsNullOrEmpty(receiver.name)?receiver.name:receiver.trackId??receiver.nflId.ToString();
                    var button=ReviewUi.Button(box,ReviewUi.Safe((receiver.jerseyNumber>0?"#"+receiver.jerseyNumber+"  ":"")+name),30+(i%2)*440,258+(i/2)*46,420,40,
                        ()=>Explore("pass",receiver.nflId,"middle"));
                    button.interactable=choices.passAvailable;
                }
                if(!choices.passAvailable)ReviewUi.Text(box,"No supported throw on this play.",30,258,850,38,20,UiStyle.TextMuted);
                string carrier=choices.carrier?.name??choices.carrier?.trackId??"the carrier";
                ReviewUi.Text(box,"WHAT IF "+ReviewUi.Safe(carrier).ToUpperInvariant()+" KEPT THE BALL AND RAN…",30,510,850,32,18,ReviewUi.Mint);
                foreach(string direction in new[]{"left","middle","right"})
                {
                    int col=direction=="left"?0:direction=="middle"?1:2;
                    var button=ReviewUi.Button(box,direction=="middle"?"Upfield":direction=="left"?"Left":"Right",30+col*294,558,272,44,()=>Explore("run",0,direction));
                    button.interactable=choices.runAvailable;
                }
                ReviewUi.Text(box,"Your choice is an illustration, separate from Suggested play.\nNo catch, tackle or result is predicted.",30,620,850,52,19,UiStyle.TextMuted);
            }
            catch(Exception error){if(status!=null)status.text=error.Message;}
        }

        async void Explore(string kind,long playerId,string direction)
        {
            CloseWhatIfNotice();await loader.LoadUserScenarioAsync(kind,playerId,direction);
        }
        void RefreshRuntime()
        {
            if(connection==null)return;
            connection.text=uploader.IsBusy?"Analyzing your video…":runtime.Status?.analysisReady==true?"Ready to analyze videos":runtime.Status?.backendReady==true?"Video setup needed":runtime.IsStarting?"Starting local analysis…":"Analysis offline";
            uploadAction.GetComponentInChildren<TextMeshProUGUI>().text=uploader.IsBusy?"Analysis progress":"Upload video";
            if(!busy)setupText.text=setupError??runtime.Message;
            setupButton.gameObject.SetActive(runtime.Status?.analysisReady!=true);
            setupButton.GetComponentInChildren<TextMeshProUGUI>().text=runtime.Status?.visionRuntimeReady==false?"Get local model runtime":"Set up analysis";
        }
        async void Setup()
        {
            if(busy)return;setupError=null;
            if(!string.IsNullOrEmpty(setupTicket)){
                busy=true;
                try{using var retry=UnityWebRequest.PostWwwForm(loader.ApiBaseUrl+"/video/jobs/"+setupTicket+"/retry","");await retry.SendWebRequest();Check(retry);}
                catch(Exception error){setupError=error.Message;busy=false;RefreshRuntime();return;}
                busy=false;PollSetup();return;
            }
            if(runtime.Status?.visionRuntimeReady==false){Application.OpenURL(runtime.Status.runtimeDownloadUrl);return;}
            if(runtime.Status?.backendReady!=true){await runtime.EnsureAsync(loader.ApiBaseUrl);RefreshRuntime();return;}
            busy=true;
            try
            {
                using var request=UnityWebRequest.PostWwwForm(loader.ApiBaseUrl+"/desktop/setup","");await request.SendWebRequest();Check(request);
                setupTicket=JsonUtility.FromJson<Ticket>(request.downloadHandler.text).jobId;PlayerPrefs.SetString("Hindsight.SetupTicket",setupTicket);PlayerPrefs.Save();busy=false;PollSetup();
            }
            catch(Exception error){setupError=error.Message;busy=false;RefreshRuntime();}
        }
        async void PollSetup()
        {
            if(busy||string.IsNullOrEmpty(setupTicket))return;busy=true;
            try
            {
                for(;;)
                {
                    using var request=UnityWebRequest.Get(loader.ApiBaseUrl+"/video/jobs/"+setupTicket);await request.SendWebRequest();Check(request);
                    var job=JsonUtility.FromJson<Job>(request.downloadHandler.text);setupText.text=job.progress?.message??"Preparing local analysis…";
                    if(job.state=="failed"||job.state=="cancelled")throw new Exception(job.error??"Setup did not complete. You can retry.");
                    if(job.state=="done"){PlayerPrefs.DeleteKey("Hindsight.SetupTicket");PlayerPrefs.Save();setupTicket=null;await runtime.RefreshAsync();break;}
                    await Awaitable.WaitForSecondsAsync(2,destroyCancellationToken);
                }
            }
            catch(OperationCanceledException){}
            catch(Exception error){setupError=error.Message;}
            finally{busy=false;if(this!=null)RefreshRuntime();}
        }
        static void Check(UnityWebRequest request){if(request.result!=UnityWebRequest.Result.Success)throw new Exception("Local analysis is unavailable. Reconnect and try again.");}
        void Update()
        {
            if(UnityEngine.InputSystem.Keyboard.current?.escapeKey.wasPressedThisFrame==true)
            {if(Playlist.IsOpen)Playlist.Close();else if(uploader.IsOpen)uploader.Toggle();else if(IsWhatIfNoticeOpen)CloseWhatIfNotice();else if(settings.gameObject.activeSelf)CloseHelp();else if(home.gameObject.activeSelf)CloseHome();else if(Focused)ToggleFocus();}
            if(uploadWasBusy!=uploader.IsBusy){uploadWasBusy=uploader.IsBusy;RefreshRuntime();RefreshList();RefreshRepairs();}
            if(playback.Film==null&&loader.CurrentPlay==null&&!uploader.IsOpen&&!settings.gameObject.activeSelf&&!home.gameObject.activeSelf)home.gameObject.SetActive(true);
            float width = ((RectTransform)AppBar).rect.width;
            bool hasSituation=Playlist.FitSituation(width,!Focused);
            repsButton.gameObject.SetActive(!Focused && width >= 1624 && (!hasSituation || width>=1800));
            repsTitle.text = Playlist.CanSave ? "Save rep   T" : "Reps   T";
            connection.gameObject.SetActive(!Focused && !hasSituation && width > 1880);
            uploadAction.gameObject.SetActive(!Focused && !(SameUpload && uploader.IsBusy && ReadyClip == null));
            helpButton.gameObject.SetActive(!Focused);
            focusContext.gameObject.SetActive(Focused);
            bool raw = playback.Film != null;
            filmAction.gameObject.SetActive(raw && !Playlist.ShowTransport(raw));
            if (!raw) Playlist.ShowTransport(false);
            if (raw)
            {
                bool ready = ReadyClip != null;
                filmAction.interactable = !loader.IsLoading;
                filmActionLabel.text = loader.IsLoading ? "Opening replay…" : ready ? "Open synchronized replay" :
                    SameUpload && uploader.IsBusy ? "View analysis progress" : SameUpload ? "Analysis details" : "Browse video uploads";
                SelectTab(filmAction,ready);
                if (Focused && playback.CanPlay)
                {
                    focusContext.color=ReviewUi.Mint;
                    focusContext.text=$"<b>ORIGINAL FOOTAGE</b>     {playback.CurrentFrame/playback.FrameRate:0.00} s  /  {playback.LastFrame/playback.FrameRate:0.00} s";
                }
            }
            if(Focused && playback.Timeline != null)
            {
                var t=playback.Timeline;
                bool simulated=t.Play.simulated || t.Play.suggested;
                focusContext.color=simulated?UiStyle.Accent:ReviewUi.Mint;
                string kind=preview.Mode==SourcePreview.Layout.Footage?"ORIGINAL FOOTAGE":
                    simulated?(t.Play.scenario?.author=="user"?"YOUR ILLUSTRATION":"MODEL ESTIMATE"):
                    t.Contact.Inferred && playback.CurrentFrame >= t.Contact.FinishIndex - t.FrameRate ? "TACKLE INFERRED" :
                    t.Play.IsFilm?"VIDEO RECONSTRUCTION":"ORIGINAL PLAY";
                focusContext.text=$"<b>{kind}</b>     /     {ReviewUi.Safe(loader.CurrentSelection)}      {Mathf.Min(playback.CurrentFrame/t.FrameRate,t.Duration):0.00} s  /  {t.Duration:0.00} s";
            }
            SelectTab(focusButton,Focused);
            SelectTab(labelsButton,cameras.ShowLabels);
            labelsButton.interactable=!cameras.IsFollowView;
            for(int n=0;n<layouts.Length;n++)
            {
                layouts[n].gameObject.SetActive(!raw);
                layouts[n].interactable=preview.Available || n==2;
                SelectTab(layouts[n],n==(int)preview.Mode);
            }
            SelectTab(headerData,!raw&&loader.CurrentKind!=PlayLoader.SourceKind.Video&&loader.CurrentKind!=PlayLoader.SourceKind.VideoExamples);
            SelectTab(headerUploads,raw||loader.CurrentKind==PlayLoader.SourceKind.Video||loader.CurrentKind==PlayLoader.SourceKind.VideoExamples);
            for(int i=0;i<cameraButtons.Length;i++)SelectTab(cameraButtons[i],(int)cameras.Current==i);
            bool canAdjustCamera=!cameras.IsFollowView;
            cameraAdjustRoot.gameObject.SetActive(canAdjustCamera || cameras.Current == CameraRig.View.ThirdPerson);
            followPickerRoot.gameObject.SetActive(cameras.IsFollowView);
            swapAngleButton.gameObject.SetActive(cameras.Current is CameraRig.View.Broadcast or CameraRig.View.Offense);
            SelectTab(swapAngleButton,cameras.BroadcastFromFarSideline);
            cameraHint.text=cameras.Current switch {
                CameraRig.View.Offense=>cameras.BroadcastFromFarSideline?"Behind defense · swap to see the pocket.":"Behind offense · adjust height with ↑ and ↓.",
                CameraRig.View.FirstPerson=>"POV · Choose a player above to see through their eyes.",
                CameraRig.View.ThirdPerson=>"Arrows orbit the player. Tap Follow player again to reset.",
                CameraRig.View.Broadcast=>cameras.BroadcastFromFarSideline?"Far sideline · click a player to see their path.":"Near sideline · click a player to see their path.",
                CameraRig.View.TopDown=>"Overhead · click a player to see their path.",
                _=>"Follow · Choose a player above to follow."};
            var timeline=playback.Timeline;
            if(timeline!=null)
            {
                countText.text=timeline.VisiblePlayers(playback.CurrentFrame)+" / "+timeline.Players.Length;
                int at=Mathf.Clamp(Mathf.RoundToInt(playback.CurrentFrame),0,timeline.FrameCount-1);
                bool illustrated=timeline.Play.simulated&&(timeline.Play.simulationStartFrameId<=0||timeline.Play.frames[at].frameId>=timeline.Play.simulationStartFrameId);
                bool originalFilm = timeline.Play.IsFilm && !timeline.Play.simulated && !timeline.Play.suggested;
                if (originalFilm && canAdjustCamera) cameraHint.text = "Click a player to trace, label or swap.";
                countHint.text = originalFilm && !string.IsNullOrEmpty(playback.AssignmentHint)
                    ? playback.AssignmentHint : illustrated?"shown / roster · illustrated positions":"observed now / tracked in this clip";
                if(illustrated){int shown=0;for(int p=0;p<timeline.Players.Length;p++)if(timeline.PlayerVisible(p,playback.CurrentFrame))shown++;countText.text=shown+" / "+timeline.Players.Length;}
                var report=loader.CurrentSuggestedId==null?loader.ReviewWithoutReplay(loader.CurrentRecordedId):null;
                bool available=loader.HasSuggested(loader.CurrentRecordedId)||report!=null;
                reviewHeading.text=timeline.Play.scenario?.author=="user"?"YOUR WHAT-IF":timeline.Play.reviewOnly?"MODEL REVIEW":"SUGGESTED PLAY";
                review.interactable=!loader.IsLoading&&(available||loader.CurrentSuggestedId!=null);
                bool supported=loader.OriginalTargetSupported(loader.CurrentRecordedId);
                review.GetComponentInChildren<TextMeshProUGUI>().text=loader.IsLoading?"Preparing suggested play…":timeline.Play.reviewOnly?"Read model review":loader.CurrentSuggestedId!=null?"Back to original play":report!=null?"Read suggested play":available?"Show suggested play":supported?"Suggested play matches actual play":"Suggested play unavailable";
                reviewText.text=timeline.Play.reviewOnly?SuggestionSummary(timeline):loader.CurrentSuggestedId!=null?SuggestionSummary(timeline):report!=null?WrittenCall(report)+".\nRead its recommendation and evidence. No alternate replay was generated.":supported?"Original target supported.\nThe model reviewed this pass and found no clear receiver improvement.":timeline.Play.IsFilm?Blocker(timeline.Play):available?"Compare an alternative with the recorded play. Earlier frames show the original positions.":"No comparison is available for this replay.";
                var receiver=timeline.Play.receiverWhatIf;
                if(loader.Kind==PlayLoader.SourceKind.ReceiverWhatIf && receiver?.HasEstimate==true)
                    reviewText.text=$"MODEL ESTIMATE\n{ReviewUi.Safe(receiver.chosen.name)} → {ReviewUi.Safe(receiver.alternative.name)}\nCompletion {receiver.chosen.p_complete:P0} → {receiver.alternative.p_complete:P0}\nExpected points gain {receiver.epa_gap.expected:+0.00;-0.00;0.00}";
            }
            errorText.text=lastError==null?"":ReviewUi.Safe(lastError);
            if(!busy&&!string.IsNullOrEmpty(setupTicket)&&setupError==null&&runtime.Status?.backendReady==true)PollSetup();
            if(!busy&&Time.unscaledTime>refreshAt){refreshAt=Time.unscaledTime+8;_=runtime.RefreshAsync();}
        }
        void OnDestroy()
        {
            if(uploader!=null)uploader.ReviewFilm-=Watch;
            if(loader!=null){loader.IndexChanged-=RefreshList;loader.PlayLoaded-=OnPlay;loader.LoadFailed-=OnError;}
            if(runtime!=null)runtime.Changed-=RefreshRuntime;
        }
        [Serializable] class Ticket{public string jobId;}
        [Serializable] class Job{public string state,error;public Progress progress;}
        [Serializable] class Progress{public string message;}
    }
}
