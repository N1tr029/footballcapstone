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
        RectTransform home,content,whatIfNotice;TextMeshProUGUI connection,setupText,teamText,countText,reviewText,errorText;
        public bool IsWhatIfNoticeOpen => whatIfNotice != null && whatIfNotice.gameObject.activeSelf;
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
            Right(ReviewUi.Button(bar,"Library",0,14,150,44,OpenHome),420);
            Right(ReviewUi.Button(bar,"Upload video",0,14,160,44,OpenUpload,true),240);
            Right(ReviewUi.Button(bar,"Setup & help",0,14,180,44,OpenHome),24);
            var panel=ReviewUi.Panel(transform,"Review inspector",0,160,350,690);
            panel.anchorMin=panel.anchorMax=panel.pivot=Vector2.one;panel.anchoredPosition=new Vector2(-18,-160);
            ReviewUi.Text(panel,"TRACKING & TEAMS",22,20,305,30,17,ReviewUi.Mint);
            teamText=ReviewUi.Text(panel,"Load a replay to see its roster.",22,64,305,132,22);
            countText=ReviewUi.Text(panel,"—",22,210,305,70,36);
            ReviewUi.Text(panel,"observed / retained players",22,278,305,30,17,UiStyle.TextMuted);
            ReviewUi.Text(panel,"WHAT-IF FOR THIS PLAY",22,340,305,30,17,ReviewUi.Mint);
            reviewText=ReviewUi.Text(panel,"Choose a passing clip or a recorded example.",22,383,305,110,20,UiStyle.TextMuted);
            review=ReviewUi.Button(panel,"Show what-if",22,506,306,48,ShowCurrentWhatIf,true);
            sourceButton=ReviewUi.Button(panel,"Original footage",22,570,306,44,()=>preview.Toggle());
            errorText=ReviewUi.Text(panel,"",22,627,305,47,15,new Color(1,.6f,.5f));
            BuildHome();
            var previewRoot=new GameObject("Source preview",typeof(RectTransform));previewRoot.transform.SetParent(transform,false);
            var rect=(RectTransform)previewRoot.transform;rect.anchorMin=Vector2.zero;rect.anchorMax=Vector2.one;rect.sizeDelta=Vector2.zero;
            preview=previewRoot.AddComponent<SourcePreview>();preview.Init(loader,playback);
            loader.IndexChanged+=RefreshList;loader.PlayLoaded+=OnPlay;loader.LoadFailed+=OnError;runtime.Changed+=RefreshRuntime;
            setupTicket=PlayerPrefs.GetString("Hindsight.SetupTicket","");
            // Resume after the bundled backend has started.
            if(PlayerPrefs.GetInt("Hindsight.Onboarded",0)==0)OpenHome();
            RefreshRuntime();
        }
        static void Right(Button button,float right)
        {var r=(RectTransform)button.transform;r.anchorMin=r.anchorMax=r.pivot=Vector2.one;r.anchoredPosition=new Vector2(-right,-14);}

        void BuildHome()
        {
            home=ReviewUi.Panel(transform,"Review library",0,0,1920,1080,new Color32(9,17,24,250));
            home.anchorMin=Vector2.zero;home.anchorMax=Vector2.one;home.offsetMin=home.offsetMax=Vector2.zero;
            var box=ReviewUi.Panel(home,"Library workspace",0,0,1260,900);box.anchorMin=box.anchorMax=box.pivot=new Vector2(.5f,.5f);box.anchoredPosition=Vector2.zero;
            ReviewUi.Text(box,"YOUR FILM. A CLEARER VIEW.",32,30,1000,50,34,ReviewUi.Mint);
            ReviewUi.Text(box,"Upload / Analyze / Review. Follow every retained player and inspect the model's alternative.",32,88,1170,62,22,UiStyle.TextMuted);
            ReviewUi.Button(box,"Upload a video",32,164,210,52,OpenUpload,true);
            ReviewUi.Button(box,"Video clips",258,164,235,52,()=>Switch(PlayLoader.SourceKind.Video));
            ReviewUi.Button(box,"Recorded game",509,164,205,52,()=>Switch(PlayLoader.SourceKind.Backend));
            ReviewUi.Button(box,"Example what-ifs",730,164,225,52,()=>Switch(PlayLoader.SourceKind.ReceiverWhatIf));
            ReviewUi.Button(box,"Close",1115,30,112,44,CloseHome);
            setupText=ReviewUi.Text(box,"Checking local analysis…",32,242,820,72,20,UiStyle.TextMuted);
            setupButton=ReviewUi.Button(box,"Set up analysis",900,242,325,48,Setup,true);
            var input=ReviewUi.Panel(box,"Search",32,330,1195,48,new Color32(35,51,63,255));
            var search=input.gameObject.AddComponent<TMP_InputField>();
            var text=ReviewUi.Text(input,"",14,4,1160,40,20);var placeholder=ReviewUi.Text(input,"Search this library…",14,4,1160,40,20,UiStyle.TextMuted);
            search.textViewport=input;search.textComponent=text;search.placeholder=placeholder;
            search.onValueChanged.AddListener(value=>{filter=value;RefreshList();});
            var viewport=ReviewUi.Panel(box,"Plays",32,398,1195,415,new Color32(15,26,35,255));viewport.gameObject.AddComponent<RectMask2D>();
            var scroll=viewport.gameObject.AddComponent<ScrollRect>();scroll.horizontal=false;scroll.movementType=ScrollRect.MovementType.Clamped;
            content=ReviewUi.Rect(viewport,"Library entries",0,0,1195,415);content.anchorMin=new Vector2(0,1);content.anchorMax=Vector2.one;
            scroll.viewport=viewport;scroll.content=content;
            ReviewUi.Text(box,"Filled actors are observed. ~ marks an estimated position. Kit colors identify teams even when offense is unknown.",32,837,1195,42,17,UiStyle.TextMuted);
            home.gameObject.SetActive(false);
        }
        public void OpenHome(){home.gameObject.SetActive(true);home.SetAsLastSibling();RefreshList();RefreshRuntime();RefreshRepairs();}
        void CloseHome(){home.gameObject.SetActive(false);PlayerPrefs.SetInt("Hindsight.Onboarded",1);PlayerPrefs.Save();}
        public void OpenUpload()
        {
            if(runtime.Status?.analysisReady!=true){OpenHome();setupText.text=runtime.Message;return;}
            CloseHome();uploader.Toggle();
        }
        async void Switch(PlayLoader.SourceKind source)
        {
            if(busy)return;busy=true;
            try
            {
                if(runtime.Status?.backendReady!=true && !await runtime.EnsureAsync(loader.ApiBaseUrl))source=PlayLoader.SourceKind.StreamingAssets;
                await loader.SwitchSourceAsync(source);RefreshList();RefreshRepairs();
            }
            finally{busy=false;}
        }
        void RefreshList()
        {
            if(content==null)return;
            foreach(Transform child in content)Destroy(child.gameObject);
            int row=0;
            for(int i=0;i<loader.Plays.Count;i++)
            {
                int index=i;var entry=loader.Plays[i];string title=string.IsNullOrEmpty(entry.whatIfLabel)?entry.description??entry.id:"What-if: "+entry.whatIfLabel+" · "+entry.description;
                if(!string.IsNullOrEmpty(filter)&&title.IndexOf(filter,StringComparison.OrdinalIgnoreCase)<0)continue;
                string label=loader.HasSuggested(entry.id)?"What-if available":"Replay";
                var button=ReviewUi.Button(content,ReviewUi.Safe(title),10,row*68+6,1173,60,()=>Choose(index));
                var text=button.GetComponentInChildren<TextMeshProUGUI>();text.alignment=TextAlignmentOptions.MidlineLeft;
                text.rectTransform.sizeDelta=new Vector2(900,58);
                ReviewUi.Text(button.transform,label,940,16,212,30,16,loader.HasSuggested(entry.id)?ReviewUi.Mint:UiStyle.TextMuted);row++;
            }
            if(loader.Kind==PlayLoader.SourceKind.Video)
            foreach(var clip in repairs)
            {
                if(!string.IsNullOrEmpty(filter)&&clip.clip.IndexOf(filter,StringComparison.OrdinalIgnoreCase)<0)continue;
                string name=clip.clip;
                ReviewUi.Button(content,"Rebuild older clip: "+ReviewUi.Safe(name),10,row*68+6,1173,60,()=>{CloseHome();uploader.Reanalyze(name);});row++;
            }
            content.sizeDelta=new Vector2(0,Mathf.Max(415,row*68+8));
            if(row==0)ReviewUi.Text(content,loader.IsLoading?"Loading your library…":"No matching replays. Upload a video or choose another library.",24,24,1100,80,22,UiStyle.TextMuted);
        }
        async void RefreshRepairs()
        {
            if(fetchingRepairs||runtime.Status?.backendReady!=true)return;fetchingRepairs=true;
            try
            {
                using var request=UnityWebRequest.Get(loader.ApiBaseUrl+"/video/clips");await request.SendWebRequest();Check(request);
                var rows=JsonUtility.FromJson<ClipRows>(request.downloadHandler.text)?.clips??Array.Empty<ClipRow>();
                repairs=Array.FindAll(rows,c=>c.hasRawTrack&&!c.hasTrack);RefreshList();
            }
            catch(Exception){repairs=Array.Empty<ClipRow>();}
            finally{fetchingRepairs=false;}
        }
        [Serializable] class ClipRows{public ClipRow[] clips;}
        [Serializable] class ClipRow{public string clip;public bool hasTrack,hasRawTrack;}
        async void Choose(int index){CloseHome();await loader.LoadAtAsync(index);}
        void OnError(string message){lastError=message;}
        void OnPlay(PlayData play)
        {
            CloseWhatIfNotice();
            lastError=null;var groups=new SortedDictionary<string,List<PlayerInfo>>(StringComparer.OrdinalIgnoreCase);
            foreach(var player in play.players){string club=player.club??"unknown";if(!groups.ContainsKey(club))groups[club]=new();groups[club].Add(player);}
            string teams=$"<b>{play.players.Length} retained players</b>\n";
            foreach(var pair in groups)
            {
                var kit=TeamColors.ForPlayer(pair.Value[0],play);string name=pair.Key=="teamA"?"Team A":pair.Key=="teamB"?"Team B":pair.Key=="unknown"?"Unassigned":pair.Key;
                teams+=$"<color=#{ColorUtility.ToHtmlStringRGB(Color.Lerp(kit.Jersey,Color.white,.4f))}>{ReviewUi.Safe(name)}</color>  <b>{pair.Value.Count}</b>\n";
            }
            teamText.text=teams;RefreshList();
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
            connection.text=runtime.Status?.analysisReady==true?"LOCAL ANALYSIS READY":runtime.Status?.backendReady==true?"REVIEW READY · SETUP AVAILABLE":"OFFLINE SAMPLES";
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
            if(IsWhatIfNoticeOpen&&UnityEngine.InputSystem.Keyboard.current?.escapeKey.wasPressedThisFrame==true)CloseWhatIfNotice();
            var timeline=playback.Timeline;
            if(timeline!=null)
            {
                countText.text=timeline.VisiblePlayers(playback.CurrentFrame)+" / "+timeline.Players.Length;
                review.interactable=!loader.IsLoading&&loader.CurrentPlay!=null;
                review.GetComponentInChildren<TextMeshProUGUI>().text=loader.IsLoading?"Loading review…":loader.CurrentSuggestedId!=null?"Show actual play":loader.HasSuggested(loader.CurrentRecordedId)?"Show what-if":"Why unavailable?";
                reviewText.text=loader.CurrentSuggestedId!=null?"MODEL ESTIMATE\n"+(timeline.Play.recommendation?.caveat??"Alternative ball path over recorded player motion."):timeline.Play.IsFilm?Blocker(timeline.Play):loader.HasSuggested(loader.CurrentRecordedId)?"Compare this play with the model's labeled alternative.":"No alternative is available for this play.";
                var receiver=timeline.Play.receiverWhatIf;
                if(loader.Kind==PlayLoader.SourceKind.ReceiverWhatIf && receiver?.HasEstimate==true)
                    reviewText.text=$"MODEL ESTIMATE\n{ReviewUi.Safe(receiver.chosen.name)} → {ReviewUi.Safe(receiver.alternative.name)}\nCompletion {receiver.chosen.p_complete:P0} → {receiver.alternative.p_complete:P0}\nExpected points gain {receiver.epa_gap.expected:+0.00;-0.00;0.00}";
                sourceButton.interactable=!string.IsNullOrEmpty(timeline.Play.sourceVideo?.url);
            }
            errorText.text=lastError==null?"":"Review could not load. Select What-if to retry.";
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
