using Hindsight.Playback;
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using TMPro;
using UnityEngine;
using UnityEngine.Events;
using UnityEngine.UI;
using Rep = Hindsight.UI.MeetingRep;

namespace Hindsight.UI
{
    public sealed partial class TeachingPlaylist
    {
        int[] filtered = Array.Empty<int>();
        RectTransform overlay, listBox, rows, sheet, controls;
        TextMeshProUGUI summary, status, pageLabel, detailError, solution;
        TMP_InputField label, search;
        Button save, earlier, later, all, askButton, undoButton, previous, following, angleButton, question;
        MeetingDrawing showLayer;
        Rep confirming;
        string[] mappingHeaders;
        Dictionary<string,string> columnMap;
        static readonly CultureInfo Inv=CultureInfo.InvariantCulture;

        static Button ButtonAt(Transform p,string text,float x,float y,float w,UnityAction action,bool primary=false)
        {
            var b=ReviewUi.Button(p,text,x,y,w,44,action,primary);
            var t=b.GetComponentInChildren<TextMeshProUGUI>();t.fontSize=18;
            t.enableAutoSizing=true;t.fontSizeMin=14;t.fontSizeMax=18;
            t.textWrappingMode=TextWrappingModes.NoWrap;
            return b;
        }

        static TMP_InputField Input(Transform panel,string hint,string value,float x,float y,float w,float h=46,int max=140)
        {
            var box=ReviewUi.Panel(panel,hint,x,y,w,h,ReviewUi.Surface);
            var input=box.gameObject.AddComponent<TMP_InputField>();
            var field=ReviewUi.Rect(box,"Viewport",12,5,w-24,h-10);
            field.gameObject.AddComponent<RectMask2D>();
            var text=ReviewUi.Text(field,"",0,0,w-24,h-10,18);
            var placeholder=ReviewUi.Text(field,hint,0,0,w-24,h-10,17,UiStyle.TextMuted);
            text.richText=false;text.raycastTarget=false;
            if(h<60)
            {
                text.textWrappingMode=TextWrappingModes.NoWrap;
                text.alignment=placeholder.alignment=TextAlignmentOptions.MidlineLeft;
            }
            else input.lineType=TMP_InputField.LineType.MultiLineNewline;
            input.textViewport=field;input.textComponent=text;input.placeholder=placeholder;
            input.characterLimit=max;input.richText=false;input.SetTextWithoutNotify(value??"");
            return input;
        }

        RectTransform Box(string title)
        {
            var panel=ReviewUi.Panel(overlay,title,0,0,1180,842,ReviewUi.Ink);
            panel.anchorMin=panel.anchorMax=panel.pivot=Vector2.one*.5f;
            panel.anchoredPosition=Vector2.zero;
            ReviewUi.Text(panel,title,34,28,645,48,31,ReviewUi.Mint);
            return panel;
        }
        RectTransform Sheet(string title)
        {
            if(sheet!=null){sheet.gameObject.SetActive(false);Destroy(sheet.gameObject);}
            listBox.gameObject.SetActive(false);
            overlay.gameObject.SetActive(true);overlay.SetAsLastSibling();
            sheet=Box(title);
            detailError=ReviewUi.Text(sheet,"",34,704,1100,60,18,UiStyle.Accent);
            ButtonAt(sheet,"Back",1018,26,128,Close);
            return sheet;
        }

        void Build()
        {
            controls=ReviewUi.Rect(workspace.AppBar,"Meeting controls",458,14,448,44);
            previous=ButtonAt(controls,"Prev",0,0,82,()=>StepRep(-1));
            following=ButtonAt(controls,"Next",90,0,82,()=>StepRep(1));
            angleButton=ButtonAt(controls,"Angle B",180,0,120,()=>SwitchAngle());
            question=ButtonAt(controls,"Prompt",308,0,136,()=>{if(string.IsNullOrWhiteSpace(current.prompt))Details(CurrentIndex);else Ask();});
            controls.gameObject.SetActive(false);
            overlay=ReviewUi.Panel(transform,"Teaching playlist",0,0,0,0,UiStyle.Scrim);
            overlay.anchorMin=Vector2.zero;overlay.anchorMax=Vector2.one;
            overlay.offsetMin=overlay.offsetMax=Vector2.zero;
            listBox=Box("Teaching playlist");
            undoButton=ButtonAt(listBox,"Undo",444,26,98,()=>{if(Undo())status.text="Last edit undone.";});
            ButtonAt(listBox,"Files",552,26,108,Files);
            askButton=ButtonAt(listBox,"Ask first",670,26,150,()=>{ask=!ask;Refresh();});
            all=ButtonAt(listBox,"Play all",830,26,178,()=>{var ids=Visible();if(ids.Length>0)Play(ids[0],true);},true);
            ButtonAt(listBox,"Close",1018,26,128,Close);
            summary=ReviewUi.Text(listBox,"",34,91,1100,32,19);
            label=Input(listBox,"Name the rep","",34,136,448,46,64);
            label.onSubmit.AddListener(_=>Submit());
            save=ButtonAt(listBox,"Save rep",494,137,136,Submit,true);
            search=Input(listBox,"Filter by field or tag, e.g. down=3 concept=mesh","",650,136,496);
            search.onValueChanged.AddListener(value=>Filter(value));
            status=ReviewUi.Text(listBox,"",34,199,1095,48,17,UiStyle.TextMuted);
            rows=ReviewUi.Rect(listBox,"Rep order",34,252,1112,476);
            pageLabel=ReviewUi.Text(listBox,"",34,769,730,36,18,ReviewUi.Mint);
            earlier=ButtonAt(listBox,"Previous",852,757,140,()=>{page--;Refresh();});
            later=ButtonAt(listBox,"Next",1004,757,142,()=>{page++;Refresh();});
            overlay.gameObject.SetActive(false);
        }

        public bool ShowTransport(bool raw)
        {
            bool show=raw && CurrentBounds;
            controls.gameObject.SetActive(show);
            if(show)
            {
                angleButton.interactable=current.HasAngle && !playback.WaitingForFootage;
                angleButton.GetComponentInChildren<TextMeshProUGUI>().text=angle?"Angle A":"Angle B";
                question.GetComponentInChildren<TextMeshProUGUI>().text=string.IsNullOrWhiteSpace(current.prompt)?"Details":"Prompt";
                int pos=Array.IndexOf(filtered,CurrentIndex);
                previous.interactable=pos>0;
                following.interactable=pos>=0 && pos<filtered.Length-1;
            }
            return show;
        }

        public void Open()
        {
            sequence=false;
            if(playback.CanPlay)playback.Scrub(playback.CurrentFrame);
            if(sheet!=null){sheet.gameObject.SetActive(false);Destroy(sheet.gameObject);sheet=null;}
            overlay.gameObject.SetActive(true);overlay.SetAsLastSibling();
            listBox.gameObject.SetActive(true);
            confirming=null;
            if(!busy)
            {
                label.SetTextWithoutNotify("");
                status.text=readFailure?"Unreadable playlist. Restore a verified backup from Files.":
                    recovered?"Recovered the last intact playlist after an interrupted save.":
                    CanSave?"Save one offline copy per video. Reps retain their original frame boundaries.":
                    "Set a loop with I and O, then save it here. Files opens CSV exchange and meeting backups.";
            }
            Refresh();
        }
        public void Close(){if(!directSituation && sheet!=null && solution==null)Open();else CloseAll();}
        void CloseAll()
        {
            if(sheet!=null){sheet.gameObject.SetActive(false);Destroy(sheet.gameObject);sheet=null;}
            directSituation=false;solution=null;label.DeactivateInputField();
            overlay.gameObject.SetActive(false);
        }

        async void Submit(){await SaveAsync(label.text);}
        void Refresh()
        {
            foreach(Transform row in rows){row.gameObject.SetActive(false);Destroy(row.gameObject);}
            int[] ids=filtered=Visible();
            int last=Mathf.Max(0,(ids.Length-1)/PageSize);
            page=Mathf.Clamp(page,0,last);
            earlier.interactable=page>0;later.interactable=page<last;
            all.interactable=ids.Length>0 && !busy;
            undoButton.interactable=undo.Count>0 && !busy;
            askButton.GetComponentInChildren<TextMeshProUGUI>().text=ask?"Ask first   On":"Ask first   Off";
            save.interactable=label.interactable=CanSave;
            summary.text=CanSave?$"Current loop    {playback.LoopInFrame/playback.FrameRate:0.00} s  –  {playback.LoopOutFrame/playback.FrameRate:0.00} s    ·    {playback.Speed:0.##}x":
                "Open a rep to loop it, or play the filtered list in order. Details includes the breakdown and teaching notes.";
            pageLabel.text=$"{ids.Length} of {Count} reps    ·    Page {page+1} of {last+1}    ·    On this device";
            if(ids.Length==0)ReviewUi.Text(rows,Count==0?"Saved reps will appear here.":"No matches. Clear or change the filter.",12,44,900,42,21,UiStyle.TextMuted);
            for(int slot=page*PageSize;slot<Math.Min(ids.Length,(page+1)*PageSize);slot++)
            {
                int i=ids[slot];
                var rep=reel.reps[i];
                var row=ReviewUi.Panel(rows,"Rep "+(i+1),0,slot%PageSize*96,1112,84);
                ReviewUi.Text(row,(i+1).ToString("00"),16,25,50,32,20,ReviewUi.Mint);
                ReviewUi.Text(row,ReviewUi.Safe(rep.label)+(rep.HasAngle?"   ·   A/B":""),66,9,574,30,20);
                string context=string.Join("  ·  ",new[]{PlaySituation.Read(rep).Summary,rep.positionGroup,rep.concept,rep.player,rep.name}.Where(s=>!string.IsNullOrEmpty(s)));
                var caption=ReviewUi.Text(row,$"{rep.start:0.00}–{rep.end:0.00} s   ·   {PlaybackController.Speeds[rep.speed]:0.##}x   ·   {ReviewUi.Safe(context)}",66,43,556,28,16,UiStyle.TextMuted);
                caption.overflowMode=TextOverflowModes.Ellipsis;
                ButtonAt(row,"Loop",641,20,94,()=>Play(i)).interactable=!busy;
                ButtonAt(row,"↑",744,20,44,()=>Move(i,-1)).interactable=!busy && i>0 && ids.Length==Count;
                ButtonAt(row,"↓",796,20,44,()=>Move(i,1)).interactable=!busy && i<Count-1 && ids.Length==Count;
                ButtonAt(row,"Details",848,20,114,()=>Details(i)).interactable=!busy;
                ButtonAt(row,"Remove",970,20,126,()=>Remove(rep),rep==confirming).interactable=!busy;
            }
        }

        void Remove(Rep rep)
        {
            if(confirming!=rep)
            {
                confirming=rep;status.text="Choose Remove again to remove this rep. Undo restores it from local storage.";Refresh();return;
            }
            if(Commit(list=>list.Remove(rep))){confirming=null;status.text="Rep removed. Undo is available.";Refresh();}
        }

        public void Details(int index)=>Edit(index,GetRep(index),false);
        void Edit(int index,Rep draft,bool teaching)
        {
            if(playback.IsPlaying)playback.Scrub(playback.CurrentFrame);
            var box=Sheet(teaching?"Teaching notes":"Play breakdown");
            var fields=new Dictionary<string,TMP_InputField>();
            void Field(string key,string name,float x,float y,float w=535,float h=46)
            {
                ReviewUi.Text(box,name,x,y,w,26,16,ReviewUi.Mint);
                fields[key]=Input(box,name,MeetingCsv.Value(draft,key),x,y+30,w,h,h>50?800:96);
            }
            void Capture(){foreach(var pair in fields)MeetingCsv.Set(draft,pair.Key,pair.Value.text.Trim());}
            ButtonAt(box,"Situation",478,26,164,()=>{Capture();SituationEditor(draft.Clone(),index,null,false,draft);});
            ButtonAt(box,teaching?"Breakdown":"Teaching notes",654,26,184,()=>{Capture();Edit(index,draft,!teaching);});
            ButtonAt(box,"Angles & ink",846,26,162,()=>{Capture();if(SaveDetails(index,draft))Angles(index);});
            if(!teaching)
            {
                string[] keys={"label","gameId","down","distance","formation","concept","player","result","positionGroup","tags"};
                string[] names={"Rep name","Game ID","Down","Distance","Formation","Concept","Player","Result","Position group","Tags"};
                for(int n=0;n<keys.Length;n++)Field(keys[n],names[n],34+(n%2)*566,106+(n/2)*102);
                ReviewUi.Text(box,$"Play  {ReviewUi.Safe(draft.id)}     ·     Recording  {ReviewUi.Safe(draft.recordingId)}",34,622,1110,30,16,UiStyle.TextMuted);
                ReviewUi.Text(box,$"Frames  {draft.inFrame}–{draft.outFrame}    ·    {draft.fps:0.###} fps    ·    {ReviewUi.Safe(draft.name)}",34,658,1110,30,17);
            }
            else
            {
                Field("notes","Coach notes",34,100,1100,100);
                Field("prompt","Question before reveal",34,254,535,90);
                Field("answer","Staff answer",600,254,535,90);
                Field("responsibility","Staff-assigned responsibility",34,398,535,82);
                Field("rubric","Staff rubric",600,398,535,82);
                Field("grade","Grade",34,530,535);
                Field("response","Last response",600,530,535);
                void Gate()
                {
                    fields["grade"].interactable=!string.IsNullOrWhiteSpace(fields["responsibility"].text) &&
                        !string.IsNullOrWhiteSpace(fields["rubric"].text);
                }
                fields["responsibility"].onValueChanged.AddListener(_=>Gate());fields["rubric"].onValueChanged.AddListener(_=>Gate());Gate();
                ReviewUi.Text(box,"Grades require a staff responsibility and rubric. Use Ask first to pause for a response before showing the answer.",34,645,1100,52,17,UiStyle.TextMuted);
            }
            ButtonAt(box,"Save details",914,766,230,()=>{Capture();if(SaveDetails(index,draft))Open();},true);
        }

        void Ask()
        {
            if(current==null)return;
            playback.Scrub(playback.CurrentFrame);
            var box=Sheet("Think before the reveal");
            var promptText=ReviewUi.Text(box,ReviewUi.Safe(current.prompt),34,94,1100,176,25);
            promptText.enableAutoSizing=true;
            promptText.fontSizeMin=14;
            promptText.fontSizeMax=25;
            var response=Input(box,"Your response","",34,278,1100,110,600);
            solution=ReviewUi.Text(box,"",34,496,1100,190,22,ReviewUi.Mint);
            solution.enableAutoSizing=true;
            solution.fontSizeMin=14;
            solution.fontSizeMax=22;
            var reveal=ButtonAt(box,"Reveal staff answer",34,414,260,()=>{
                if(!Reveal(response.text))detailError.text="Enter a response first.";
                else {response.interactable=false;detailError.text="Response saved on this device.";}
            },true);
            reveal.interactable=false;
            response.onValueChanged.AddListener(v=>reveal.interactable=!string.IsNullOrWhiteSpace(v));
            ButtonAt(box,"Continue",928,766,206,()=>{CloseAll();if(!playback.IsPlaying)playback.TogglePlay();});
        }

        void Angles(int index)
        {
            var rep=reel.reps[index];
            var box=Sheet("Angles and drawings");
            ReviewUi.Text(box,"Align a second local file by adding seconds to the primary in and out points. Use the same value at both ends for a fixed offset.",34,94,1090,60,19);
            var path=Input(box,rep.HasAngle?rep.angleName+"   ·   Leave blank to keep this video":"Second video path","",34,168,867,46,1024);
            ButtonAt(box,"Choose video",920,169,224,()=>PickInto(path,2));
            ReviewUi.Text(box,"In offset (s)",34,242,290,28,16,ReviewUi.Mint);
            ReviewUi.Text(box,"Out offset (s)",350,242,290,28,16,ReviewUi.Mint);
            var start=Input(box,"In offset",rep.angleOffset.ToString("0.###",Inv),34,270,288);
            var end=Input(box,"Out offset",rep.endOffset.ToString("0.###",Inv),350,270,288);
            var drift=ReviewUi.Text(box,"",34,336,1100,54,17,UiStyle.TextMuted);
            bool Times(out float a,out float b)
            {
                bool ok=float.TryParse(start.text,NumberStyles.Float,Inv,out a);
                return float.TryParse(end.text,NumberStyles.Float,Inv,out b) && ok;
            }
            void Check()
            {
                drift.text=Times(out float a,out float b)?$"Camera B    {rep.start+a:0.000}–{rep.end+b:0.000} s    ·    Drift  {(b-a)*1000:+0;-0;0} ms    ·    Compare the same event near both ends.":"Enter offsets in seconds.";
            }
            start.onValueChanged.AddListener(_=>Check());end.onValueChanged.AddListener(_=>Check());Check();
            ButtonAt(box,"Save alignment",920,270,224,async()=>{
                if(busy)return;
                if(!Times(out float a,out float b)){Fail("Use decimal seconds.");return;}
                bool saved;
                if(!string.IsNullOrWhiteSpace(path.text))saved=await AttachAngleAsync(index,path.text.Trim(),a,b);
                else if(rep.HasAngle)
                {
                    var edited=GetRep(index);edited.angleOffset=a;edited.endOffset=b;saved=SaveDetails(index,edited);
                }
                else {Fail("Choose a second recording.");return;}
                if(saved && box!=null && box==sheet)Angles(index);
            },true);
            ReviewUi.Text(box,"SAVED DRAWINGS",34,418,680,28,17,ReviewUi.Mint);
            ReviewUi.Text(box,"Pause this rep in angle A and draw on the footage. Pin the current drawing to its source frame.",34,460,1090,52,18);
            ButtonAt(box,"Pin drawing",34,524,214,()=>{
                var layer=Board?.Capture(Mathf.RoundToInt(playback.CurrentFrame));
                if(layer==null || current!=rep || angle || layer.frame<rep.inFrame || layer.frame>rep.outFrame){Fail("Draw on this rep in angle A first.");return;}
                if(Commit(_=>{rep.drawings.RemoveAll(l=>l.frame==layer.frame);rep.drawings.Add(layer);}))Angles(index);
            });
            int layerIndex=0;
            var caption=ReviewUi.Text(box,"",270,534,452,30,18);
            void DrawStatus()=>caption.text=rep.drawings.Count==0?"No drawing saved":$"Layer {layerIndex+1} of {rep.drawings.Count}   ·   Frame {rep.drawings[layerIndex].frame}";
            DrawStatus();
            ButtonAt(box,"Next layer",742,524,164,()=>{layerIndex=(layerIndex+1)%rep.drawings.Count;DrawStatus();}).interactable=rep.drawings.Count>1;
            ButtonAt(box,"Show drawing",920,524,224,()=>{showLayer=rep.drawings[layerIndex];Play(index);}).interactable=rep.drawings.Count>0;
            ButtonAt(box,"Back to details",34,764,200,()=>Details(index));
            ButtonAt(box,"Play rep",920,764,224,()=>Play(index),true);
        }

#if UNITY_STANDALONE_OSX && !UNITY_EDITOR
        [DllImport("HindsightFilePicker")] static extern IntPtr HindsightChooseMeetingPath(int kind);
        [DllImport("HindsightFilePicker")] static extern IntPtr HindsightChooseVideo();
        [DllImport("HindsightFilePicker")] static extern void HindsightFreePath(IntPtr path);
#endif
        void PickInto(TMP_InputField input,int kind)
        {
            try
            {
                string result=null;
#if UNITY_EDITOR
                result=kind==0?UnityEditor.EditorUtility.OpenFolderPanel("Meeting folder","",""):
                    UnityEditor.EditorUtility.OpenFilePanel("Choose file","",kind==1?"csv":"");
#elif UNITY_STANDALONE_OSX
                IntPtr ptr=kind==2?HindsightChooseVideo():HindsightChooseMeetingPath(kind);
                if(ptr!=IntPtr.Zero){try{result=Marshal.PtrToStringUTF8(ptr);}finally{HindsightFreePath(ptr);}}
#else
                Fail("Paste a local path in the field.");
#endif
                if(!string.IsNullOrEmpty(result))input.text=result;
            }
            catch(Exception){Fail("Paste a local path in the field.");}
        }

        void Files()
        {
            var box=Sheet("Meeting files");
            ReviewUi.Text(box,"BACK UP A MEETING",34,106,1100,28,17,ReviewUi.Mint);
            ReviewUi.Text(box,"Choose a destination folder. Backups contain full videos, drawings, staff notes, grades and responses. Store them privately.",34,148,1100,58,19);
            var folder=Input(box,"Local folder",Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments),34,222,864,46,1024);
            ButtonAt(box,"Choose folder",920,222,218,()=>PickInto(folder,0));
            string Dated(string ext)=>Path.Combine(folder.text.Trim(),"Hindsight-"+DateTime.Now.ToString("yyyyMMdd-HHmmss")+ext);
            ButtonAt(box,"Export meeting",34,292,224,async()=>{
                if(busy)return;
                string target=Dated("");
                detailError.text="Copying and verifying the meeting…";
                if(await ExportMeetingAsync(target) && detailError!=null)detailError.text="Saved to "+ReviewUi.Safe(target);
            },true);
            ButtonAt(box,"Export CSV",272,292,186,()=>{
                string target=Dated(".csv");if(ExportCsv(target))detailError.text="Saved to "+ReviewUi.Safe(target);
            });
            bool confirm=false;
            ButtonAt(box,"Restore folder",914,292,224,async()=>{
                if(busy)return;
                if(!confirm){confirm=true;detailError.text="Choose the exported folder, then select Restore folder again to replace the current list. Undo reverses it.";return;}
                detailError.text="Checking the backup…";
                if(await RestoreMeetingAsync(folder.text.Trim()) && detailError!=null)detailError.text=Error??"Meeting restored. Close this panel to review it.";
            });
            ReviewUi.Text(box,"IMPORT A BREAKDOWN",34,416,1100,30,17,ReviewUi.Mint);
            ReviewUi.Text(box,"Map play IDs to existing reps, or add ranges with a recording name and in/out frames. Unmatched local reps stay in the list.",34,459,1090,58,19);
            var csv=Input(box,"CSV file","",34,538,864,46,1024);
            ButtonAt(box,"Choose CSV",920,538,218,()=>PickInto(csv,1));
            ButtonAt(box,"Map columns",34,610,220,()=>{
                try
                {
                    mappingHeaders=MeetingCsv.Parse(File.ReadAllText(csv.text.Trim()))[0];
                    columnMap=MeetingCsv.Guess(mappingHeaders);Mapping(csv.text.Trim(),0);
                }
                catch(Exception e){Fail(e.Message);}
            });
        }

        void Mapping(string path,int start)
        {
            var box=Sheet("Map breakdown columns");
            ReviewUi.Text(box,"Type the matching header or leave a field blank. Input columns",34,90,1090,32,18,ReviewUi.Mint);
            ReviewUi.Text(box,ReviewUi.Safe(string.Join("   ·   ",mappingHeaders)),34,128,1100,92,17);
            const int size=15;
            for(int i=start;i<Math.Min(start+size,MeetingCsv.Fields.Length);i++)
            {
                string key=MeetingCsv.Fields[i];
                int n=i-start,x=34+n%3*372,y=233+n/3*90;
                ReviewUi.Text(box,key,x,y,335,26,16,ReviewUi.Mint);
                columnMap.TryGetValue(key,out var mapped);
                var input=Input(box,"Skip",mapped,x,y+27,354);
                input.onValueChanged.AddListener(v=>columnMap[key]=v);
            }
            ButtonAt(box,start==0?"More fields":"First fields",34,764,215,()=>Mapping(path,start==0?size:0));
            ButtonAt(box,"Import CSV",916,764,228,()=>{if(ImportCsv(path,columnMap))Open();},true);
        }
    }
}
