// Headless test runner for the Unity-independent solver. Only the timeline's
// vector and scalar math is substituted here. Compile outside Assets.
using System;
using System.IO;
using System.Web.Script.Serialization;
using Hindsight.Data;
using Hindsight.Playback;
using System.Numerics;
namespace UnityEngine
{
    public struct Vector2
    {
        public float x,y;
        public Vector2(float a,float b){x=a;y=b;}
        public static Vector2 zero => default;
        public static Vector2 Lerp(Vector2 a,Vector2 b,float u)=>new Vector2(a.x+(b.x-a.x)*u,a.y+(b.y-a.y)*u);
        public static float Distance(Vector2 a,Vector2 b)=>(float)Math.Sqrt(Math.Pow(a.x-b.x,2)+Math.Pow(a.y-b.y,2));
    }
    public static class Mathf
    {
        public const float PI=(float)Math.PI,Deg2Rad=PI/180;
        public static int FloorToInt(float x)=>(int)Math.Floor(x);
        public static int CeilToInt(float x)=>(int)Math.Ceiling(x);
        public static int Min(int x,int y)=>Math.Min(x,y);
        public static float Max(float x,float y)=>Math.Max(x,y);
        public static float Abs(float x)=>Math.Abs(x);
        public static float Sin(float x)=>(float)Math.Sin(x);
        public static float Clamp01(float x)=>Clamp(x,0,1);
        public static int Clamp(int x,int lo,int hi)=>Math.Min(hi,Math.Max(lo,x));
        public static float Clamp(float x,float lo,float hi)=>Math.Min(hi,Math.Max(lo,x));
        public static float LerpAngle(float a,float b,float u)=>a+(((b-a)%360+540)%360-180)*u;
    }
}

class TestMotion
{
    static void Main()
    {
        var json=new JavaScriptSerializer{ MaxJsonLength=int.MaxValue };
        int plays=0,count=0,players=0;
        float maxJump=0,lowest=1;
        var dir=Path.Combine(Path.GetTempPath(),"HindsightMotion");
        Directory.CreateDirectory(dir);
        // Two complete strides at eight yards/sec for the isolated model preview.
        var run=new AthleteMotion.Sample[61];
        for (int i=0;i<run.Length;i++)
        {
            run[i].Center=new Vector3(0,0,i*.8f);
            run[i].Ball=run[i].Center+new Vector3(0,1,12);
        }
        var motion=new AthleteMotion(run,10,0,false,0);
        var loop=new AthleteMotion.Joint[48][];
        for(int n=0;n<loop.Length;n++)
        {
            motion.Solve(17.1f+8.55f*n/loop.Length);
            loop[n]=(AthleteMotion.Joint[])motion.Pose.Clone();
        }
        File.WriteAllText(Path.Combine(dir,"Stride.json"),json.Serialize(loop));
        foreach(int k in new[]{5,11})
        {
            // During mid-stance the planted ankle should be stationary in world coordinates.
            int mid=k==5?24:12;
            float slide=Vector3.Distance(loop[mid-1][k].Point,loop[mid+1][k].Point+Vector3.UnitZ*.285f);
            Console.WriteLine($"Planted ankle {k} slide {slide:F5} yd");
            if(slide>.025f) throw new Exception("foot slide");
        }
        double before=0,after=0;
        int contacts=0,plants=0,slips=0;
        float worst=0;
        for(int i=0;i<run.Length;i++) run[i].Carry=1;
        var runner=new AthleteMotion(run,10,0,false,0);
        var rush=new object[loop.Length];
        for(int i=0;i<loop.Length;i++)
        {
            runner.Solve(17.1f+8.55f*i/loop.Length);
            if(Math.Abs(runner.BallAxis.Length()-1)>.001f ||
                Vector3.Distance(runner.Pocket,runner.Pose[14].Point)>.24f)
                throw new Exception("ball grip");
            rush[i]=new {pose=(AthleteMotion.Joint[])runner.Pose.Clone(),center=runner.Pocket,axis=runner.BallAxis};
        }
        File.WriteAllText(Path.Combine(dir,"Rush.json"),json.Serialize(rush));
        bool capturedPair=false;
        bool sprint=false,pass=false,block=false;
        foreach(var file in Directory.GetFiles("Assets/StreamingAssets/plays","*_*.json"))
        {
            var t=new PlayTimeline(json.Deserialize<PlayData>(File.ReadAllText(file)));
            plays++;
            var motions=new AthleteMotion[t.Players.Length];
            var expected=new AthleteMotion.Joint[t.Players.Length][];
            var previous=new Vector3[t.Players.Length,2];
            var anchors=new Vector3[t.Players.Length,2];
            for(int p=0;p<t.Players.Length;p++) motions[p]=AthleteTrack.Build(t,p);
            players+=motions.Length;
            var group=new AthleteContact(t,motions);
            group.Sample(t.SnapIndex);
            group.Resolve();
            for(int p=0;p<motions.Length;p++) expected[p]=(AthleteMotion.Joint[])motions[p].Pose.Clone();
            for(int n=0;n<=t.LastFrame*2;n++)
            {
                float f=n*.5f;
                group.Sample(f);
                float depth=group.TotalOverlap();
                before+=depth;
                if(depth>0) contacts++;
                for(int p=0;p<motions.Length;p++)
                    for(int j=0;j<2;j++) anchors[p,j]=motions[p].Pose[5+6*j].Point;
                group.Resolve();
                after+=group.TotalOverlap();
                if(!capturedPair && f>t.SnapIndex+3 && f<t.SnapIndex+12 && !t.Play.simulated && depth>.04f)
                {
                    for(int a=0;a<motions.Length && !capturedPair;a++)
                    for(int b=0;b<a && !capturedPair;b++)
                    {
                        var first=t.Players[a]; var second=t.Players[b];
                        if(first.club==second.club || !AthleteTrack.IsLine(first.position) || !AthleteTrack.IsLine(second.position)) continue;
                        Vector3 Origin(int i)
                        {
                            var point=t.PlayerPosition(i,f);
                            return new Vector3(point.x,0,point.y);
                        }
                        Vector3 Axis(int i)=>Vector3.Transform(Vector3.UnitZ,
                            Quaternion.CreateFromAxisAngle(Vector3.UnitY,t.PlayerOrientation(i,f)*(float)Math.PI/180));
                        var gap=Origin(b)-Origin(a);
                        if(gap.Length()>.91f || gap.Length()<.66f || Vector3.Dot(Axis(a),Vector3.Normalize(gap))<.94f ||
                            Vector3.Dot(Axis(b),Vector3.Normalize(gap))>-.94f) continue;
                        object Snapshot(int i)=>new {pose=motions[i].Pose,angle=t.PlayerOrientation(i,f),origin=Origin(i),number=t.Players[i].jerseyNumber};
                        File.WriteAllText(Path.Combine(dir,"Block.json"),json.Serialize(new[]{Snapshot(a),Snapshot(b)}));
                        Console.WriteLine($"Block {Path.GetFileName(file)} frame {f}, #{first.jerseyNumber} vs #{second.jerseyNumber}");
                        capturedPair=true;
                    }
                }
                for(int p=0;p<motions.Length;p++)
                {
                    var m=motions[p];
                    var info=t.Players[p];
                    for(int j=0;j<2;j++)
                    {
                        if(anchors[p,j].Y>.097f) continue;
                        plants++;
                        float drift=Vector3.Distance(m.Pose[5+6*j].Point,anchors[p,j]);
                        worst=Math.Max(worst,drift);
                        if(drift>.015f) slips++;
                    }
                    count++;
                    for (int k=0;k<15;k++)
                    {
                        var j=m.Pose[k];
                        if (!(j.Point.Length()<3 && Math.Abs(j.Rotation.Length()-1)<.001f))
                            throw new Exception(file+" invalid joint "+k);
                        if (k==5 || k==11) lowest=Math.Min(lowest,j.Point.Y);
                        if (k==5 || k==11)
                        {
                            int foot=k==5?0:1;
                            if(n>0) maxJump=Math.Max(maxJump,Vector3.Distance(j.Point,previous[p,foot]));
                            previous[p,foot]=j.Point;
                        }
                        if (k==3 || k==9)
                        {
                            if (Math.Abs(Vector3.Distance(j.Point,m.Pose[k+1].Point)-.462f)>.001f ||
                                Math.Abs(Vector3.Distance(m.Pose[k+1].Point,m.Pose[k+2].Point)-.456f)>.001f)
                                throw new Exception("leg length");
                        }
                    }
                    string capture=null;
                    if (!sprint && info.position=="WR" && f>1 && f<t.LastFrame &&
                        UnityEngine.Vector2.Distance(t.PlayerPosition(p,f-1),t.PlayerPosition(p,f+1))*t.FrameRate>15
                        && m.Pose[5].Point.Y>.37f) {capture="Sprint";sprint=true;}
                    if (!pass && info.position=="QB" && t.Throw.IsValid && t.Throw.Start-f==2) {capture="Pass";pass=true;}
                    if (!block && info.position=="C" && f==t.SnapIndex) {capture="Line";block=true;}
                    if (capture!=null)
                    {
                        Console.WriteLine(capture+" "+Path.GetFileName(file)+" #"+info.jerseyNumber+" frame "+f);
                        File.WriteAllText(Path.Combine(dir,capture+".json"),json.Serialize(m.Pose));
                    }
                }
            }
            group.Sample(t.SnapIndex);
            group.Resolve();
            for(int p=0;p<motions.Length;p++)
                for(int k=0;k<15;k++) if (!expected[p][k].Equals(motions[p].Pose[k])) throw new Exception("seek drift");
        }
        Console.WriteLine($"Contact frames {contacts}, cumulative overlap {before:F2} -> {after:F2}, {slips}/{plants} plants displaced over .015, worst {worst:F4}");
        if(!capturedPair || contacts<100 || after>before*.35 || worst>.002f) throw new Exception("contact response");
        Console.WriteLine($"{plays} plays, {players} athletes, {count} poses, lowest ankle {lowest}, max half-frame ankle travel {maxJump}");
        if (maxJump>.68f || lowest<.081f || plays<115 || !sprint || !pass || !block) throw new Exception("coverage or foot height");
    }
}
