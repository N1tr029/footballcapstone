// Compile separately from TestMotion.cs. Synthetic exercise in yards at 48 Hz.
using System;
using System.IO;
using System.Web.Script.Serialization;
using Hindsight.Playback;
using System.Numerics;

class TestCuts
{
    const int Hz=48, Pivot=72;
    static float Smooth(float t)
    {
        t=Math.Max(0,Math.Min(t,1));
        return t*t*(3-2*t);
    }
    static Vector3 Rotate(Vector3 point,float yaw) =>
        Vector3.Transform(point,Quaternion.CreateFromAxisAngle(Vector3.UnitY,yaw));
    static AthleteMotion.Sample[] Course(int side,float hz=Hz)
    {
        var track=new AthleteMotion.Sample[(int)(3*hz)+1];
        var pos=Vector3.Zero;
        for(int i=0;i<track.Length;i++)
        {
            float t=i/hz-1.5f;
            float midpoint=t-.5f/hz;
            float direction=side*1.03f*Smooth((midpoint+.19f)/.38f);
            float speed=4.05f+3.7f*Smooth(Math.Abs(midpoint)/.57f);
            if(i>0) pos+=Rotate(Vector3.UnitZ,direction)*speed/hz;
            track[i]=new AthleteMotion.Sample
            {
                Heading=side*1.03f*Smooth((t+.23f)/.42f),
                Center=pos, Ball=pos+Vector3.UnitY, Carry=1
            };
        }
        var pivot=track[(int)(1.5f*hz)].Center;
        for(int i=0;i<track.Length;i++)
        {
            track[i].Center-=pivot;
            track[i].Ball-=pivot;
        }
        return track;
    }

    static void Cut(int side,int seed,int fps,bool export)
    {
        var track=Course(side,fps);
        var runner=new AthleteMotion(track,fps,0,false,seed);
        int ankle=side<0?11:5;
        var clip=new object[72];
        Vector3 initial=default, toe=default;
        float drift=0,roll=0,low=0,spread=0,contact=0;
        int spraySamples=0;
        Vector3 launch=default;
        for(int n=0;n<clip.Length;n++)
        {
            float frame=(Pivot-36+n)*fps/(float)Hz;
            runner.Solve(frame);
            int a=(int)frame;
            float u=frame-a;
            var origin=Vector3.Lerp(track[a].Center,track[a+1].Center,u);
            float angle=track[a].Heading+(track[a+1].Heading-track[a].Heading)*u;
            var boot=runner.Pose[ankle];
            var foot=origin+Rotate(boot.Point,angle);
            var tip=origin+Rotate(boot.At(new Vector3(0,-.092f,.19f)),angle);
            if(runner.SprayAge>=0)
            {
                if(spraySamples++==0) launch=runner.Launch.Toe;
                if(n<=36 || n>=69 || Vector3.Distance(launch,toe)>.17f ||
                    launch!=runner.Launch.Toe || runner.Launch.Backward.X*side>=0)
                    throw new Exception($"Invalid push-off at {n}, {fps} Hz");
            }
            if(n==34) {initial=foot;toe=tip;}
            if(n>=34 && n<=38)
            {
                drift=Math.Max(drift,Math.Max(Vector3.Distance(initial,foot), Vector3.Distance(toe,tip)));
                contact=Math.Max(boot.Point.Y,contact);
            }
            if(n==36)
            {
                spread=-side*boot.Point.X;
                roll=side*(runner.Pose[2].Point.X-runner.Pose[0].Point.X);
                low=runner.Pose[0].Point.Y;
            }
            if(n==30)
            {
                var gaze=Vector3.Transform(Vector3.UnitZ,runner.Pose[2].Rotation);
                if(gaze.X*side<.17f) throw new Exception("Head did not lead the turn");
            }
            if(n==40 && fps==48)
            {
                if(foot.Y<.13f || Vector3.Distance(toe,tip)>.01f || runner.SprayAge>=0)
                    throw new Exception($"Heel rise {foot.Y}, pivot drift {Vector3.Distance(toe,tip)}");
            }
            if(export)
                clip[n]=new {pose=(AthleteMotion.Joint[])runner.Pose.Clone(),center=runner.Pocket,
                    axis=runner.BallAxis,origin,angle=angle*(180f/(float)Math.PI)};
        }
        runner.Solve(.3f*fps);
        if(spraySamples<22 || runner.SprayAge>=0) throw new Exception($"Push-off samples {spraySamples} at {fps} Hz");
        runner.Solve(1.7f*fps);
        if(runner.SprayAge<0 || runner.Launch.Toe!=launch) throw new Exception("Push-off seek");
        if(export)
        {
            var dir=Path.Combine(Path.GetTempPath(),"HindsightMotion");
            Directory.CreateDirectory(dir);
            File.WriteAllText(Path.Combine(dir,"Cut.json"),new JavaScriptSerializer().Serialize(clip));
        }
        if(drift>.01f || contact>.1f || spread<.2f || roll<.13f || low>.87f)
            throw new Exception($"cut side {side}, seed {seed}, {fps}Hz. foot drift {drift:F4}, height {contact:F4}, spread {spread:F4}, lean {roll:F4}, hips {low:F4}");
        if(export)
            Console.WriteLine($"Outside foot drift {drift:F5} yd over 4/48 s, spread {spread:F3} yd, torso displacement {roll:F3} yd.");
    }

    static void Straight(Vector3 direction)
    {
        const int fps=48;
        var run=new AthleteMotion.Sample[3*fps];
        for(int i=0;i<run.Length;i++) run[i].Center=direction*(i/(float)fps);
        var motion=new AthleteMotion(run,fps,0,false,1);
        float maxHeight=0;
        int plants=0;
        var last=new Vector3[2];
        for(int i=fps;i<fps*2;i++)
        {
            motion.Solve(i);
            if(motion.SprayAge>=0) throw new Exception("Unexpected spray in a straight line");
            for(int j=0;j<2;j++)
            {
                var foot=motion.Pose[5+6*j].Point;
                maxHeight=Math.Max(maxHeight,foot.Y);
                if((j==0?-1:1)*foot.X<.04f) throw new Exception("crossed feet");
                var world=run[i].Center+foot;
                if(i>fps && foot.Y<.097f && Vector3.Distance(world,last[j])<.005f) plants++;
                last[j]=world;
            }
        }
        Console.WriteLine($"Movement {direction}, stable foot samples {plants}, max ankle {maxHeight:F3} yd");
        if(plants<8 || maxHeight>.30f || maxHeight<.13f) throw new Exception("foot motion");
    }

    static void Braking()
    {
        // Resist forward momentum, lower hips, then lean into the reacceleration.
        var run=new AthleteMotion.Sample[3*Hz];
        for(int i=1;i<run.Length;i++)
        {
            float t=(i-.5f)/Hz-1.5f;
            run[i].Center=run[i-1].Center+Vector3.UnitZ*(3+4*Smooth(Math.Abs(t)/.57f))/Hz;
        }
        var motion=new AthleteMotion(run,Hz,0,false,1);
        motion.Solve(Pivot-14);
        float brake=motion.Pose[2].Point.Z-motion.Pose[0].Point.Z;
        float height=motion.Pose[0].Point.Y;
        motion.Solve(Pivot+14);
        float drive=motion.Pose[2].Point.Z-motion.Pose[0].Point.Z;
        Console.WriteLine($"Brake / drive torso offset {brake:F3} / {drive:F3} yd");
        if(drive-brake<.18f || height>motion.Pose[0].Point.Y-.02f) throw new Exception("weight transfer");
    }

    static void Main()
    {
        Straight(-4*Vector3.UnitZ);
        Straight(4*Vector3.UnitX);
        Straight(-4*Vector3.UnitX);
        Braking();
        foreach(int fps in new[]{48,10})
        foreach(int side in new[]{-1,1})
        for(int seed=0;seed<13;seed++)
            Cut(side,seed,fps,side==-1 && seed==3 && fps==48);
        Console.WriteLine("52 cuts passed at 10 and 48 Hz with all 13 gait seeds.");
    }
}
