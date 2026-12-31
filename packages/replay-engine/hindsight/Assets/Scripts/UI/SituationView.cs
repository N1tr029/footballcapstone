using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using Hindsight.Data;
using UnityEngine.Networking;
using TMPro;
using UnityEngine;
using UnityEngine.UI;
using Rep = Hindsight.UI.MeetingRep;

namespace Hindsight.UI
{
    public sealed partial class TeachingPlaylist
    {
        [Serializable] sealed class SituationFile { public List<Rep> entries = new(); }
        SituationFile situations = new();
        string SituationPath => Path.Combine(directory,"situations.json");
        bool situationReadError, directSituation;
        Button situationButton;
        TextMeshProUGUI situationTitle;
        string lastSituationKey;
        float nextSituationCheck;
        static void CopySituation(Rep from, Rep to)
        {
            if(from==null)return;
            to.down=from.down;to.distance=from.distance;to.ballSpot=from.ballSpot;
            to.period=from.period;to.clock=from.clock;to.margin=from.margin;
        }

        void BuildSituation()
        {
            try
            {
                if(File.Exists(SituationPath))
                {
                    situations=JsonUtility.FromJson<SituationFile>(File.ReadAllText(SituationPath));
                    if(situations?.entries==null || situations.entries.Any(r=>r==null || string.IsNullOrEmpty(r.id)))
                        throw new InvalidDataException();
                }
            }
            catch(Exception){situations=new SituationFile();situationReadError=true;}
            situationButton=ButtonAt(workspace.AppBar,"Situation",1230,14,214,ShowSituation);
            situationTitle=situationButton.GetComponentInChildren<TextMeshProUGUI>();
        }

        void MigrateSituations(string prior,string source)
        {
            if(situationReadError || string.IsNullOrEmpty(prior) || source==prior)return;
            string prefix="range/"+prior+"/";
            if(!situations.entries.Exists(r=>r.id.StartsWith(prefix,StringComparison.Ordinal)))return;
            var updated=new SituationFile();
            foreach(var r in situations.entries)
            {
                if(!r.id.StartsWith(prefix,StringComparison.Ordinal)){updated.entries.Add(r);continue;}
                var copy=r.Clone();
                copy.id="range/"+source+"/"+r.id.Substring(prefix.Length);
                if(!situations.entries.Exists(v=>v.id==copy.id))updated.entries.Add(copy);
            }
            try
            {
                MeetingFiles.Atomic(SituationPath,JsonUtility.ToJson(updated),true);
                situations=updated;
            }
            catch(IOException e){Debug.LogWarning("Could not link saved play situations. "+e.Message);}
            catch(UnauthorizedAccessException e){Debug.LogWarning(e.Message);}
        }

        // A whole highlights tape must never inherit the down of one play.
        // An explicit loop wins over a shot. Reps keep their own breakdown.
        string SituationKey(bool includeLoop=true)
        {
            if(CurrentBounds)return "rep/"+current.id;
            var film=playback.Film;
            var play=loader.CurrentOriginalPlay??playback.Timeline?.Play;
            if(film==null && play!=null && !play.IsFilm)return $"data/{play.gameId}/{play.playId}";
            string source=film?.Id??play?.sourceVideo?.videoId;
            if(string.IsNullOrWhiteSpace(source))return null;
            if(includeLoop && playback.HasLoop && playback.FrameRate>0)
            {
                float origin=film!=null ? 0 : play.sourceVideo.Origin(playback.Timeline.SnapIndex,playback.FrameRate);
                int Tick(float f)=>Mathf.RoundToInt((origin+f/playback.FrameRate)*100);
                return $"range/{source}/{Tick(playback.LoopInFrame)}/{Tick(playback.LoopOutFrame)}";
            }
            string clip=film==null ? play?.clipName : workspace.ClipAtPlayhead();
            if(!string.IsNullOrWhiteSpace(clip))return $"clip/{source}/{clip}";
            return null;
        }

        FilmRead lastRead;
        FilmRead CurrentFilmRead()
        {
            if(CurrentBounds)return current.filmRead;
            if(playback.Film!=null)
                return workspace.FilmReadAt(playback.Film.Id,playback.CurrentFrame);
            var play=loader.CurrentOriginalPlay??playback.Timeline?.Play;
            return play?.IsFilm==true ? play.filmRead : null;
        }

        static Rep FromFilm(FilmRead read)
        {
            if(read==null)return null;
            var r=new Rep{ballSpot=PlaySituation.Spot(read.line)};
            var score=read.scoreboard;
            if(score?.Confirmed==true)
            {
                r.down=score.down.ToString();r.distance=score.distance;
                r.period=score.period;r.clock=score.clock;
                r.margin=score.hasMargin ? score.margin.ToString() : "";
            }
            return r;
        }

        float SourceToPlayback(int frame,FilmRead read)
        {
            if(playback.Timeline!=null)
                return playback.Timeline.SnapIndex+(frame-read.snapSourceFrame)/read.fps*playback.FrameRate;
            return frame/read.fps*playback.FrameRate;
        }

        // For footage still processing or tracked before scoreboard support.
        // Keep results tied to the paused frame and discard late UI updates.
        async void ReadPausedFrame(RectTransform panel,FilmRead existing,Action<FilmRead> done)
        {
            string id=playback.Film?.Id;
            int frame=Mathf.RoundToInt(playback.CurrentFrame);
            string clip=workspace.ClipAtPlayhead();
            if(playback.Film==null)
            {
                var play=loader.CurrentOriginalPlay??playback.Timeline?.Play;
                var src=play?.sourceVideo;
                if(src==null || existing==null || existing.fps<=0){done(null);return;}
                id=src.videoId;frame=existing.snapSourceFrame;clip=play.clipName;
            }
            if(string.IsNullOrEmpty(id) || id.Length!=12 || !id.All(Uri.IsHexDigit)){done(null);return;}
            if(existing?.fps>0)frame=existing.snapSourceFrame;
            string url=loader.ApiBaseUrl+"/video/uploads/"+id+"/situation?frame="+frame;
            if(!string.IsNullOrEmpty(clip))url+="&clip="+UnityWebRequest.EscapeURL(clip);
            FilmRead result=null;
            try
            {
                using var request=UnityWebRequest.Get(url);
                request.timeout=8;
                await request.SendWebRequest();
                if(request.result==UnityWebRequest.Result.Success)
                    result=JsonUtility.FromJson<FilmRead>(request.downloadHandler.text);
            }
            catch(Exception e){Debug.LogWarning("Local scoreboard unavailable. "+e.Message);}
            if(this==null || panel==null || sheet!=panel)return;
            if(result!=null && existing!=null)
            {
                existing.scoreboard=result.scoreboard;
                existing.scanned=result.scanned;
                result=existing;
            }
            done(result);
        }

        Rep SituationFor(string key)
        {
            if(key==null)return null;
            if(CurrentBounds && key=="rep/"+current.id)return current;
            var saved=situations.entries.Find(r=>r.id==key);
            if(saved!=null)return saved;
            if(key.StartsWith("range/"))return SituationFor(SituationKey(false));
            if(!key.StartsWith("data/"))return FromFilm(CurrentFilmRead());
            var play=loader.CurrentOriginalPlay??playback.Timeline?.Play;
            if(play==null)return null;
            return new Rep {
                down=play.down>=1 && play.down<=4 ? play.down.ToString() : "",
                distance=play.yardsToGo>0 ? Mathf.RoundToInt(play.yardsToGo).ToString() : "",
                ballSpot=PlaySituation.Spot(play.lineOfScrimmage),
                period=play.quarter>4 ? "OT" : play.quarter>0 ? play.quarter.ToString() : "",
                clock=play.gameClock
            };
        }

        public bool FitSituation(float width, bool visible)
        {
            bool show=visible && playback.CanPlay && width>=1624;
            situationButton.gameObject.SetActive(show);
            if(!show)return false;
            var rect=(RectTransform)situationButton.transform;
            rect.sizeDelta=new Vector2(Mathf.Min(240,width-1640),44);
            if(width<1800){rect.anchoredPosition=new Vector2(1090,-14);rect.sizeDelta=new Vector2(Mathf.Min(240,width-1490),44);}
            else rect.anchoredPosition=new Vector2(1230,-14);
            if(Time.unscaledTime>=nextSituationCheck)
            {
                nextSituationCheck=Time.unscaledTime+.25f;
                var key=SituationKey();
                var latest=CurrentFilmRead();
                if(key!=lastSituationKey || latest!=lastRead || CurrentBounds)
                {
                    lastSituationKey=key;lastRead=latest;
                    var context=SituationFor(key);
                    var call=context==null ? null : PlaySituation.Read(context);
                    situationTitle.text=call?.Valid==true ? call.Summary.Split('·')[0].Trim() : "Situation";
                }
            }
            return true;
        }

        public void ShowSituation()
        {
            if(!playback.CanPlay || busy)return;
            sequence=false;
            playback.Scrub(playback.CurrentFrame);
            var key=SituationKey();
            var draft=new Rep();
            CopySituation(SituationFor(key),draft);
            if(CurrentBounds)draft=GetRep(CurrentIndex);
            SituationEditor(draft,CurrentBounds?CurrentIndex:-1,key,true);
        }

        void SituationEditor(Rep draft, int index, string key, bool direct, Rep previousDraft=null)
        {
            directSituation=direct;
            var sourceFilm=playback.Film;
            string originalId=sourceFilm?.Id;
            var panel=Sheet("Game situation");
            void Back()
            {
                directSituation=false;
                if(direct)CloseAll();else Edit(index,previousDraft??draft,false);
            }
            var back=panel.GetComponentInChildren<Button>();
            back.onClick.RemoveAllListeners();back.onClick.AddListener(Back);
            string scope=index>=0 ? "This rep" : key==null ? "Preview only. Mark a loop with I and O to save this play." :
                key.StartsWith("range/") ? "This loop" : key.StartsWith("clip/") ? "This film clip" : "This data play";
            ReviewUi.Text(panel,scope,350,37,646,32,17,UiStyle.TextMuted);
            ReviewUi.Text(panel,"DOWN",34,99,216,26,16,UiStyle.TextMuted);
            Button[] downs=new Button[4];
            var inputs=new Dictionary<string,TMP_InputField>();
            void Entry(string field,string name,string hint,float x,float w,int length)
            {
                ReviewUi.Text(panel,name,x,99,w,26,16,UiStyle.TextMuted);
                inputs[field]=Input(panel,hint,MeetingCsv.Value(draft,field),x,131,w,46,length);
            }
            Entry("distance","TO GO","6 or Goal",278,151,4);
            Entry("ballSpot","BALL SPOT","Own 35 / Opp 8",443,212,12);
            Entry("period","QUARTER","1–4 / OT",669,130,2);
            Entry("clock","CLOCK","2:04",813,127,5);
            Entry("margin","OFFENSE MARGIN","-4 / 0 / +3",954,192,4);
            var read=index>=0?draft.filmRead:CurrentFilmRead();
            bool manual=index>=0 || (key!=null && (situations.entries.Exists(r=>r.id==key) ||
                (key.StartsWith("range/") && situations.entries.Exists(r=>r.id==SituationKey(false)))));
            bool dirty=false, loading=false;
            var sourceText=ReviewUi.Text(panel,"",34,189,1110,32,17,UiStyle.TextMuted);
            Button restore=null;
            void Badge()
            {
                var score=read?.scoreboard;
                bool confirmed=score?.Confirmed==true;
                string status=loading ? "Reading local film…" : confirmed ?
                    $"Scoreboard confirmed on {score.frames.Length} frames" : "No confirmed scoreboard read";
                if(!loading && score?.ScoresConfirmed==true)
                    status+=$"   ·   Offense {score.offenseScore}–{score.defenseScore} defense";
                if(read?.line>0)status+="   ·   Spot estimated from "+(read.lineSource=="formation"?"formation":"field lines");
                if(manual || dirty)status+="   ·   Your entries take priority";
                sourceText.text=status;
                if(restore!=null)restore.gameObject.SetActive(confirmed);
            }

            var ribbon=ReviewUi.Panel(panel,"Conversion target",34,236,1112,78,new Color32(29,61,62,255));
            var summaryText=ReviewUi.Text(ribbon,"",20,10,560,56,26,ReviewUi.Mint);
            var target=ReviewUi.Text(ribbon,"",546,10,546,56,23);
            target.alignment=TextAlignmentOptions.MidlineRight;
            TextMeshProUGUI Card(string title,float x,float y,float h,Color color)
            {
                var card=ReviewUi.Panel(panel,title,x,y,547,h,ReviewUi.Surface);
                ReviewUi.Text(card,title,19,13,509,29,17,color);
                var text=ReviewUi.Text(card,"",19,48,508,h-57,20);
                text.enableAutoSizing=true;text.fontSizeMax=20;text.fontSizeMin=16;text.richText=false;
                return text;
            }
            var offense=Card(read?.Movement==true?"OFFENSE   /   ADJUSTMENT":"OFFENSE   /   SITUATION ONLY",34,330,186,ReviewUi.Mint);
            var defense=Card(read?.Movement==true?$"DEFENSE   /   {read.tracked} TRACKED":"DEFENSE   /   WHAT TO CHECK",599,330,186,new Color32(159,209,255,255));
            var watch=Card("FILM ROOM   /   PAUSE AND ASK",34,531,162,ReviewUi.Mint);
            var decision=Card("CLOCK AND FOURTH DOWN",599,531,162,UiStyle.Accent);
            bool hadValues=!string.IsNullOrWhiteSpace(draft.down) || inputs.Values.Any(v=>!string.IsNullOrWhiteSpace(v.text));
            Button apply=null;
            void Draw()
            {
                foreach(var v in inputs)MeetingCsv.Set(draft,v.Key,v.Value.text.Trim());
                var card=PlaySituation.Read(draft);
                card.UseFilm(read,draft);
                Badge();
                for(int i=0;i<downs.Length;i++)
                {
                    bool selected=draft.down==(i+1).ToString();
                    downs[i].GetComponent<Image>().color=selected ? ReviewUi.Mint : ReviewUi.Surface;
                    downs[i].GetComponentInChildren<TextMeshProUGUI>().color=selected ? ReviewUi.Ink : UiStyle.Text;
                }
                summaryText.text=card.Valid?card.Summary:"Set the situation";
                target.text=card.Valid?"Line to gain    "+card.Target:"";
                offense.text=card.Offense??"Choose a down and enter the yards needed to see an offensive option.";
                defense.text=card.Defense??"Compare the defensive response with the look on film.";
                watch.text=card.Watch??"Where are the sticks? Which defender can change the call?";
                decision.text=card.Clock??"Add score and clock to check late-game priorities.";
                string note=read?.Movement==true ?
                    "Estimated from the snap and observed tracks. Check the defender on film. Coverage and outcome are unknown." :
                    (read?.reason??"No verified movement for this play.")+" Suggestions use the situation only.";
                detailError.text=card.Error??note;
                detailError.color=card.Valid ? UiStyle.TextMuted : UiStyle.Accent;
                bool remove=hadValues && string.IsNullOrEmpty(draft.down) && inputs.Values.All(v=>string.IsNullOrWhiteSpace(v.text));
                if(remove)detailError.text="Save to remove the local situation. Any original game data will remain available.";
                if(apply!=null)
                {
                    apply.GetComponentInChildren<TextMeshProUGUI>().text=remove ? "Remove situation" : "Save situation";
                    apply.interactable=(key!=null || index>=0) && (remove || card.Valid);
                }
            }
            for(int i=0;i<4;i++)
            {
                string dn=(i+1).ToString();
                downs[i]=ButtonAt(panel,dn,34+i*58,132,50,()=>{dirty=true;draft.down=dn;Draw();});
            }
            foreach(var field in inputs.Values)field.onValueChanged.AddListener(_=>{dirty=true;Draw();});
            Draw();
            ButtonAt(panel,"Clear fields",34,768,166,()=>{
                dirty=true;draft.down="";
                foreach(var v in inputs.Values)v.SetTextWithoutNotify("");
                Draw();
            });
            ButtonAt(panel,"Cancel",724,768,154,Back);
            apply=ButtonAt(panel,"Save situation",894,768,252,()=>{
                Draw();
                bool cleared=string.IsNullOrEmpty(draft.down) && inputs.Values.All(v=>string.IsNullOrWhiteSpace(v.text));
                if(!cleared && !PlaySituation.Read(draft).Valid)return;
                if(index>=0)
                {
                    if(!SaveDetails(index,draft)){detailError.text=Error;return;}
                }
                else
                {
                    if(situationReadError){detailError.text="The local situation file could not be read. Existing entries were preserved.";return;}
                    if(key==null)return;
                    if(sourceFilm!=null && sourceFilm.Id!=originalId && key.StartsWith("range/"+originalId+"/",StringComparison.Ordinal))
                        key="range/"+sourceFilm.Id+key.Substring(("range/"+originalId).Length);
                    var next=new SituationFile {entries=situations.entries.FindAll(r=>r.id!=key)};
                    draft.id=key;
                    if(!cleared)next.entries.Add(draft);
                    try{MeetingFiles.Atomic(SituationPath,JsonUtility.ToJson(next),true);}
                    catch(Exception e){detailError.text=ReviewUi.Safe(e.Message);return;}
                    situations=next;
                }
                lastSituationKey=null;nextSituationCheck=0;directSituation=false;
                if(direct)CloseAll();else Open();
            },true);
            void FillFromFilm()
            {
                var values=FromFilm(read);
                if(values==null)return;
                draft.down=values.down;
                foreach(var v in inputs)v.Value.SetTextWithoutNotify(MeetingCsv.Value(values,v.Key)??"");
                manual=false;dirty=false;Draw();
            }
            restore=ButtonAt(panel,"Use film",212,768,142,FillFromFilm);
            if(read?.Movement==true && read.fps>0 && direct && !OnAngle)
            {
                void Jump(string label,int frame,float x)
                {
                    float t=SourceToPlayback(frame,read);
                    if(t<0 || t>playback.LastFrame || (playback.HasLoop &&
                        (t<playback.LoopInFrame || t>playback.LoopOutFrame)))return;
                    ButtonAt(panel,label,x,768,145,()=>{CloseAll();playback.Scrub(t);workspace.Preview.Highlight(read);});
                }
                Jump("Snap",read.snapSourceFrame,370);
                Jump($"+{read.seconds:0.0}s",read.readSourceFrame,529);
            }
            Draw();
            if(direct && index<0 && read?.scanned!=true &&
                (sourceFilm!=null || playback.Timeline?.Play.IsFilm==true))
            {
                loading=true;Badge();
                ReadPausedFrame(panel,read,fresh=>{
                    loading=false;
                    if(fresh!=null)
                    {
                        read=fresh;
                        lastSituationKey=null;
                        if(!manual && !dirty && !inputs.Values.Any(v=>v.isFocused) && read.scoreboard?.Confirmed==true)
                        {FillFromFilm();return;}
                    }
                    Draw();
                });
            }
        }
    }
}
