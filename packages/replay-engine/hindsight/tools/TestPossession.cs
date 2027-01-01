// Use the same sources as TestMotion, plus tools/TestPossession.cs and
// /main:TestPossession to reuse its Unity math shim without writing previews.
using System;
using System.IO;
using System.Web.Script.Serialization;
using Hindsight.Data;
using Hindsight.Playback;

class TestPossession
{
    static void Require(bool condition,string detail)
    {
        if(!condition) throw new Exception(detail);
    }

    static void Main()
    {
        var json=new JavaScriptSerializer{MaxJsonLength=int.MaxValue};
        int snaps=0, incompletes=0, catches=0, picks=0, handoffs=0, recoveries=0, samples=0;
        foreach(var file in Directory.GetFiles("Assets/StreamingAssets/plays","*_*.json"))
        {
            var play=json.Deserialize<PlayData>(File.ReadAllText(file));
            var t=new PlayTimeline(play);
            var motions=new AthleteMotion[t.Players.Length];
            for(int i=0;i<motions.Length;i++) motions[i]=AthleteTrack.Build(t,i);

            // Assertions use the observed events, independent of grip inference.
            int release=Array.FindIndex(play.frames,x=>x.@event=="pass_forward" || x.@event=="pass_shovel");
            int caught=Array.FindIndex(play.frames,x=>x.@event=="pass_outcome_caught" ||
                x.@event=="pass_outcome_touchdown" || x.@event=="pass_outcome_interception");
            int exchange=Array.FindIndex(play.frames,x=>x.@event=="handoff");
            int loose=Array.FindIndex(play.frames,x=>x.@event=="fumble");
            int recovery=Array.FindIndex(play.frames,x=>x.@event=="fumble_offense_recovered" ||
                x.@event=="fumble_defense_recovered");
            bool returned=false,completed=false,ran=false,recovered=false;
            if(play.passResult=="I") incompletes++;
            snaps++;
            for(int n=t.SnapIndex*2;n<=t.LastFrame*2;n++)
            {
                float f=n*.5f;
                bool airborne=t.Throw.IsValid && f>=release && (caught<0 || f<=caught);
                bool free=loose>=0 && f>=loose && (recovery<0 || f<=recovery);
                bool unheld=f==t.SnapIndex || airborne || free || f==exchange ||
                    (release>=0 && f>=release && play.passResult=="I");
                float weight=0;
                for(int p=0;p<motions.Length;p++)
                {
                    var m=motions[p];
                    var info=t.Players[p];
                    m.Solve(f);
                    float w=m.Grip;
                    Require(w>=0 && w<=1,"Invalid grip weight");
                    if(w==0) continue;
                    weight+=w;
                    Require(!unheld,$"Unowned ball attached at {file} frame {f}");
                    if(n%2==0) Require(play.frames[(int)f].ball!=null,"Missing ball attached");
                    if(recovery>=0 && f>recovery)
                    {
                        bool defense=play.frames[recovery].@event=="fumble_defense_recovered";
                        Require(info.side==(defense ? "defense":"offense"),"Wrong fumble recovery side");
                        recovered=true;
                    }
                    else if(caught>=0 && f>caught)
                    {
                        bool defense=play.passResult=="IN";
                        Require(info.side==(defense ? "defense":"offense"),"Wrong catch side");
                        if(defense) returned=true; else completed=true;
                    }
                    else if(exchange>=0 && f>exchange && (loose<0 || f<loose))
                    {
                        Require(info.side=="offense" && !AthleteTrack.IsLine(info.position) &&
                            info.position!="QB",$"Invalid handoff to {info.position} on {file} at {f}");
                        ran=true;
                    }
                    else Require(info.side!="defense" && info.position!="C","Unexpected pocket before exchange");
                }
                Require(weight<=1.00001f,$"Multiple grip weights at {file} frame {f}");
                samples++;
            }
            if(returned) picks++;
            if(completed) catches++;
            if(ran) handoffs++;
            if(recovered) recoveries++;
        }
        Console.WriteLine($"{snaps} snaps, {samples} full and half frames, {incompletes} incompletions, "+
            $"{catches} completions with carry, {picks} interception returns, {handoffs} handoffs, {recoveries} recoveries.");
        Require(snaps>=115 && incompletes>=12 && catches>=40 && picks>=4 && handoffs>=25 && recoveries>=2,
                "Missing possession fixture coverage");
    }
}
