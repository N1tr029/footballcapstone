// Controlled pursuit exercise. Export actual solver poses, leaving the
// tracking system to recover the six player locations from pixels alone.
using System;
using System.IO;
using System.Numerics;
using System.Web.Script.Serialization;
using Hindsight.Playback;

class Drill
{
    const int Fps=24;
    static float Turn(float t) => (float)Math.Log(1+Math.Exp(8*t))/8;

    // In Blender X is across the gridiron, Y is downfield.
    static Vector3 Course(int player,float t)
    {
        float bend=Turn(t-.82f);
        switch (player)
        {
            case 0: return new Vector3(1.65f-.5f*t-1.55f*bend,0,-5.45f+5.9f*t-.55f*bend);
            case 1: return new Vector3(5.35f+.3f*t-.7f*bend,0,-3.55f+5.12f*t);
            case 2: return new Vector3(-4.95f+.73f*t-1.45f*bend,0,-4.64f+6.52f*t);
            case 3: return new Vector3(3.45f-.78f*t-.95f*bend,0,-7.83f+6.28f*t);
            case 4: return new Vector3(-3.64f+1.26f*t-.44f*bend,0,-1.6f+4.92f*t-.5f*bend);
            default:return new Vector3(-.92f+.53f*t-1.25f*bend,0,-7.66f+5.4f*t);
        }
    }

    static void Main()
    {
        int[] jerseys={15,27,84,32,41,58};
        var players=new object[jerseys.Length];
        for(int k=0;k<players.Length;k++)
        {
            var track=new AthleteMotion.Sample[4*Fps];
            for(int f=0;f<track.Length;f++)
            {
                float t=f/(float)Fps-1;
                var v=Course(k,t+.01f)-Course(k,t-.01f);
                track[f]=new AthleteMotion.Sample {
                    Center=Course(k,t), Heading=(float)Math.Atan2(v.X,v.Z),
                    Ball=Course(0,t)+Vector3.UnitY, Carry=k==0?1:0 };
            }
            var runner=new AthleteMotion(track,Fps,0,false,jerseys[k]);
            var frames=new object[2*Fps];
            for(int i=0;i<frames.Length;i++)
            {
                int f=i+Fps;
                runner.Solve(f);
                frames[i]=new { origin=track[f].Center,angle=track[f].Heading,
                    pose=(AthleteMotion.Joint[])runner.Pose.Clone(),
                    center=runner.Pocket, axis=runner.BallAxis };
            }
            players[k]=new { number=jerseys[k],away=k>=3,frames };
        }
        var output=Path.Combine(Path.GetTempPath(),"HindsightMotion");
        Directory.CreateDirectory(output);
        File.WriteAllText(Path.Combine(output,"Drill.json"),
            new JavaScriptSerializer {MaxJsonLength=int.MaxValue}.Serialize(players));
    }
}
