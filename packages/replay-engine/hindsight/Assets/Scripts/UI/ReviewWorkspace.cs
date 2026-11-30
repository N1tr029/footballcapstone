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
        PlayLoader loader;PlaybackController playback;DesktopRuntime runtime;VideoUploadPanel uploader;SourcePreview preview;
        RectTransform home,settings,content,whatIfNotice;TextMeshProUGUI connection,setupText,teamText,countText,reviewText,errorText;
        public bool IsWhatIfNoticeOpen => whatIfNotice != null && whatIfNotice.gameObject.activeSelf;
        TextMeshProUGUI libraryTitle,libraryIntro; Button myVideos,samples,closeLibrary; Button[] sampleKinds;
        PlayLoader.SourceKind libraryKind=PlayLoader.SourceKind.Video;
        public bool IsNavigationOpen => IsWhatIfNoticeOpen || home.gameObject.activeSelf || settings.gameObject.activeSelf;
        ClipRow[] repairs=Array.Empty<ClipRow>();bool fetchingRepairs;
        Button review,sourceButton,setupButton;string filter="",lastError,setupError;bool busy;float refreshAt;string setupTicket;

        public void Init(PlayLoader l,PlaybackController p,CameraRig cameras,VideoUploadPanel upload)
        {
            loader=l;playback=p;uploader=upload;runtime=l.GetComponent<DesktopRuntime>()??l.gameObject.AddComponent<DesktopRuntime>();
            foreach(var camera in new[]{cameras.TopDown,cameras.Broadcast,cameras.Follow})camera.rect=new Rect(0,.21f,.8f,.64f);
            var bar=ReviewUi.Panel(transform,"Application bar",0,0,1920,72,ReviewUi.Ink);
            AppBar=bar;
            bar.anchorMin=new Vector2(0,1);bar.anchorMax=Vector2.one;bar.sizeDelta=new Vector2(0,72);
            ReviewUi.Text(bar,"H I N D S I G H T",26,17,260,40,25,ReviewUi.Mint);
            connection=ReviewUi.Text(bar,"Connecting to analysis…",300,24,330,30,16,UiStyle.TextMuted);
            Right(ReviewUi.Button(bar,"My videos",0,14,145,44,OpenMyVideos),590);
            Right(ReviewUi.Button(bar,"Samples",0,14,125,44,OpenSamples),445);
            Right(ReviewUi.Button(bar,"Upload video",0,14,180,44,OpenUpload,true),245);
            Right(ReviewUi.Button(bar,"Setup & help",0,14,195,44,OpenHelp),24);
            var panel=ReviewUi.Panel(transform,"Review inspector",0,160,350,690);
            panel.anchorMin=panel.anchorMax=panel.pivot=Vector2.one;panel.anchoredPosition=new Vector2(-18,-160);
            ReviewUi.Text(panel,"PLAYERS",22,20,305,30,17,ReviewUi.Mint);
            teamText=ReviewUi.Text(panel,"Load a replay to see its roster.",22,64,305,132,22);
            countText=ReviewUi.Text(panel,"—",22,210,305,70,36);
            ReviewUi.Text(panel,"seen now / tracked in this clip",22,278,305,30,17,UiStyle.TextMuted);
            ReviewUi.Text(panel,"WHAT-IF",22,340,305,30,17,ReviewUi.Mint);
            reviewText=ReviewUi.Text(panel,"Choose a passing clip or a recorded example.",22,383,305,110,20,UiStyle.TextMuted);
            review=ReviewUi.Button(panel,"Show what-if",22,506,306,48,ShowCurrentWhatIf,true);
            sourceButton=ReviewUi.Button(panel,"Original footage",22,570,306,44,()=>preview.Toggle());
            errorText=ReviewUi.Text(panel,"",22,627,305,47,15,new Color(1,.6f,.5f));
            BuildHome();BuildSettings();
            var previewRoot=new GameObject("Source preview",typeof(RectTransform));previewRoot.transform.SetParent(transform,false);
            var rect=(RectTransform)previewRoot.transform;rect.anchorMin=Vector2.zero;rect.anchorMax=Vector2.one;rect.sizeDelta=Vector2.zero;
            preview=previewRoot.AddComponent<SourcePreview>();preview.Init(loader,playback);
            loader.IndexChanged+=RefreshList;loader.PlayLoaded+=OnPlay;loader.LoadFailed+=OnError;runtime.Changed+=RefreshRuntime;
            setupTicket=PlayerPrefs.GetString("Hindsight.SetupTicket","");
            // Resume after the bundled backend has started.
            home.gameObject.SetActive(true);RefreshList();
            RefreshRuntime();
        }
        static void Right(Button button,float right)
        {var r=(RectTransform)button.transform;r.anchorMin=r.anchorMax=r.pivot=Vector2.one;r.anchoredPosition=new Vector2(-right,-14);}

        void BuildHome()
        {
            home=ReviewUi.Panel(transform,"Video library",0,0,1920,1080,new Color32(9,17,24,253));
            home.anchorMin=Vector2.zero;home.anchorMax=Vector2.one;home.offsetMin=home.offsetMax=Vector2.zero;
            var box=ReviewUi.Panel(home,"Choose a replay",0,0,1200,820);box.anchorMin=box.anchorMax=box.pivot=new Vector2(.5f,.5f);box.anchoredPosition=Vector2.zero;
            libraryTitle=ReviewUi.Text(box,"My videos",32,30,950,50,36,ReviewUi.Mint);
            libraryIntro=ReviewUi.Text(box,"Upload a football clip, then open its replay here.",32,88,1110,58,23,UiStyle.TextMuted);
            closeLibrary=ReviewUi.Button(box,"Close",1044,30,124,44,CloseHome);
            myVideos=ReviewUi.Button(box,"My videos",32,166,210,50,OpenMyVideos,true);
            samples=ReviewUi.Button(box,"Samples",258,166,210,50,OpenSamples);
            ReviewUi.Button(box,"Upload video",922,166,246,50,OpenUpload,true);
            sampleKinds=new[]{
                ReviewUi.Button(box,"Demo videos",32,234,290,46,()=>Switch(PlayLoader.SourceKind.VideoExamples)),
                ReviewUi.Button(box,"Sample game data",338,234,290,46,()=>Switch(runtime.Status?.backendReady==true?PlayLoader.SourceKind.Backend:PlayLoader.SourceKind.StreamingAssets)),
                ReviewUi.Button(box,"What-if demos",644,234,290,46,()=>Switch(PlayLoader.SourceKind.ReceiverWhatIf))};
            var input=ReviewUi.Panel(box,"Search",32,302,1136,48,new Color32(35,51,63,255));
            var search=input.gameObject.AddComponent<TMP_InputField>();
            var text=ReviewUi.Text(input,"",14,4,1100,40,20);var placeholder=ReviewUi.Text(input,"Search replays…",14,4,1100,40,20,UiStyle.TextMuted);
            search.textViewport=input;search.textComponent=text;search.placeholder=placeholder;
            search.onValueChanged.AddListener(value=>{filter=value;RefreshList();});
            var viewport=ReviewUi.Panel(box,"Replays",32,370,1136,360,new Color32(15,26,35,255));viewport.gameObject.AddComponent<RectMask2D>();
            var scroll=viewport.gameObject.AddComponent<ScrollRect>();scroll.horizontal=false;scroll.movementType=ScrollRect.MovementType.Clamped;
            content=ReviewUi.Rect(viewport,"Replay list",0,0,1136,360);content.anchorMin=new Vector2(0,1);content.anchorMax=Vector2.one;
            scroll.viewport=viewport;scroll.content=content;
            ReviewUi.Text(box,"Your uploads stay in My videos. Demo footage and game datasets stay in Samples.",32,756,1136,38,19,UiStyle.TextMuted);
        }
        void BuildSettings()
        {
            settings=ReviewUi.Panel(transform,"Setup and help",0,0,1920,1080,new Color32(9,17,24,250));
            settings.anchorMin=Vector2.zero;settings.anchorMax=Vector2.one;settings.offsetMin=settings.offsetMax=Vector2.zero;
            var box=ReviewUi.Panel(settings,"Help",0,0,850,620);box.anchorMin=box.anchorMax=box.pivot=new Vector2(.5f,.5f);box.anchoredPosition=Vector2.zero;
            ReviewUi.Text(box,"Setup & help",32,26,650,52,34,ReviewUi.Mint);
            ReviewUi.Button(box,"Close",686,30,130,44,CloseHelp);
            ReviewUi.Text(box,"1. Upload a short football clip.\n2. Wait for automatic analysis. You can close the app and return.\n3. Open it in My videos to review the original footage and 3D replay.\n4. Explore a what-if when reliable pass evidence is available.",32,106,780,185,23);
            setupText=ReviewUi.Text(box,"Checking analysis setup…",32,326,780,96,21,UiStyle.TextMuted);
            setupButton=ReviewUi.Button(box,"Set up analysis",32,446,780,50,Setup,true);
            ReviewUi.Text(box,"Space: play/pause · arrows: frame by frame · S: what-if\nL: library · U: upload · H: help · C: camera · Esc: close",32,528,780,62,18,UiStyle.TextMuted);
            settings.gameObject.SetActive(false);
        }
        public void OpenHome()=>OpenLibrary(loader.CurrentPlay==null?PlayLoader.SourceKind.Video:loader.CurrentKind);
        public void OpenMyVideos()=>OpenLibrary(PlayLoader.SourceKind.Video);
        public void OpenSamples()=>OpenLibrary(runtime.Status?.backendReady!=true?PlayLoader.SourceKind.StreamingAssets:
            loader.CurrentKind==PlayLoader.SourceKind.Video?PlayLoader.SourceKind.VideoExamples:loader.CurrentKind);
        void OpenLibrary(PlayLoader.SourceKind kind)
        {
            if(loader.IsLoading||busy)return;
            if(playback.Timeline!=null)playback.Scrub(playback.CurrentFrame);
            libraryKind=kind;home.gameObject.SetActive(true);home.SetAsLastSibling();
            if(loader.CurrentKind!=kind||loader.Index==null)Switch(kind);else RefreshList();
            RefreshRepairs();
        }
        void CloseHome(){if(loader.CurrentPlay!=null)home.gameObject.SetActive(false);}
        public void OpenHelp(){if(playback.Timeline!=null)playback.Scrub(playback.CurrentFrame);settings.gameObject.SetActive(true);settings.SetAsLastSibling();RefreshRuntime();}
        void CloseHelp(){settings.gameObject.SetActive(false);}
        public void OpenUpload()
        {
            if(runtime.Status?.analysisReady!=true){OpenHelp();return;}
            home.gameObject.SetActive(false);settings.gameObject.SetActive(false);uploader.Open();
        }
        async void Switch(PlayLoader.SourceKind source)
        {
            if(busy||loader.IsLoading)return;busy=true;libraryKind=source;RefreshList();
            try
            {
                if(source!=PlayLoader.SourceKind.StreamingAssets&&runtime.Status?.backendReady!=true)
                {libraryIntro.text="Local analysis is starting or unavailable. You can open Samples while it reconnects.";return;}
                await loader.SwitchSourceAsync(source);RefreshList();RefreshRepairs();
            }
            finally{busy=false;}
        }
        void RefreshList()
        {
            if(content==null)return;
            foreach(Transform child in content)Destroy(child.gameObject);
            bool own=libraryKind==PlayLoader.SourceKind.Video;
            libraryTitle.text=own?"My videos":libraryKind==PlayLoader.SourceKind.VideoExamples?"Demo videos":libraryKind==PlayLoader.SourceKind.ReceiverWhatIf?"What-if demos":"Sample game data";
            libraryIntro.text=own?"Your uploaded clips. Choose one to review, or upload a new video.":libraryKind==PlayLoader.SourceKind.VideoExamples?"Example footage to explore the app. These are not your uploads.":libraryKind==PlayLoader.SourceKind.ReceiverWhatIf?"Precomputed model alternatives from sample game data.":"Tracking from a sample game dataset. This is not an uploaded video.";
            closeLibrary.interactable=loader.CurrentPlay!=null;
            foreach(var button in sampleKinds)button.gameObject.SetActive(!own);
            sampleKinds[0].interactable=sampleKinds[2].interactable=runtime.Status?.backendReady==true;
            SelectTab(myVideos,own);SelectTab(samples,!own);
            for(int i=0;i<sampleKinds.Length;i++)SelectTab(sampleKinds[i],i==0?libraryKind==PlayLoader.SourceKind.VideoExamples:i==1?libraryKind==PlayLoader.SourceKind.Backend||libraryKind==PlayLoader.SourceKind.StreamingAssets:libraryKind==PlayLoader.SourceKind.ReceiverWhatIf);
            int row=0;
            if(loader.CurrentKind==libraryKind)
            for(int i=0;i<loader.Plays.Count;i++)
            {
                int index=i;var entry=loader.Plays[i];string title=string.IsNullOrEmpty(entry.whatIfLabel)?entry.description??entry.id:entry.whatIfLabel+" · "+entry.description;
                if(!string.IsNullOrEmpty(filter)&&title.IndexOf(filter,StringComparison.OrdinalIgnoreCase)<0)continue;
                var button=ReviewUi.Button(content,ReviewUi.Safe(title),10,row*76+6,1114,68,()=>Choose(index));
                var text=button.GetComponentInChildren<TextMeshProUGUI>();text.alignment=TextAlignmentOptions.MidlineLeft;
                text.rectTransform.sizeDelta=new Vector2(850,64);
                ReviewUi.Text(button.transform,own?"YOUR VIDEO":loader.CurrentSourceLabel.ToUpperInvariant(),875,8,220,23,14,ReviewUi.Mint);
                ReviewUi.Text(button.transform,loader.HasSuggested(entry.id)?"What-if available":"Open replay",875,34,220,24,15,UiStyle.TextMuted);row++;
            }
            if(own)
            foreach(var clip in repairs)
            {
                if(!string.IsNullOrEmpty(filter)&&clip.clip.IndexOf(filter,StringComparison.OrdinalIgnoreCase)<0)continue;
                string name=clip.clip;string title=string.IsNullOrEmpty(clip.displayTitle)?name:clip.displayTitle;
                var card=ReviewUi.Panel(content,"Unprocessed video",10,row*76+6,1114,68);
                ReviewUi.Text(card,ReviewUi.Safe(title),12,6,650,30,20);
                ReviewUi.Text(card,"YOUR VIDEO · Tracking needed",12,38,650,24,15,UiStyle.TextMuted);
                ReviewUi.Button(card,"Watch video",716,10,182,48,()=>Application.OpenURL(loader.ApiBaseUrl+"/video/clips/"+UnityWebRequest.EscapeURL(name)+"/source-preview.mp4"));
                ReviewUi.Button(card,"Analyze",914,10,182,48,()=>{home.gameObject.SetActive(false);uploader.Reanalyze(name);});row++;
            }
            content.sizeDelta=new Vector2(0,Mathf.Max(360,row*76+8));
            if(row==0)ReviewUi.Text(content,loader.IsLoading||loader.Index==null||loader.CurrentKind!=libraryKind?"Loading replays…":!string.IsNullOrEmpty(filter)?"No matching replays. Try another search.":own?(uploader.IsBusy?"Analyzing your video…\nYour replay will appear here when it is ready.":"No uploaded videos yet.\nUpload a clip to start your review."):"Choose a sample category above.",26,28,1060,130,25,UiStyle.TextMuted);
        }
        static void SelectTab(Button button,bool selected)
        {
            button.GetComponent<Image>().color=selected?ReviewUi.Mint:new Color32(41,60,74,255);
            var text=button.GetComponentInChildren<TextMeshProUGUI>();text.color=selected?ReviewUi.Ink:UiStyle.Text;
            text.fontStyle=selected?FontStyles.Bold:FontStyles.Normal;
        }
        async void RefreshRepairs()
        {
            if(fetchingRepairs||runtime.Status?.backendReady!=true)return;fetchingRepairs=true;
            try
            {
                using var request=UnityWebRequest.Get(loader.ApiBaseUrl+"/video/clips");await request.SendWebRequest();Check(request);
                var rows=JsonUtility.FromJson<ClipRows>(request.downloadHandler.text)?.clips??Array.Empty<ClipRow>();
                repairs=Array.FindAll(rows,c=>!c.hasTrack);RefreshList();
            }
            catch(Exception){repairs=Array.Empty<ClipRow>();}
            finally{fetchingRepairs=false;}
        }
        [Serializable] class ClipRows{public ClipRow[] clips;}
        [Serializable] class ClipRow{public string clip,displayTitle;public bool hasTrack,hasRawTrack;}
        async void Choose(int index){CloseHome();await loader.LoadAtAsync(index);}
        void OnError(string message){lastError=message;}
        void OnPlay(PlayData play)
        {
            CloseWhatIfNotice();lastError=null;
            if(play==null){teamText.text="Choose a video to review.";countText.text="—";RefreshList();RefreshRepairs();return;}
            if(uploader.IsBusy)home.gameObject.SetActive(false);
            lastError=null;var groups=new SortedDictionary<string,List<PlayerInfo>>(StringComparer.OrdinalIgnoreCase);
            foreach(var player in play.players){string club=player.club??"unknown";if(!groups.ContainsKey(club))groups[club]=new();groups[club].Add(player);}
            string teams="";
            foreach(var pair in groups)
            {
                var kit=TeamColors.ForPlayer(pair.Value[0],play);string name=pair.Key=="teamA"?"Blue team":pair.Key=="teamB"?"Yellow team":pair.Key=="unknown"?"Unassigned":pair.Key;
                teams+=$"<color=#{ColorUtility.ToHtmlStringRGB(Color.Lerp(kit.Jersey,Color.white,.4f))}>{ReviewUi.Safe(name)}</color>  <b>{pair.Value.Count}</b>\n";
            }
            teamText.text=teams;RefreshList();if(loader.CurrentKind==PlayLoader.SourceKind.Video)RefreshRepairs();
        }
        static string Blocker(PlayData play)
        {
            if(play.analysisReady)return "Pass evidence is available. Compare an explicitly labeled model alternative.";
            string all=string.Join(" ",play.analysisBlockers??Array.Empty<string>()).ToLowerInvariant();
            if(all.Contains("ball"))return "No supported throw and arrival were identified. The tracked replay is still available.";
            if(all.Contains("team")||all.Contains("role"))return "Team roles are uncertain. Review the replay or try another passing clip.";
            return "This replay has no model alternative. A supported throw, arrival and team roles are needed.";
        }
        public void ShowCurrentWhatIf()
        {
            if(loader.IsLoading||loader.CurrentPlay==null)return;
            if(loader.TryToggleCurrentWhatIf())return;
            if(whatIfNotice!=null)Destroy(whatIfNotice.gameObject);
            whatIfNotice=ReviewUi.Panel(transform,"What-if unavailable",0,0,1920,1080,new Color(0,0,0,.78f));
            whatIfNotice.anchorMin=Vector2.zero;whatIfNotice.anchorMax=Vector2.one;whatIfNotice.offsetMin=whatIfNotice.offsetMax=Vector2.zero;
            var box=ReviewUi.Panel(whatIfNotice,"Current play review",0,0,700,360);
            box.anchorMin=box.anchorMax=box.pivot=new Vector2(.5f,.5f);box.anchoredPosition=Vector2.zero;
            string title=loader.CurrentIndex>=0?loader.Plays[loader.CurrentIndex].description:loader.CurrentRecordedId;
            ReviewUi.Text(box,"WHAT-IF UNAVAILABLE FOR THIS PLAY",30,26,640,38,25,ReviewUi.Mint);
            ReviewUi.Text(box,ReviewUi.Safe(title),30,82,640,55,23);
            string reason=loader.CurrentPlay.analysisReady
                ? "A model alternative has not been generated for this play. Your replay stays open."
                : Blocker(loader.CurrentPlay);
            ReviewUi.Text(box,reason,30,155,640,90,22,UiStyle.TextMuted);
            ReviewUi.Button(box,"Back to this replay",30,278,640,50,CloseWhatIfNotice,true);
            whatIfNotice.SetAsLastSibling();
        }
        void CloseWhatIfNotice(){if(whatIfNotice!=null)whatIfNotice.gameObject.SetActive(false);}
        void RefreshRuntime()
        {
            if(connection==null)return;
            connection.text=runtime.Status?.analysisReady==true?"Analysis ready":runtime.Status?.backendReady==true?"Setup needed":"Analysis offline";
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
            {if(IsWhatIfNoticeOpen)CloseWhatIfNotice();else if(settings.gameObject.activeSelf)CloseHelp();else CloseHome();}
            if(loader.CurrentPlay==null&&!uploader.IsOpen&&!settings.gameObject.activeSelf&&!home.gameObject.activeSelf)home.gameObject.SetActive(true);
            var timeline=playback.Timeline;
            if(timeline!=null)
            {
                countText.text=timeline.VisiblePlayers(playback.CurrentFrame)+" / "+timeline.Players.Length;
                review.interactable=!loader.IsLoading&&loader.CurrentPlay!=null;
                review.GetComponentInChildren<TextMeshProUGUI>().text=loader.IsLoading?"Loading review…":loader.CurrentSuggestedId!=null?"Back to original":loader.HasSuggested(loader.CurrentRecordedId)?"Explore a what-if":"Why unavailable?";
                reviewText.text=loader.CurrentSuggestedId!=null?"MODEL ESTIMATE\n"+(timeline.Play.recommendation?.caveat??"Alternative ball path over recorded player motion."):timeline.Play.IsFilm?Blocker(timeline.Play):loader.HasSuggested(loader.CurrentRecordedId)?"Compare this play with the model's labeled alternative.":"No alternative is available for this play.";
                var receiver=timeline.Play.receiverWhatIf;
                if(loader.Kind==PlayLoader.SourceKind.ReceiverWhatIf && receiver?.HasEstimate==true)
                    reviewText.text=$"MODEL ESTIMATE\n{ReviewUi.Safe(receiver.chosen.name)} → {ReviewUi.Safe(receiver.alternative.name)}\nCompletion {receiver.chosen.p_complete:P0} → {receiver.alternative.p_complete:P0}\nExpected points gain {receiver.epa_gap.expected:+0.00;-0.00;0.00}";
                sourceButton.interactable=!string.IsNullOrEmpty(timeline.Play.sourceVideo?.url);
            }
            errorText.text=lastError==null?"":"Could not open this replay. Try it again from the library.";
            if(!busy&&!string.IsNullOrEmpty(setupTicket)&&setupError==null&&runtime.Status?.backendReady==true)PollSetup();
            if(!busy&&Time.unscaledTime>refreshAt){refreshAt=Time.unscaledTime+8;_=runtime.RefreshAsync();}
        }
        void OnDestroy()
        {
            if(loader!=null){loader.IndexChanged-=RefreshList;loader.PlayLoaded-=OnPlay;loader.LoadFailed-=OnError;}
            if(runtime!=null)runtime.Changed-=RefreshRuntime;
        }
        [Serializable] class Ticket{public string jobId;}
        [Serializable] class Job{public string state,error;public Progress progress;}
        [Serializable] class Progress{public string message;}
    }
}
