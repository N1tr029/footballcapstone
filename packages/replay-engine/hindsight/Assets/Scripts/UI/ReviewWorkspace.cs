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
        Button uploadsTab,dataTab,headerUploads,headerData,closeLibrary,allPlays,suggestedPlays,uploadAction;Button[] cameraButtons;
        bool uploadWasBusy;
        PlayLoader.SourceKind libraryKind=PlayLoader.SourceKind.Video;
        public bool IsNavigationOpen => IsWhatIfNoticeOpen || home.gameObject.activeSelf || settings.gameObject.activeSelf || uploader.IsOpen;
        ClipRow[] repairs=Array.Empty<ClipRow>();bool fetchingRepairs,suggestedOnly;
        Button review,sourceButton,setupButton;string filter="",lastError,setupError;bool busy;float refreshAt;string setupTicket;

        public void Init(PlayLoader l,PlaybackController p,CameraRig rig,VideoUploadPanel upload)
        {
            loader=l;playback=p;cameras=rig;uploader=upload;runtime=l.GetComponent<DesktopRuntime>()??l.gameObject.AddComponent<DesktopRuntime>();
            foreach(var camera in new[]{cameras.TopDown,cameras.Broadcast,cameras.Follow})camera.rect=new Rect(0,.21f,.8f,.60f); // height is refit to the UI by PlaybackHud.LateUpdate
            var bar=ReviewUi.Panel(transform,"Application navigation",0,0,1920,72,ReviewUi.Ink);
            AppBar=bar;bar.anchorMin=new Vector2(0,1);bar.anchorMax=Vector2.one;bar.sizeDelta=new Vector2(0,72);
            ReviewUi.Text(bar,"HINDSIGHT",26,19,190,36,25,ReviewUi.Mint);
            headerData=ReviewUi.Button(bar,"Data",240,14,120,44,OpenData);
            headerUploads=ReviewUi.Button(bar,"Video uploads",372,14,200,44,OpenMyVideos);
            connection=ReviewUi.Text(bar,"Connecting…",600,25,280,28,15,UiStyle.TextMuted);
            uploadAction=ReviewUi.Button(bar,"Upload video",0,14,180,44,OpenUpload,true);Right(uploadAction,210);
            Right(ReviewUi.Button(bar,"Settings & help",0,14,170,44,OpenHelp),24);
            var contextBar=ReviewUi.Panel(transform,"Current game and clip",18,86,1494,84);
            contextBar.anchorMin=new Vector2(0,1);contextBar.anchorMax=Vector2.one;
            contextBar.sizeDelta=new Vector2(-406,84);ContextBar=contextBar;

            var panel=ReviewUi.Panel(transform,"Replay tools",0,88,350,798);
            panel.anchorMin=panel.anchorMax=panel.pivot=Vector2.one;panel.anchoredPosition=new Vector2(-18,-88);
            ReviewUi.Text(panel,"CAMERA VIEW",22,20,305,28,16,ReviewUi.Mint);
            cameraButtons=new[]{
                ReviewUi.Button(panel,"Overhead",22,58,145,42,()=>cameras.SetView(CameraRig.View.TopDown)),
                ReviewUi.Button(panel,"Sideline",183,58,145,42,()=>cameras.SetView(CameraRig.View.Broadcast)),
                ReviewUi.Button(panel,"Player POV",22,112,145,42,()=>cameras.SetView(CameraRig.View.FirstPerson)),
                ReviewUi.Button(panel,"Follow player",183,112,145,42,()=>cameras.SetView(CameraRig.View.ThirdPerson))};
            var follow=ReviewUi.Rect(panel,"Choose player",22,170,306,38);
            follow.gameObject.AddComponent<FollowPicker>().Init(playback,cameras,22);
            cameraHint=ReviewUi.Text(panel,"",22,220,305,46,17,UiStyle.TextMuted);
            reviewHeading=ReviewUi.Text(panel,"SUGGESTED PLAY",22,290,305,28,16,ReviewUi.Mint);
            reviewText=ReviewUi.Text(panel,"Choose a play to see its suggestion status.",22,330,305,112,19,UiStyle.TextMuted);
            review=ReviewUi.Button(panel,"Show suggested play",22,454,306,48,ShowCurrentWhatIf,true);
            ReviewUi.Button(panel,"Explore other what-ifs",22,514,306,44,OpenExplore);
            sourceButton=ReviewUi.Button(panel,"Watch original video",22,570,306,40,()=>preview.Toggle());
            ReviewUi.Text(panel,"PLAYERS",22,620,305,28,16,ReviewUi.Mint);
            teamText=ReviewUi.Text(panel,"Choose a play to see its teams.",22,652,305,52,20);
            countText=ReviewUi.Text(panel,"—",22,710,305,32,24);
            countHint=ReviewUi.Text(panel,"observed now / tracked in this clip",22,746,305,24,15,UiStyle.TextMuted);
            errorText=ReviewUi.Text(panel,"",22,774,305,22,13,new Color(1,.6f,.5f));
            BuildHome();BuildSettings();
            var previewRoot=new GameObject("Source preview",typeof(RectTransform));previewRoot.transform.SetParent(transform,false);
            var rect=(RectTransform)previewRoot.transform;rect.anchorMin=Vector2.zero;rect.anchorMax=Vector2.one;rect.sizeDelta=Vector2.zero;
            preview=previewRoot.AddComponent<SourcePreview>();preview.Init(loader,playback);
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
            dataTab=ReviewUi.Button(navigation,"Data",24,150,216,50,OpenData);
            uploadsTab=ReviewUi.Button(navigation,"Video uploads",24,214,216,50,OpenMyVideos);
            ReviewUi.Button(navigation,"+ Upload video",24,296,216,48,OpenUpload,true);
            ReviewUi.Text(navigation,"Choose a game or an uploaded video, then open a play.",26,390,210,110,20,UiStyle.TextMuted);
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
            ReviewUi.Text(box,"Select a play. Camera views and Suggested play stay with that selection.",302,764,912,32,17,UiStyle.TextMuted);
        }
        void BuildSettings()
        {
            settings=ReviewUi.Panel(transform,"Settings and help",0,0,1920,1080,new Color32(9,17,24,250));
            settings.anchorMin=Vector2.zero;settings.anchorMax=Vector2.one;settings.offsetMin=settings.offsetMax=Vector2.zero;
            var box=ReviewUi.Panel(settings,"Help",0,0,850,700);box.anchorMin=box.anchorMax=box.pivot=new Vector2(.5f,.5f);box.anchoredPosition=Vector2.zero;
            ReviewUi.Text(box,"Settings & help",32,26,650,52,34,ReviewUi.Mint);ReviewUi.Button(box,"Close",686,30,130,44,CloseHelp);
            ReviewUi.Text(box,"Data: choose a game and a play from tracking data.\nVideo uploads: upload a video and choose one of its clips.\n\nUse Camera view to choose Overhead, Sideline, Player POV or Follow player. Suggested play shows a model alternative for the selected play when enough evidence is available.",32,106,780,210,23);
            setupText=ReviewUi.Text(box,"Checking analysis setup…",32,334,780,76,21,UiStyle.TextMuted);
            setupButton=ReviewUi.Button(box,"Set up analysis",32,426,780,48,Setup,true);
            ReviewUi.Button(box,"Try an example video",32,492,780,46,()=>{settings.gameObject.SetActive(false);OpenLibrary(PlayLoader.SourceKind.VideoExamples);});
            ReviewUi.Text(box,"Space: play/pause · arrows: frame by frame · S: original / suggested\nL: library · U: upload · H: help · C: camera · Esc: close",32,590,780,64,18,UiStyle.TextMuted);
            settings.gameObject.SetActive(false);
        }
        public void OpenHome()=>OpenLibrary(loader.CurrentPlay==null?PlayLoader.SourceKind.Video:loader.CurrentKind);
        public void OpenMyVideos()=>OpenLibrary(PlayLoader.SourceKind.Video);
        public void OpenData()=>OpenLibrary(runtime.Status?.backendReady==true?PlayLoader.SourceKind.Backend:PlayLoader.SourceKind.StreamingAssets);
        void OpenLibrary(PlayLoader.SourceKind kind)
        {
            if(loader.IsLoading||busy)return;
            if(playback.Timeline!=null)playback.Scrub(playback.CurrentFrame);
            libraryKind=kind;home.gameObject.SetActive(true);home.SetAsLastSibling();
            if(loader.CurrentKind!=kind||loader.Index==null)Switch(kind);else RefreshList();RefreshRepairs();
        }
        void CloseHome(){if(loader.CurrentPlay!=null)home.gameObject.SetActive(false);}
        public void OpenHelp(){if(playback.Timeline!=null)playback.Scrub(playback.CurrentFrame);settings.gameObject.SetActive(true);settings.SetAsLastSibling();RefreshRuntime();}
        void CloseHelp(){settings.gameObject.SetActive(false);}
        public void OpenUpload()
        {
            if(runtime.Status?.analysisReady!=true){OpenHelp();return;}
            if(playback.Timeline!=null)playback.Scrub(playback.CurrentFrame);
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
            if(content==null)return;
            foreach(Transform child in content)Destroy(child.gameObject);
            bool uploads=libraryKind==PlayLoader.SourceKind.Video;
            bool example=libraryKind==PlayLoader.SourceKind.VideoExamples;
            bool data=!uploads&&!example;
            libraryTitle.text=uploads?"Video uploads":example?"Example videos":"Data";
            libraryIntro.text=uploads?"Your uploaded videos and the clips created from each one.":example?"Try video analysis with example footage. Your uploads stay separate.":"Choose a game and review plays from its tracking data.";
            closeLibrary.interactable=loader.CurrentPlay!=null;
            SelectTab(uploadsTab,!data);SelectTab(dataTab,data);
            allPlays.gameObject.SetActive(data);suggestedPlays.gameObject.SetActive(data);SelectTab(allPlays,!suggestedOnly);SelectTab(suggestedPlays,suggestedOnly);
            bool current=loader.CurrentKind==libraryKind;
            libraryContext.text=data?(current?loader.CurrentCollection:"Opening game…"):example?"Example footage":"Uploaded videos";
            var sources=new HashSet<string>();if(current)foreach(var entry in loader.Plays)sources.Add(entry.sourceId??entry.sourceName??entry.id);
            if(uploads)foreach(var clip in repairs)sources.Add(string.IsNullOrEmpty(clip.sourceVideoId)?clip.clip:clip.sourceVideoId);
            int analyzing=Array.FindAll(repairs,c=>uploader.IsAnalyzingClip(c.clip,c.sourceVideoId)).Length;
            string pendingDetail=analyzing>0?$"{analyzing} analyzing · {repairs.Length-analyzing} awaiting tracking":$"{repairs.Length} awaiting tracking";
            libraryContextDetail.text=data?(current?$"{loader.Plays.Count} plays · Game {loader.Index?.gameId}":"Loading tracking data…"):example?"Select an example clip below":$"{Plural(sources.Count,"video")} · {Plural(current?loader.Plays.Count:0,"ready clip")} · {pendingDetail}";
            float y=0;string lastSource=null;int shown=0;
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
                ReviewUi.Text(card,ReviewUi.Safe(title),16,6,468,30,20);ReviewUi.Text(card,inProgress?"Analyzing automatically…":"Tracking needed",16,42,468,25,16,UiStyle.TextMuted);
                ReviewUi.Button(card,"Watch",500,16,164,46,()=>Application.OpenURL(loader.ApiBaseUrl+"/video/clips/"+UnityWebRequest.EscapeURL(name)+"/source-preview.mp4"));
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
        [Serializable] class ClipRow{public string clip,displayTitle,sourceVideoId,sourceFilename;public bool hasTrack,hasRawTrack;}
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
            if(play.analysisReady)return "A pass or spatial review is ready for this clip.";
            string all=string.Join(" ",play.analysisBlockers??Array.Empty<string>()).ToLowerInvariant();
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
            if(playback.Timeline!=null)playback.Scrub(playback.CurrentFrame);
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
            if(playback.Timeline!=null)playback.Scrub(playback.CurrentFrame);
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
            connection.text=uploader.IsBusy?"Analyzing your video…":runtime.Status?.analysisReady==true?"Ready to analyze videos":runtime.Status?.backendReady==true?"Video setup needed":"Analysis offline";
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
            {if(uploader.IsOpen)uploader.Toggle();else if(IsWhatIfNoticeOpen)CloseWhatIfNotice();else if(settings.gameObject.activeSelf)CloseHelp();else CloseHome();}
            if(uploadWasBusy!=uploader.IsBusy){uploadWasBusy=uploader.IsBusy;RefreshRuntime();RefreshList();}
            if(loader.CurrentPlay==null&&!uploader.IsOpen&&!settings.gameObject.activeSelf&&!home.gameObject.activeSelf)home.gameObject.SetActive(true);
            SelectTab(headerData,loader.CurrentKind!=PlayLoader.SourceKind.Video&&loader.CurrentKind!=PlayLoader.SourceKind.VideoExamples);
            SelectTab(headerUploads,loader.CurrentKind==PlayLoader.SourceKind.Video||loader.CurrentKind==PlayLoader.SourceKind.VideoExamples);
            for(int i=0;i<cameraButtons.Length;i++)SelectTab(cameraButtons[i],(int)cameras.Current==i);
            cameraHint.text=cameras.Current switch {
                CameraRig.View.FirstPerson=>"POV · Choose a player above to see through their eyes.",
                CameraRig.View.ThirdPerson=>"Follow · Choose a player above to follow behind them.",
                CameraRig.View.Broadcast=>"Sideline · Watch the play in 3D.",
                _=>"Overhead · See the whole field."};
            var timeline=playback.Timeline;
            if(timeline!=null)
            {
                countText.text=timeline.VisiblePlayers(playback.CurrentFrame)+" / "+timeline.Players.Length;
                int at=Mathf.Clamp(Mathf.RoundToInt(playback.CurrentFrame),0,timeline.FrameCount-1);
                bool illustrated=timeline.Play.simulated&&(timeline.Play.simulationStartFrameId<=0||timeline.Play.frames[at].frameId>=timeline.Play.simulationStartFrameId);
                countHint.text=illustrated?"shown / roster · illustrated positions":"observed now / tracked in this clip";
                if(illustrated){int shown=0;for(int p=0;p<timeline.Players.Length;p++)if(timeline.PlayerVisible(p,playback.CurrentFrame))shown++;countText.text=shown+" / "+timeline.Players.Length;}
                var report=loader.CurrentSuggestedId==null?loader.ReviewWithoutReplay(loader.CurrentRecordedId):null;
                bool available=loader.HasSuggested(loader.CurrentRecordedId)||report!=null;
                reviewHeading.text=timeline.Play.scenario?.author=="user"?"YOUR WHAT-IF":timeline.Play.reviewOnly?"MODEL REVIEW":"SUGGESTED PLAY";
                review.interactable=!loader.IsLoading&&(available||loader.CurrentSuggestedId!=null);
                bool supported=loader.OriginalTargetSupported(loader.CurrentRecordedId);
                review.GetComponentInChildren<TextMeshProUGUI>().text=loader.IsLoading?"Preparing suggested play…":timeline.Play.reviewOnly?"Read model review":loader.CurrentSuggestedId!=null?"Back to original play":report!=null?"Read suggested play":available?"Show suggested play":supported?"Suggested play matches actual play":"Suggested play unavailable";
                reviewText.text=timeline.Play.reviewOnly?SuggestionSummary(timeline):loader.CurrentSuggestedId!=null?SuggestionSummary(timeline):report!=null?WrittenCall(report)+".\nRead its recommendation and evidence. No alternate replay was generated.":supported?"Original target supported.\nThe model reviewed this pass and found no clear receiver improvement.":timeline.Play.IsFilm?Blocker(timeline.Play):available?"Compare a different receiver from the throw. Earlier frames are the original play.":"No supported pass comparison is available. This model reviews pass targets, not every play type.";
                var receiver=timeline.Play.receiverWhatIf;
                if(loader.Kind==PlayLoader.SourceKind.ReceiverWhatIf && receiver?.HasEstimate==true)
                    reviewText.text=$"MODEL ESTIMATE\n{ReviewUi.Safe(receiver.chosen.name)} → {ReviewUi.Safe(receiver.alternative.name)}\nCompletion {receiver.chosen.p_complete:P0} → {receiver.alternative.p_complete:P0}\nExpected points gain {receiver.epa_gap.expected:+0.00;-0.00;0.00}";
                sourceButton.gameObject.SetActive(!string.IsNullOrEmpty(timeline.Play.sourceVideo?.url));
            }
            errorText.text=lastError==null?"":ReviewUi.Safe(lastError);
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
