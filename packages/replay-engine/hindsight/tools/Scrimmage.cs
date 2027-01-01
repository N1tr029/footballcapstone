// A controlled passing pocket with two outside releases, an underneath
// route and eleven defenders. Everything is in field yards and seconds.
using System;
using System.IO;
using System.Numerics;
using System.Web.Script.Serialization;
using Hindsight.Playback;

class Scrimmage
{
    const int Fps=24;
    static float Hinge(float t) => (float)Math.Log(1+Math.Exp(6*t))/6;

    static Vector3 Route(int k,float t)
    {
        float roll=Hinge(t-.37f),bend=Hinge(t-.85f);
        Vector3 P(float x,float y)=>new Vector3(x,0,y);
        if(k>=1&&k<=5){
            int i=k-3;
            return P(2.5f+i*(1.75f+.24f*roll),-3.8f-.32f*Math.Abs(i)-.7f*roll);
        }
        if(k>=12&&k<=15){
            float i=k-13.5f;
            return P(2.4f+i*(2.15f+.43f*roll),-1.25f-.34f*Math.Abs(i)-2.7f*t+1.86f*roll);
        }
        switch(k){
            case 0: return P(2.65f+.35f*roll,-8.5f-.8f*t+.76f*roll);
            case 6: return P(-11.1f+.1f*t+2.22f*bend,-3.3f+6.97f*t);
            case 7: return P(16.0f-1.85f*bend,-3.85f+6.2f*t-.6f*bend);
            case 8: return P(10-2.8f*bend,-5.7f+5.65f*t-1.8f*bend);
            case 9: return P(-4.85f-.63f*t+3.64f*bend,-3.6f+5.82f*t-1.7f*bend);
            case 10:return P(-.36f-3.7f*t,-9.35f+.2f*t+3.95f*roll);
            case 11:return P(-1.45f+.4f*t,10.85f+.66f*t);
            case 16:return P(-12.25f+.2f*t+.93f*bend,.95f+5.65f*t);
            case 17:return P(16.6f-.42f*t,.85f+5.12f*t);
            case 18:return P(-3.4f+.74f*t,2.3f+2.33f*t);
            case 19:return P(8.8f-.17f*t,1.9f+2.15f*t);
            case 20:return P(6.2f+.37f*t,9.75f+.9f*t);
            default:return P(2.2f-1.1f*t,2.73f+1.45f*t);
        }
    }
    static void Main()
    {
        int[] numbers={12,76,63,54,66,71,85,16,82,19,27,31,98,96,92,90,23,25,52,53,30,56};
        var players=new object[numbers.Length];
        for(int k=0;k<players.Length;k++)
        {
            bool line=k>=1&&k<=5||k>=12&&k<=15;
            var track=new AthleteMotion.Sample[4*Fps];
            for(int i=0;i<track.Length;i++){
                float t=i/(float)Fps-1;
                var v=Route(k,t+.02f)-Route(k,t-.02f);
                float heading=k==0||line&&k<=5?0:k>=11?(float)Math.PI:(float)Math.Atan2(v.X,v.Z);
                var center=Route(k,t);
                track[i]=new AthleteMotion.Sample { Center=center, Heading=heading,
                    Ball=Route(0,t)+new Vector3(.14f,1.4f,.26f),Carry=k==0?1:0,
                    Pressure=line?new Vector3(0,0,k<11?1:-1)*Math.Min(1,Math.Max(0,t*2)):Vector3.Zero };
            }
            var motion=new AthleteMotion(track,Fps,0,line,numbers[k]);
            var frames=new object[2*Fps];
            for(int i=0;i<frames.Length;i++){
                int f=i+Fps;
                motion.Solve(f);
                frames[i]=new {origin=track[f].Center,angle=track[f].Heading,
                    pose=(AthleteMotion.Joint[])motion.Pose.Clone(),center=motion.Pocket,axis=motion.BallAxis};
            }
            players[k]=new {number=numbers[k],away=k>=11,line,frames};
        }
        var output=Path.Combine(Path.GetTempPath(),"HindsightMotion");
        Directory.CreateDirectory(output);
        File.WriteAllText(Path.Combine(output,"Scrimmage.json"),
            new JavaScriptSerializer {MaxJsonLength=int.MaxValue}.Serialize(players));
    }
}
