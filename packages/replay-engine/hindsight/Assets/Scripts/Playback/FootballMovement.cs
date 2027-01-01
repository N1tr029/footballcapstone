using System;
using System.Numerics;

namespace Hindsight.Playback
{
    public sealed partial class AthleteMotion
    {
        // The clips share two events per foot: mid-plant and toe-off. The
        // swing between plants is authored in five poses rather than seconds,
        // so changing pace never restarts a leg halfway through its step.
        // Each pose specifies travel between anchors, sole lift and ankle pitch.
        readonly struct StepClip
        {
            readonly Vector3 toe, pass, reach;
            public readonly float Hold, Width;
            public StepClip(float hold, float width, Vector3 toe, Vector3 pass, Vector3 reach)
            {
                Hold=hold; Width=width;
                this.toe=toe; this.pass=pass; this.reach=reach;
            }

            public Vector3 Sample(float t)
            {
                var land=Vector3.UnitX;
                if(t<=0) return default;
                if(t>=1) return land;
                // Continuous position and velocity, including zero velocity
                // at the planted endpoints. Recover the foot before extension.
                int i=(int)(4*t);
                float u=4*t-i;
                var a=i==0 ? -toe : i==1 ? default : i==2 ? toe : pass;
                var b=i==0 ? default : i==1 ? toe : i==2 ? pass : reach;
                var c=i==0 ? toe : i==1 ? pass : i==2 ? reach : land;
                var d=i==0 ? pass : i==1 ? reach : i==2 ? land : 2*land-reach;
                var result=b+.5f*u*((c-a)+u*((2*a-5*b+4*c-d)+u*(3*(b-c)+d-a)));
                result.X=Clamp(result.X);
                result.Y=Math.Max(0,result.Y);
                return result;
            }
        }

        static readonly StepClip Walk=new(.285f,.131f,
            new(.13f,.075f,.41f),new(.48f,.082f,.22f),new(.88f,.044f,-.09f));
        static readonly StepClip Run=new(.17f,.115f,
            new(.13f,.228f,.87f),new(.52f,.211f,.46f),new(.90f,.071f,-.03f));
        static readonly StepClip Sprint=new(.11f,.101f,
            new(.115f,.488f,1.19f),new(.472f,.487f,.72f),new(.896f,.173f,.07f));
        static readonly StepClip Shuffle=new(.213f,.311f,
            new(.17f,.054f,.087f),new(.57f,.069f,.046f),new(.92f,.035f,.012f));
        static readonly StepClip Backpedal=new(.212f,.182f,
            new(.20f,.064f,.08f),new(.56f,.112f,.26f),new(.86f,.056f,.26f));
        static readonly StepClip KickSet=new(.237f,.269f,
            new(.18f,.048f,.05f),new(.61f,.077f,.10f),new(.93f,.032f,.14f));
        static readonly StepClip PowerStep=new(.24f,.233f,
            new(.11f,.064f,.31f),new(.58f,.087f,.14f),new(.92f,.040f,.04f));

        // Smooth gates rather than a winning clip. The same blend is used
        // at the ankle, the belt and the pads. Press describes the strength
        // of a measured pairing, Guard also includes the first pass set.
        internal readonly struct Movement
        {
            public readonly float Jog, Fast, Side, Back, Guard, Press, Rush;
            public Movement(float speed,Dynamics motion,bool line,bool defense,float live)
            {
                float close=1-Ease((speed-4.1f)/2.4f);
                Jog=Ease((speed-1.4f)/2.65f);
                Fast=Ease((speed-4.4f)/3.4f);
                Side=Ease((Math.Abs(motion.Side)-.33f)/.55f);
                Back=Ease((motion.Back-.25f)/.62f);
                Press=motion.Press;
                Guard=Math.Max(Press,line ? live*close : 0);
                Rush=defense ? 1 : 0;
            }
            public float Mix(float walk,float run,float sprint,float side,float back,float set,float push)
            {
                float normal=walk+(run-walk)*Jog;
                normal+=(sprint-normal)*Fast;
                normal+=(side-normal)*Side;
                normal+=(back-normal)*Back;
                return normal+((set+(push-set)*Rush)-normal)*Guard;
            }
            public float HalfStance => Mix(Walk.Hold,Run.Hold,Sprint.Hold,Shuffle.Hold,
                Backpedal.Hold,KickSet.Hold,PowerStep.Hold);
            public float Base => Mix(Walk.Width,Run.Width,Sprint.Width,Shuffle.Width,
                Backpedal.Width,KickSet.Width,PowerStep.Width);
            public Vector3 FootAt(float t)
            {
                var step=Vector3.Lerp(Walk.Sample(t),Run.Sample(t),Jog);
                if(Fast>0) step=Vector3.Lerp(step,Sprint.Sample(t),Fast);
                if(Side>0) step=Vector3.Lerp(step,Shuffle.Sample(t),Side);
                if(Back>0) step=Vector3.Lerp(step,Backpedal.Sample(t),Back);
                if(Guard>0) step=Vector3.Lerp(step,(Rush>0 ? PowerStep : KickSet).Sample(t),Guard);
                return step;
            }
        }

        internal Movement CurrentMove { get; private set; }
        float pressPad;
        readonly int slide;
        Movement SelectMove(float frame,float speed,Dynamics motion)
        {
            float dt=(frame-snap)/hz;
            // Stay in a protection set until a lineman actually releases.
            // A step back out of contact is still a football stance.
            float live=Ease(dt/.25f)*(1-Ease((dt-1.15f)/.76f)*Ease((speed-.8f)/2.5f));
            return new Movement(speed,motion,line,samples[0].Defense,live);
        }

        float Cadence(float speed, Movement m)
        {
            // Steps shorten into traffic. Keep chopping during a stationary
            // drive, without marching when the only motion is camera jitter.
            float rate=m.Mix(speed/(.82f+.37f*speed),speed/(1.03f+.274f*speed),
                speed/(.98f+.303f*speed),speed/(.53f+.207f*speed),
                speed/(.61f+.245f*speed),speed/(.51f+.238f*speed),speed/(.46f+.22f*speed));
            rate=Math.Max(rate,(.90f+.29f*m.Rush)*m.Press);
            return Math.Min(2.64f,rate*(1+.034f*Sin(rhythm)));
        }

        // The first strike is synchronized by the shared onset of contact.
        // After compression a rusher extends and drives. A protector keeps a
        // lower belt, gives with the strike and re-anchors on the trail foot.
        void LineLoad(Movement m,Dynamics motion,float phase,ref float dip,ref float lean,
                      ref float bank,ref float shift,ref float yaw,out float twist)
        {
            float drive=Sin(Tau*(phase+.04f))*Math.Max(Ease(motion.Speed/1.65f),m.Press);
            float strike=motion.Strike;
            float load=motion.Impact;
            float push=m.Rush;
            float work=m.Press;
            float guard=m.Guard;
            float yield=Clamp(motion.Back+.36f*load);
            float sink=.205f+.035f*yield+.035f*load-.025f*strike+.009f*drive*drive;
            float pads=.32f+push*.26f+work*(.112f+.06f*push)-.07f*load+.076f*strike;
            dip+=(sink-dip)*guard;
            lean+=(pads-lean)*guard;
            bank+=(.067f*motion.Side+.012f*drive-bank)*guard;
            shift+=guard*(.012f*drive+.014f*motion.Side);
            yaw*=1-.65f*guard;
            twist=guard*(.034f*drive+.071f*motion.Side+.054f*Sin(rhythm)*work);
            pressPad=(.009f*drive+.066f*strike-.086f*load)*work;
        }

        // Drive the elbow back from the shoulder, then fold the forearm
        // towards the sternum as the opposite knee comes up. A straight
        // interpolation of wrist heights makes the hands paddle in circles.
        static Vector3 RunArm(int s,float swing,float fast,out Vector3 pole)
        {
            float humerus=-.24f+(.68f+.24f*fast)*swing;
            float forearm=humerus+1.44f+.19f*swing;
            float inward=Clamp(.5f+.5f*swing);
            Vector3 upper=Unit(new Vector3(s*(.17f-.115f*swing),-Sin(humerus+Tau*.25f),Sin(humerus)));
            Vector3 lower=Unit(new Vector3(s*(.088f-.45f*inward),-Sin(forearm+Tau*.25f),Sin(forearm)));
            pole=upper;
            return .344f*upper+.293f*lower;
        }

        Vector3 ReadyArms(int s,Vector3 shoulder,Movement m,Dynamics motion,float phase,Vector3 wrist)
        {
            // The near hand leads when mirroring a route. The second hand
            // stays in front of the ribs and both clear the stride.
            float pump=Sin(phase*Tau)*s;
            float mirror=Math.Max(m.Side,m.Back);
            Vector3 guard=new(s*(.045f+.044f*motion.Side*s),-.231f-.042f*pump,.312f+.059f*pump);
            wrist=Vector3.Lerp(wrist,shoulder+guard,mirror);
            float outside=m.Rush;
            float set=.181f+.27f*m.Press+.038f*outside+.054f*Ease(motion.Speed/1.8f);
            float lead=s*Sin(rhythm);
            var punch=new Vector3(s*(-.094f+.126f*outside+.037f*lead),
                -.105f+.057f*lead-.012f*pump,set+pressPad+.013f*pump+.045f*lead);
            return Vector3.Lerp(wrist,shoulder+punch,m.Guard);
        }

        // An explicit carrier slide is different from a lateral slide in
        // coverage. The event marks ground contact. Do not infer one from
        // a decelerating track or a momentary disappearance in a pile.
        void FeetFirst(float seconds)
        {
            float sit=Ease((seconds+.36f)/.36f)*(1-Ease((seconds-.67f)/.64f));
            if(sit<=0) return;
            Falling=true;
            handFreedom=0;
            float extend=sit*Ease((seconds+.33f)/.23f);
            float lean=sit*(.61f+.27f*Ease((seconds+.09f)/.28f));
            var hips=Pose[0];
            hips.Point=Vector3.Lerp(hips.Point,new Vector3(0,.215f,-.06f),sit);
            hips.Rotation=Quaternion.Slerp(hips.Rotation,Turn(.08f,-.65f,.095f),sit);
            Pose[0]=hips;
            var torso=Pose[1];
            torso.Point=hips.At(Up*.09f);
            torso.Rotation=Quaternion.Slerp(torso.Rotation,Turn(.09f,-lean,-.1f),sit);
            Pose[1]=torso;
            Pose[2]=new Joint(torso.At(new(0,.602f,.025f)),Quaternion.Slerp(Pose[2].Rotation,Turn(0,-.16f),sit));
            for(int s=-1;s<=1;s+=2)
            {
                int i=s<0 ? 3 : 9;
                var shoe=Pose[i+2];
                Vector3 heel=new(s*.212f,.117f,s<0 ? .831f : .54f);
                var axis=Vector3.Lerp(Vector3.UnitZ,Up,extend);
                Chain(i,hips.At(new(.117f*s,0,0)),Vector3.Lerp(shoe.Point,heel,extend),axis,-Up*.462f,.456f);
                Pose[i+2].Rotation=Quaternion.Slerp(shoe.Rotation,Turn(.16f*s,-1.07f),extend);
                Vector3 shoulder=torso.At(new(.263f*s,.468f,0));
                var hand=Pose[i+5];
                Vector3 aim=s<0 ? new(-.49f,.194f,-.21f) : torso.At(new(.161f,.23f,.287f));
                Chain(i+3,shoulder,Vector3.Lerp(hand.Point,aim,sit),new(.62f*s,-.4f,-1),
                    new(.052f*s,-.34f,0),.293f);
                Pose[i+5].Rotation=Quaternion.Slerp(hand.Rotation,torso.Rotation*Turn(-.3f,-2.36f,.38f),sit);
            }
        }
    }
}
