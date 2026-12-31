using System;
using System.Collections.Generic;
using System.IO;
using Hindsight.UI;
using UnityEngine;

namespace Hindsight.EditorTools
{
    public static class MeetingVerify
    {
        static void Require(bool condition, string label)
        {
            if (!condition) throw new InvalidOperationException("Meeting verification failed: " + label);
        }

        static void Reject(Action attempt)
        {
            try { attempt(); }
            catch (InvalidDataException) { return; }
            throw new InvalidOperationException("Invalid meeting data was accepted.");
        }

        public static void Run()
        {
            string root=Path.Combine(Path.GetTempPath(),"meeting-test-"+Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(root);
            try
            {
                string backup=Path.Combine(root,"backup"), library=Path.Combine(root,"restored");
                string path=Path.Combine(root,"local.json");
                var r=new MeetingRep {
                    id="test", source="source", recordingId="recording", gameId="game", start=1, end=3,
                    media=Guid.NewGuid().ToString("N")+".mp4", angleMedia=Guid.NewGuid().ToString("N")+".mov",
                    angleId="angle", angleFps=24, angleLastFrame=150, angleOffset=.5f, endOffset=.75f,
                    label="Q1, \"Zone\"", notes="=Staff\nTwo lines", down="2", positionGroup="DB", grade="B"
                };
                r.SetFrames(30,299);
                Reject(r.Check);
                r.responsibility="Flat"; r.rubric="Leverage";
                r.Check();
                Require(Mathf.Abs(r.MainTime(r.AngleTime(2))-2)<.001f && r.Matches("group:db down:2"),"angle and filter");
                Reject(()=>MeetingRep.CheckMedia("../"+r.media));
                var reel=new MeetingReel();
                reel.reps.Add(r);
                string csv=MeetingCsv.Encode(reel.reps);
                var copy=MeetingCsv.Import(reel.reps,csv)[0];
                Require(copy.notes==r.notes && copy.label==r.label && copy.inFrame==30 && csv.Contains("'=Staff"),"CSV round trip");
                copy=MeetingCsv.Import(reel.reps,"key,scheme\ntest,Power",new Dictionary<string,string>{{"playId","key"},{"concept","scheme"}})[0];
                Require(copy.concept=="Power" && r.concept!="Power","CSV field map");
                Reject(()=>MeetingCsv.Import(reel.reps,"playId,rubric\ntest,"));
                var batch=new List<MeetingRep>();
                for(int i=0;i<50;i++)
                {
                    var item=r.Clone();
                    item.id="snap-"+i; item.player="#"+(i%11);
                    item.notes="Read "+i+", then step\nnext frame";
                    item.inFrame=i;item.outFrame=i+50;item.FromFrames();
                    if(i%2==0)item.angleMedia=null;
                    batch.Add(item);
                }
                string breakdown=MeetingCsv.Encode(batch);
                var imported=MeetingCsv.Import(batch,breakdown);
                for(int i=0;i<50;i++)
                    Require(imported[i].id==batch[i].id && imported[i].player==batch[i].player &&
                        imported[i].notes==batch[i].notes && imported[i].HasAngle==batch[i].HasAngle &&
                        imported[i].inFrame==i && imported[i].outFrame==i+50,"50-play import "+i);
                Reject(()=>MeetingCsv.Import(batch,"playId,unknown\nsnap-1,1\nsnap-1,2"));
                Require(MeetingCsv.Import(batch,"playId,unknown\nsnap-2,ignored")[0].notes==batch[2].notes,
                    "unknown column lost a note");
                MeetingFiles.Atomic(path,JsonUtility.ToJson(reel));
                MeetingFiles.Atomic(path,"{}",true);
                Require(MeetingFiles.Read(path,out bool recovered).reps.Count==1 && recovered,"backup recovery");
                foreach(var name in reel.Media()) File.WriteAllText(Path.Combine(root,name),name);
                MeetingFiles.Export(backup,root,reel).GetAwaiter().GetResult();
                var restored=MeetingFiles.Import(backup,library).GetAwaiter().GetResult().reps[0];
                Require(restored.id==r.id && restored.media!=r.media && File.ReadAllText(Path.Combine(library,restored.angleMedia))==r.angleMedia,"portable restore");
                File.AppendAllText(Path.Combine(backup,r.angleMedia),"damage");
                Reject(()=>MeetingFiles.Import(backup,library).GetAwaiter().GetResult());
                Require(Directory.GetFiles(library).Length==2,"restore rollback");
                Debug.Log("Meeting verification passed");
            }
            finally { Directory.Delete(root,true); }
        }
    }
}
