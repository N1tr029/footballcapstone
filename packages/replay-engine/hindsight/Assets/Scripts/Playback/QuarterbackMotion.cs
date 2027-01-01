using System;
using System.Numerics;

namespace Hindsight.Playback
{
    public sealed partial class AthleteMotion
    {
        // All timings in seconds relative to the pass event. The throwing
        // shoulder, elbow and wrist peak in sequence, independent of the
        // tracking frequency. Directions are in the passer's facing frame.
        readonly int delivery;
        float passWeight, nose;
        readonly struct ThrowKey
        {
            public readonly float Time;
            public readonly Vector3 Upper, Fore, Glove;
            public ThrowKey(float time,Vector3 upper,Vector3 fore,float pitch,float roll,float axis)
            {
                Time=time;
                Upper=Unit(upper);
                Fore=Unit(fore);
                Glove=new Vector3(pitch,roll,axis);
            }
        }

        // The ball separates from the support hand, circles outside the ear,
        // trails the advancing elbow, then turns nose first into the throw.
        // The empty hand pronates and finishes past the opposite hip.
        static readonly ThrowKey[] deliveryKeys={
            new(-.43f, new(.36f,-.78f,.51f),new(-.52f,.42f,.74f),-2.23f,-.14f,.38f),
            new(-.30f, new(.65f,-.73f,.12f),new(-.12f,.64f,.76f),-2.40f,-.09f,.61f),
            new(-.205f,new(.77f,-.27f,-.56f),new(.05f,.97f,.21f),-2.96f,-.04f,.85f),
            new(-.135f,new(.80f,.03f,-.59f),new(.11f,.96f,-.25f),-3.43f,-.03f,.73f),
            new(-.078f,new(.88f,.29f,.35f),new(.04f,.74f,-.67f),-3.78f,-.04f,.42f),
            new(-.038f,new(.78f,.32f,.54f),new(.06f,.86f,-.51f),-3.52f,-.04f,.28f),
            new(-.018f,new(.62f,.34f,.71f),new(.11f,.99f,.04f),-2.96f,-.04f,.20f),
            new(0,     new(.41f,.61f,.69f),new(.01f,.86f,.51f),-2.32f,-.08f,.14f),
            new(.041f, new(-.17f,.30f,.94f),new(-.28f,.04f,.96f),-1.06f,-.30f,-.10f),
            new(.105f, new(-.62f,-.20f,.75f),new(-.69f,-.56f,.44f),-.47f,-.69f,-.46f),
            new(.19f,  new(-.78f,-.51f,.34f),new(-.76f,-.62f,-.13f),-.16f,-.54f,-.52f),
            new(.31f,  new(-.60f,-.76f,.19f),new(-.57f,-.78f,.28f),-.35f,-.38f,-.31f),
            new(.47f,  new(.08f,-.98f,.17f),new(-.30f,-.75f,.58f),-.44f,-.25f,0f)
        };

        static void ThrowPose(float seconds,out Vector3 upper,out Vector3 fore,out Vector3 glove)
        {
            int i=0;
            while(i<deliveryKeys.Length-2 && seconds>deliveryKeys[i+1].Time) i++;
            var a=deliveryKeys[Math.Max(i-1,0)];
            var b=deliveryKeys[i];var c=deliveryKeys[i+1];
            var d=deliveryKeys[Math.Min(i+2,deliveryKeys.Length-1)];
            float span=c.Time-b.Time, u=Clamp((seconds-b.Time)/span);
            float l=u*Sq(1-u)*span/(c.Time-a.Time), r=Sq(u)*(1-u)*span/(d.Time-b.Time);
            if(i==0) l=0;
            Vector3 Curve(Vector3 p,Vector3 q,Vector3 v,Vector3 w)
                => Vector3.Lerp(q,v,Ease(u))+(v-p)*l-(w-q)*r;
            upper=Unit(Curve(a.Upper,b.Upper,c.Upper,d.Upper));
            fore=Unit(Curve(a.Fore,b.Fore,c.Fore,d.Fore));
            glove=Curve(a.Glove,b.Glove,c.Glove,d.Glove);
        }

        void PassArms(float seconds)
        {
            ThrowPose(seconds,out var upper,out var fore,out var glove);
            nose=glove.Z;
            // Bend at the elbow rather than interpolating a wrist through
            // the helmet. Both segments retain their exact bind lengths.
            var shoulder=Pose[12].Point;
            upper=Unit(Vector3.Lerp(Unit(Pose[13].Point-shoulder),upper,passWeight));
            fore=Unit(Vector3.Lerp(Unit(Pose[14].Point-Pose[13].Point),fore,passWeight));
            var rest=new Vector3(.052f,-.34f,0);
            Vector3 elbow=shoulder+upper*rest.Length();
            Pose[12]=new Joint(shoulder,Align(rest,upper));
            // Rotate via forward so a vertical forearm has no half-turn
            // singularity. Fade the sleeve twist away with the gesture.
            var sleeve=Align(Vector3.UnitZ,fore)*Turn(0,-Tau*.25f);
            Pose[13]=new Joint(elbow,Quaternion.Slerp(Align(-Up,fore),sleeve,passWeight));
            var grip=Turn(0,glove.X,glove.Y);
            Pose[14]=new Joint(elbow+fore*.293f,Quaternion.Slerp(Pose[14].Rotation,grip,passWeight));

            float split=Ease((seconds+.43f)/.20f);
            float tuck=Ease((seconds+.215f)/.245f);
            var support=Pose[14].At(new Vector3(-.108f,-.085f,.006f))+new Vector3(-.126f,-.071f,-.021f);
            var point=Vector3.Lerp(support,Pose[6].Point+new Vector3(.08f,-.106f,.505f),split);
            point=Vector3.Lerp(point,Pose[1].At(new Vector3(-.106f,.259f,.259f)),tuck);
            var hand=Pose[8];
            var target=Vector3.Lerp(hand.Point,point,passWeight);
            Chain(6,Pose[6].Point,target,new Vector3(-.59f,-1,-.56f),
                  new Vector3(-.052f,-.34f,0),.293f);
            Pose[8].Rotation=Quaternion.Slerp(hand.Rotation,
                Turn(.21f-.35f*tuck,-2.31f+.68f*split-.76f*tuck,.24f),passWeight);
        }

        // Schedule the stride so the left foot is already coming down as
        // the hips rotate. A late blend between opposite swing phases can
        // otherwise drag the trail foot past the plant in a single tick.
        void TimePassStep()
        {
            if(delivery<=0 || delivery>=cycles.Length) return;
            float phase=cycles[delivery];
            float correction=(float)Math.Round(phase-.065f)+.065f-phase;
            // Distribute the adjustment over preceding *moving* strides.
            // Never introduce a step in a stationary or hidden segment.
            for(int i=0;i<cycles.Length;i++)
                cycles[i]+=correction*Ease(1-(phase-cycles[i])/1.75f);
        }

        void PlantPass(float sec,int side,Sample now,ref Vector3 ankle,ref float pitch,ref float yaw)
        {
            // The left foot braces the forward stride. The trail heel rises
            // as the hips clear. A moving passer releases the back foot early.
            bool lead=side<0;
            float time=lead ? -.005f : -.225f;
            var support=At(delivery+time*hz);
            var offset=new Vector3(side*(lead ? .22f : .18f),.092f,lead ? .315f : -.115f);
            var plant=Rotate(support.Center+Rotate(offset,support.Heading)-now.Center,-now.Heading);
            float start=lead ? -.24f : -.44f, end=lead ? .065f : -.015f;
            float w=Ease((sec-start)/.17f)*(1-Ease((sec-end)/.18f))*passWeight;
            plant.X=side*Clamp(side*plant.X,.095f,.36f);
            plant.Z=Clamp(plant.Z,-.49f,.455f);
            if(w<=0) return;
            float roll=lead ? 0 : .66f*Ease((sec+.232f)/.193f);
            float aim=lead ? -.09f : .7f-.61f*Ease((sec+.22f)/.23f);
            plant+=Rotate(FrontStud,aim)-Vector3.Transform(FrontStud,Turn(aim,roll));
            if(lead) plant.Y+=.073f*Sq(Sin(Tau*.5f*Clamp((sec-start)/.165f)));
            else plant.Y+=.11f*Sq(Sin(Tau*.5f*Clamp((sec+.054f)/.223f)));
            ankle=Vector3.Lerp(ankle,plant,w);
            pitch+=(roll-pitch)*w;
            yaw+=(aim-yaw)*w;
        }
    }
}
