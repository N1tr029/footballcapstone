using System;
using System.Numerics;

namespace Hindsight.Playback
{
    // Pure play-time solver. All distances in yards. Rotations and pivots are
    // absolute in the player's local frame, so seeking needs no warm-up.
    public sealed partial class AthleteMotion
    {
        public struct Sample
        {
            public Vector3 Center, Pressure, Ball;
            public bool Unobserved;
            public float Heading, Carry, Reach, SnapHand, Press, Strike, Impact;
            public bool ReceivingSnap, Defense;
            public int PartnerPlusOne;
        }

        public struct Joint
        {
            public Vector3 Point;
            public Quaternion Rotation;
            public Joint(Vector3 p, Quaternion q) { Point = p; Rotation = q; }
            public Vector3 At(Vector3 v) => Point + Vector3.Transform(v, Rotation);
        }

        const float Tau = 6.28318531f;
        static readonly Vector3 Up = Vector3.UnitY;
        readonly Sample[] samples;
        readonly Func<float,Vector3> groundAt;
        readonly Vector3 stature;
        readonly float[] cycles;

        // Signed side = lateral direction in the athlete's own frame. Cut is
        // signed the same way and grows when travel bends across the stance.
        internal struct Dynamics
        {
            public float Side, Back, Cut, Brake, Drive, Bank, Pitch, Lead;
            public float Speed, Press, Strike, Impact, Look, HipTurn;
        }
        readonly Dynamics[] dynamics;
        static Dynamics Blend(Dynamics a,Dynamics b,float t) => new Dynamics {
            Speed=a.Speed+(b.Speed-a.Speed)*t, Press=a.Press+(b.Press-a.Press)*t,
            Strike=a.Strike+(b.Strike-a.Strike)*t, Impact=a.Impact+(b.Impact-a.Impact)*t,
            Side=a.Side+(b.Side-a.Side)*t, Back=a.Back+(b.Back-a.Back)*t,
            Cut=a.Cut+(b.Cut-a.Cut)*t, Brake=a.Brake+(b.Brake-a.Brake)*t,
            Drive=a.Drive+(b.Drive-a.Drive)*t, Bank=a.Bank+(b.Bank-a.Bank)*t,
            Pitch=a.Pitch+(b.Pitch-a.Pitch)*t, Lead=a.Lead+(b.Lead-a.Lead)*t,
            Look=a.Look+(b.Look-a.Look)*t, HipTurn=a.HipTurn+(b.HipTurn-a.HipTurn)*t
        };
        readonly float hz, snap;
        readonly float rhythm, setDepth;
        readonly float setStart, setWeight;
        readonly int firstFoot;
        readonly bool line;
        public readonly Joint[] Pose = new Joint[15];
        internal struct PushOff
        {
            public float Frame;
            public Vector3 Toe, Backward;
        }
        readonly System.Collections.Generic.List<PushOff> pushes = new();
        internal PushOff Launch { get; private set; }
        internal float SprayAge { get; private set; } = -1;

        static float Clamp(float x, float lo = 0, float hi = 1) => Math.Min(Math.Max(x, lo), hi);
        static float Sin(float a) => (float)Math.Sin(a);
        static float Sq(float x) => x*x;
        static float Ease(float u) { u=Clamp(u); return u*u*(3-2*u); }
        static float Angle(float a) => (float)Math.Atan2(Math.Sin(a),Math.Cos(a));
        static Quaternion Turn(float yaw, float pitch = 0, float roll = 0)
            => Quaternion.CreateFromYawPitchRoll(yaw,pitch,roll);
        static Vector3 Rotate(Vector3 v, float yaw) => Vector3.Transform(v,Turn(yaw));
        static Vector3 Unit(Vector3 v) => v / Math.Max(.00001f,v.Length());
        static Quaternion Align(Vector3 a, Vector3 b)
        {
            a = Unit(a); b = Unit(b);
            float w = 1 + Vector3.Dot(a,b);
            if (w < .00001f) return Turn(0,Tau/2);
            return Quaternion.Normalize(new Quaternion(Vector3.Cross(a,b),w));
        }

        public static readonly Vector3 LineBuild = new Vector3(1.105f,1,1.075f);

        public AthleteMotion(Sample[] track, float fps, int snapFrame, bool lineman, int seed, Vector3? build=null, int delivery=-1, int slide=-1,
            Func<float,Vector3> groundAt=null)
        {
            // A few forecast tracks teleport. Limit only the internal stride
            // reference, never the view's recorded world position or ball offset.
            this.groundAt=groundAt;
            stature=build ?? (lineman ? LineBuild : Vector3.One);
            this.delivery=delivery;
            this.slide=slide;
            samples = (Sample[])track.Clone();
            Vector3 velocity=Vector3.Zero;
            for (int i=1;i<track.Length;i++)
            {
                // A short, continuous estimate can keep its stride. Reset
                // when the newly acquired position is out of running range.
                if (track[i].Unobserved != track[i-1].Unobserved &&
                    Vector3.Distance(track[i].Center,track[i-1].Center)*fps>10.9f)
                {
                    velocity=Vector3.Zero;
                    samples[i].Ball+=samples[i-1].Center-track[i].Center;
                    samples[i].Center=samples[i-1].Center;
                    continue;
                }
                var v=(track[i].Center-track[i-1].Center)*fps;
                v/=Math.Max(1,v.Length()/10.9f);
                var change=v-velocity;
                velocity=i==1 ? v : velocity+change/Math.Max(1,change.Length()*fps/23);
                samples[i].Center=samples[i-1].Center+velocity/fps;
                samples[i].Ball+=samples[i].Center-track[i].Center;
                samples[i].Heading=samples[i-1].Heading+Clamp(Angle(track[i].Heading-samples[i-1].Heading),-10/fps,10/fps);
            }
            hz = fps;
            snap = snapFrame;
            line = lineman;
            rhythm = (seed % 23) * .83f;
            setDepth = (seed % 11) * .01f;
            // The first drive step after the snap cannot be evidence of
            // motion before it. Decide who is set using the approach only.
            if(snapFrame>=.28f*hz && snapFrame<track.Length && !track[snapFrame].Unobserved)
            {
                int k=snapFrame;
                while(k>0 && !track[k-1].Unobserved && snapFrame-k<.48f*hz) k--;
                if(snapFrame-k>=.26f*hz)
                {
                    float approach=Vector3.Distance(track[snapFrame].Center,track[k].Center)*hz/(snapFrame-k);
                    setWeight=1-Ease((approach-(line ? 1.15f : .75f))/.88f);
                    while(k>0 && !track[k-1].Unobserved &&
                          Vector3.Distance(track[snapFrame].Center,track[k-1].Center)<.45f) k--;
                    setStart=k;
                }
            }
            // Estimate approach and exit velocities over the same duration at
            // every tracking frequency. The player's heading need not match
            // travel direction, especially for a defender in coverage.
            dynamics = new Dynamics[track.Length];
            cycles = new float[track.Length];
            cycles[0] = (seed%13)/13f;
            for (int i=0; i<track.Length; i++)
            {
                var mid=samples[i];
                float past=Math.Min(i,hz*.22f), future=Math.Min(track.Length-1-i,hz*.22f);
                var vin=(mid.Center-At(i-past).Center)*(hz/Math.Max(.001f,past));
                var vout=(At(i+future).Center-mid.Center)*(hz/Math.Max(.001f,future));
                if(past==0) vin=vout;
                if(future==0) vout=vin;
                float approach=vin.Length(), exit=vout.Length();
                var local=Rotate((vin+vout)*.5f,-mid.Heading);
                // At speed a player can look back over one shoulder while
                // still running a route. Open the pelvis and both footholds
                // into travel together. Preserve a deliberate backpedal.
                float bearing=(float)Math.Atan2(local.X,local.Z);
                float open=Ease((local.Length()-3.25f)/2.6f)*(1-mid.Press);
                if(mid.ReceivingSnap && i<=delivery) open=0;
                float turn=Clamp(bearing,-1.55f,1.55f)*open*(1-Ease((Math.Abs(bearing)-2.32f)/.69f));
                local=Rotate(local,-turn);
                var lateral=Rotate(vout-vin,-mid.Heading).X;
                float speedChange=(exit-approach)/(.5f*(past+future)+.0001f)*hz;
                float bend=Vector3.Distance(Unit(vin),Unit(vout));
                float cut=Clamp((bend-.18f)/.43f)*Clamp((Math.Min(approach,exit)-1.45f)/1.95f);
                var toBall=Rotate(mid.Ball-mid.Center,-mid.Heading);
                toBall.Y=0;
                float look=Clamp((float)Math.Atan2(toBall.X,toBall.Z),-1,1)
                    *Ease((toBall.Length()-.52f)/1.18f)*Ease(1.75f*(1+Unit(toBall).Z));
                dynamics[i]=new Dynamics {
                    Look=look,HipTurn=turn,
                    Speed=local.Length(), Press=mid.Unobserved ? 0 : mid.Press,
                    Strike=mid.Strike, Impact=mid.Impact,
                    Side=Clamp(local.X/Math.Max(2,local.Length()),-1,1),
                    Back=Clamp(-local.Z/Math.Max(2,local.Length())),
                    Cut=cut*Clamp(lateral/1.65f,-1,1),
                    Brake=Clamp((-speedChange-1)/9), Drive=Clamp((speedChange-1)/9)
                };
            }
            // Select a gait over an approach, not from an individual
            // exposure. Preserve the exact strike and partner timing.
            var raw=(Dynamics[])dynamics.Clone();
            float previous=0;
            for(int i=0;i<samples.Length;i++)
            {
                var m=raw[i];
                float total=1;
                for(int k=1;k<.19f*hz;k++)
                {
                    float w=1-k/(.19f*hz);
                    for(int j=i-k;j<=i+k;j+=2*k)
                    {
                        if(j<0 || j>=samples.Length) continue;
                        total+=w;
                        m=Blend(m,raw[j],w/total);
                    }
                }
                m.Strike=raw[i].Strike; m.Impact=raw[i].Impact; m.Press=raw[i].Press;
                float live=1-SetAt(i);
                m.Speed*=live; m.Side*=live; m.Back*=live;
                m.HipTurn*=live; m.Cut*=live; m.Brake*=live; m.Drive*=live;
                dynamics[i]=m;
                float speed=m.Speed*Ease((m.Speed-.22f)/.58f);
                float rate=Cadence(speed,SelectMove(i,m.Speed,m));
                if(i>0) cycles[i]=cycles[i-1]+.5f*(rate+previous)/hz;
                previous=rate;
            }
            LoadTorso();
            AlignPlants();
            TimePassStep();
            if(setWeight>0)
            {
                // The first foot to land out of the set is the foot
                // closest to mid-support on the first beat of the gait.
                float f=Math.Min(samples.Length-1,snap+.19f*hz);
                int k=(int)f;
                float beat=cycles[k]+(cycles[Math.Min(k+1,cycles.Length-1)]-cycles[k])*(f-k);
                firstFoot=Sin(Tau*(beat+.25f))>0 ? -1 : 1;
            }
            LocatePushOffs(track,build ?? (line ? LineBuild : Vector3.One));
        }

        // Integrate a critically damped pitch and roll response in play time.
        // Substeps sample a moving target even on 10 Hz tracking. Saving the
        // resulting angles with the gait keeps reverse scrubs deterministic.
        void LoadTorso()
        {
            int steps=Math.Max(1,(int)Math.Ceiling(96/hz));
            float dt=1/(hz*steps), omega=line?13:16;
            float decay=(float)Math.Exp(-omega*dt);
            Vector2 angle=default, rate=default;
            for(int i=0;i<samples.Length;i++)
            {
                for(int j=1;j<=steps;j++)
                {
                    // A small anticipation of the upcoming load lets the
                    // runner set the shoulders before the outside plant.
                    float f=Clamp(i-1+(j-.5f)/steps+hz*.042f,0,samples.Length-1);
                    float span=Math.Min(.31f*hz,Math.Min(f,samples.Length-1-f));
                    Vector2 target=default;
                    if(span>.12f*hz)
                    {
                        var mid=At(f);
                        var accel=Rotate(At(f-span).Center+At(f+span).Center-2*mid.Center,-mid.Heading)*Sq(hz/span);
                        float load=Ease((dynamics[i].Speed-.48f)/2.6f);
                        target=new Vector2(Clamp(-.021f*accel.X,-.23f,.23f)*load,
                            Clamp(.011f*accel.Z,-.09f,.135f)*(.33f+.67f*load));
                    }
                    var error=angle-target;
                    var impulse=rate+omega*error;
                    angle=target+(error+dt*impulse)*decay;
                    rate=(rate-dt*omega*impulse)*decay;
                }
                dynamics[i].Bank=angle.X;
                dynamics[i].Pitch=angle.Y;
                // Look through the turn. A wrapped heading delta avoids a
                // head snap when a player rotates through north.
                float delta=Angle(At(i+.145f*hz).Heading-samples[i].Heading);
                dynamics[i].Lead=Clamp(.41f*delta,-.24f,.24f);
            }
        }

        static readonly Vector3 FrontStud=new(0,-.091f,.19f);

        float SetAt(float f) => setWeight*Ease((f-setStart)/(.16f*hz))
            *(1-Ease((f-snap)/(.19f*hz)));

        // At the apex of a cut the OUTSIDE foot has to take the load. Move
        // the whole rhythm to the first plant, then distribute any subsequent
        // adjustment over the intervening strides so cadence stays continuous.
        void AlignPlants()
        {
            int previous=-1;
            float offset=0;
            for(int i=1;i<cycles.Length-1;i++)
            {
                float force=Math.Abs(dynamics[i].Cut);
                if(force<.54f || force<Math.Abs(dynamics[i-1].Cut)
                    || force<=Math.Abs(dynamics[i+1].Cut)) continue;
                if(previous>=0 && cycles[i]-cycles[previous]<1.65f) continue;
                if(force>.65f && i>snap && !samples[i-1].Unobserved && !samples[i].Unobserved && !samples[i+1].Unobserved) pushes.Add(new PushOff { Frame=i });
                float foot=dynamics[i].Cut<0?.5f:0;
                float corrected=(float)Math.Round(cycles[i]+offset-foot)+foot-cycles[i];
                for(int f=previous+1;f<i;f++)
                {
                    float u=previous<0?1:Clamp((cycles[f]-cycles[previous])/(cycles[i]-cycles[previous]));
                    cycles[f]+=offset+(corrected-offset)*u;
                }
                if(previous>=0) cycles[previous]+=offset;
                previous=i;
                offset=corrected;
            }
            if(previous>=0)
                for(int i=previous;i<cycles.Length;i++) cycles[i]+=offset;
        }

        // Sample only strong cuts when preparing a track. Keep the release
        // in the original field coordinates, even if the stride reference
        // was smoothed. Seeking back to an instant reproduces the same spray.
        void LocatePushOffs(Sample[] track, Vector3 build)
        {
            int count=0;
            for(int k=0;k<pushes.Count;k++)
            {
                int apex=(int)pushes[k].Frame;
                int foot=dynamics[apex].Cut<0 ? 11 : 5;
                float step=hz/96;
                PoseAt(apex);
                if(Pose[foot].At(FrontStud).Y>.009f) continue;
                for(int j=1;j<=17;j++)
                {
                    float frame=apex+j*step;
                    if(frame>=track.Length-1) break;
                    var boot=Pose[foot];
                    PoseAt(frame);
                    if(Pose[foot].At(FrontStud).Y<=.009f) continue;
                    frame-=step;
                    int i=(int)frame;
                    float t=frame-i;
                    var center=Vector3.Lerp(track[i].Center,track[i+1].Center,t);
                    float yaw=track[i].Heading+t*Angle(track[i+1].Heading-track[i].Heading);
                    var toe=boot.At(FrontStud)*build;
                    toe=center+Rotate(toe,yaw);
                    toe.Y=.018f;
                    var exit=At(frame+.08f*hz).Center-At(frame).Center;
                    if(exit.LengthSquared()>.0064f)
                        pushes[count++]=new PushOff {Frame=frame,Toe=toe,Backward=-Unit(exit)};
                    break;
                }
            }
            pushes.RemoveRange(count,pushes.Count-count);
            SprayAge=-1;
        }

        Sample At(float f)
        {
            f = Clamp(f,0,samples.Length-1);
            int i=(int)f;
            var a=samples[i]; var b=samples[Math.Min(i+1,samples.Length-1)];
            float u=f-i;
            return new Sample {
                Center=Vector3.Lerp(a.Center,b.Center,u),
                Heading=a.Heading+Angle(b.Heading-a.Heading)*u,
                Pressure=Vector3.Lerp(a.Pressure,b.Pressure,u),
                Ball=Vector3.Lerp(a.Ball,b.Ball,u),
                Carry=a.Carry+(b.Carry-a.Carry)*u,
                Reach=a.Reach+(b.Reach-a.Reach)*u,
                Defense=a.Defense,
                ReceivingSnap=a.ReceivingSnap,
                SnapHand=a.SnapHand+(b.SnapHand-a.SnapHand)*u
            };
        }

        // Find the world-space mid-stance anchor by inverting accumulated cadence.
        Vector3 Anchor(float phase,int s,out float footYaw)
        {
            int a=0, b=cycles.Length-1;
            while (b-a>1)
            {
                int m=(a+b)/2;
                if (cycles[m]<phase) a=m; else b=m;
            }
            float t=Clamp((phase-cycles[a])/Math.Max(.00001f,cycles[b]-cycles[a]));
            var stance=At(a+t);
            var move=Blend(dynamics[a],dynamics[b],t);
            float lateral=Math.Abs(move.Side);
            float outside=Clamp(-s*move.Cut);
            var movement=SelectMove(a+t,move.Speed,move);
            float width=movement.Base+.127f*outside*(1-movement.Guard);
            float heading=stance.Heading+move.HipTurn;
            footYaw=heading+.11f*s+.26f*move.Side+.15f*move.Cut;
            float split=(Sin(rhythm)<0 ? -1 : 1)*movement.Guard*.123f;
            var offset=new Vector3(s*width,0,.11f*move.Brake+.046f*outside+s*(.086f*lateral+split));
            // Cadence follows the filtered velocity. A planted shoe needs
            // the actual world position, including the lateral contact step.
            if(groundAt!=null)
                return groundAt(a+t)+Rotate(offset*stature,heading);
            return stance.Center+Rotate(offset,heading);
        }

        Vector3 Foot(float frame,float phase,int s,Sample now,Dynamics move,float speed,float crouch,
                     out float pitch,out float yaw)
        {
            float u=phase-(float)Math.Floor(phase);
            float lateral=Math.Abs(move.Side);
            var motion=CurrentMove;
            float hold=motion.HalfStance;
            // A lateral plant must release before the pelvis passes the
            // instep. Otherwise the leg's separation limit tows a planted
            // boot along with the hips. Use a shorter plant at high speed.
            if(lateral>.1f && speed>.72f)
            {
                float room=Math.Min(motion.Base-.078f,.57f-motion.Base);
                float limit=room*Cadence(speed,motion)/(lateral*speed);
                hold=Math.Min(hold,Math.Max(.085f,limit));
            }
            float swing=Clamp((u-hold)/(1-2*hold));
            var key=motion.FootAt(swing);
            float plant=phase-u-(s>0?.5f:0);
            Vector3 start=Anchor(plant,s,out float fromYaw);
            Vector3 end=Anchor(plant+1,s,out float toYaw);
            Vector3 delta=end-start;
            // During the first step the target may be a whole stride away.
            // Transfer support gradually even when a steep velocity change
            // would otherwise switch directly from the set to a full stride.
            float moving=Math.Max(Ease((speed-.20f)/1.32f),motion.Press);
            float stride=Math.Max(Clamp(delta.Length()/.74f),motion.Press)*moving;
            float ease=key.X;
            var target=Vector3.Lerp(start,end,ease);
            var local=Rotate(target-now.Center,-now.Heading);
            if(groundAt!=null) local/=stature;
            local=Rotate(local,-move.HipTurn);
            // An inside cut can take the hips past a world anchor sooner
            // than the next mid-plant. Release the boot and flex the knee
            // instead of dragging a straight leg across the turf. Keep
            // the crossing foot on its own side of the stance knee.
            float across=s*local.X;
            float gather=Ease((.093f-across)/.235f);
            float stretch=Ease((across-.52f)/.245f);
            float recover=Math.Max(gather,stretch)*(1-Ease(key.Y/.13f))*Ease(speed/1.85f);
            local.X=s*(Clamp(across,.068f,.583f)+.057f*gather-.032f*stretch);
            // During a sprint, consecutive plant anchors can be several
            // yards apart. Sweeping the straight chord between them in a
            // fraction of a cycle produces a visible kick. In free flight
            // recover the heel relative to the hips, blending back onto the
            // measured landing point before the studs take weight.
            float freeRun=motion.Jog*(1-motion.Side)*(1-motion.Back)*(1-motion.Guard);
            float airborne=Ease(swing/.21f)*Ease((1-swing)/.22f);
            if(freeRun*airborne>0)
            {
                // Flex the knee immediately after toe-off. Fold the heel
                // up behind the thigh before bringing the shin forward.
                // The cleat has already started sweeping back at touchdown.
                float arc=-.487f-.066f*motion.Fast+(.96f+.105f*motion.Fast)*Ease((swing-.205f)/.605f);
                local.Z+=(arc-local.Z)*freeRun*airborne;
                local.X+=(s*.113f-local.X)*freeRun*airborne;
            }
            float extension=local.Z;
            local.Z=Clamp(extension,-.48f-.32f*key.Y,.46f);
            float toeOff=Clamp((-extension-.32f)*3);
            float landing=Clamp((extension-.36f)*2);
            yaw=s*.11f+Clamp(Angle(fromYaw+Angle(toYaw-fromYaw)*ease-now.Heading-move.HipTurn-s*.11f),-.73f,.73f)*moving;
            // Transfer load onto the front studs before swinging the leg.
            // Rotate around the contact point, not the ankle joint. Blend
            // back to a free ankle as the shoe clears the turf.
            float forward=Clamp((1-move.Back)*(1-lateral)*speed/4);
            float roll=Ease((u-.62f*hold)/(.38f*hold))*(1-Ease(swing/.24f))*forward;
            float free=Ease(swing/.23f);
            pitch=(key.Z*stride+.26f*toeOff*free+.33f*roll)*moving;
            var pivot=Rotate(FrontStud,yaw)-Vector3.Transform(FrontStud,Turn(yaw,pitch));
            local+=pivot*(1-free);
            float clearance=key.Y*stride+.064f*toeOff*free+.041f*landing;
            clearance+=recover*.108f;
            pitch+=recover*.21f;
            local.Y=.092f+Math.Max(pivot.Y,local.Y+clearance);
            float stagger=now.ReceivingSnap ? .044f : line ? .108f : now.Defense ? .126f : .207f;
            float lead=Sin(rhythm)<0 ? -1 : 1;
            var rest=new Vector3(s*(.128f+.092f*crouch+(now.Defense ? .052f : 0)),.092f,s*lead*stagger*Clamp(crouch*2.4f));
            yaw+=move.HipTurn;
            var foot=Rotate(Vector3.Lerp(rest,local,moving),move.HipTurn);
            float age=(frame-snap)/hz;
            if(setWeight>0 && frame>=setStart && age<.34f)
            {
                var setPose=At(snap);
                var offset=(groundAt!=null ? groundAt(snap) : setPose.Center)-now.Center;
                float heading=Angle(setPose.Heading-now.Heading);
                var planted=Rotate(rest,heading)+Rotate(offset,-now.Heading)/stature;
                // Finish the first step while the trail leg is still
                // driving. Lift the moving boot in proportion to how far
                // it has to travel, leaving quiet feet on the grass.
                float release=age<0 ? Ease((offset.Length()-.095f)/.17f)
                    : Ease((age-(s==firstFoot ? 0 : .125f))/(s==firstFoot ? .202f : .215f));
                float set=age<0 ? SetAt(frame) : setWeight;
                float anchor=set*(1-release);
                float distance=Vector3.Distance(planted,foot);
                yaw+=(heading+s*.11f-yaw)*anchor;
                pitch*=1-anchor;
                foot=Vector3.Lerp(foot,planted,anchor);
                if(age>0)
                {
                    float lift=4f*anchor*release*Ease((distance-.05f)/.29f);
                    foot.Y=Math.Max(foot.Y,.092f+.087f*lift);
                    pitch+=.174f*lift;
                }
            }
            return foot;
        }

        void Chain(int i, Vector3 start, Vector3 target, Vector3 bend, Vector3 rest, float length)
        {
            float l=rest.Length();
            var axis=Unit(target-start);
            float d=Clamp((target-start).Length(),Math.Abs(l-length)+.001f,l+length-.0002f);
            float x=(l*l-length*length+d*d)/(2*d);
            var normal=Unit(bend-axis*Vector3.Dot(bend,axis));
            var mid=start+axis*x+normal*(float)Math.Sqrt(Math.Max(0,l*l-x*x));
            var end=start+axis*d;
            Pose[i]=new Joint(start,Align(rest,mid-start));
            Pose[i+1]=new Joint(mid,Align(-Up,end-mid));
            Pose[i+2]=new Joint(end,Pose[i+1].Rotation);
        }

        internal float SampleFrame { get; private set; }
        internal bool Falling { get; private set; }
        internal int PressPartner { get; private set; }=-1;
        float handFreedom;
        public float Grip { get; private set; }
        float gather;
        // Ball rests over the inside of the carrying forearm. Bring it
        // toward the fingers as the throwing arm cocks back.
        public Vector3 Pocket => Vector3.Lerp(CarryPocket,
            (Pose[8].Point+Pose[14].Point)*.5f+new Vector3(0,.034f,.056f),gather);
        Vector3 CarryPocket => Vector3.Lerp(
            Vector3.Lerp(Pose[13].Point,Pose[14].Point,.64f)+Pose[1].At(new Vector3(-.061f,.097f,.005f))-Pose[1].Point,
            Pose[14].At(new Vector3(-.108f,-.085f,.006f)),passWeight);
        public Vector3 BallAxis => Unit(Vector3.Lerp(Pose[14].Point-Pose[13].Point,
            new Vector3(0,Sin(nose),Sin(Tau*.25f-nose)),passWeight));
        // Translate only the body. Re-solve legs to the original shoe anchors,
        // then bring free hands toward the opposing shoulder pads.
        internal void Brace(Vector3 shift,Vector3 target,float weight,bool inside)
        {
            if (Falling)
            {
                // During the roll the limbs are no longer planted. Translate
                // them together so a collision cannot stand the player up.
                for (int i=0;i<Pose.Length;i++) Pose[i].Point+=shift;
                return;
            }
            float freeArm=weight*Grip*(1-passWeight)*Clamp(.75f-target.X*2);
            weight*=handFreedom;
            if (shift.LengthSquared()<1e-10f && weight<=0 && freeArm<=0) return;
            for(int i=0;i<3;i++) Pose[i].Point+=shift;
            for(int s=-1;s<=1;s+=2)
            {
                int i=s<0?3:9;
                var boot=Pose[i+2];
                var forward=Vector3.Transform(Vector3.UnitZ,boot.Rotation);
                forward.Y=0;
                Chain(i,Pose[i].Point+shift,boot.Point,forward,-Up*.462f,.456f);
                Pose[i+2].Rotation=boot.Rotation;
                if(passWeight>0 && weight<=0 && (s>0 || freeArm<=0))
                {
                    // Pressure can displace the torso without moving the
                    // elbow back to a generic blocking pose during a pass.
                    for(int j=i+3;j<=i+5;j++) Pose[j].Point+=shift;
                    continue;
                }
                var shoulder=Pose[i+3].Point+shift;
                // An inside punch meets the chest. The other player's arms
                // work outside the elbows to reach the shoulder pads.
                float lane=inside ? .088f:.276f;
                var palm=target+new Vector3(s*lane,inside ? -.039f:.041f,
                    (inside ? -.013f:.036f)+Math.Min(.018f,pressPad));
                palm.X=s*Clamp(s*palm.X,.061f,.46f);
                float guard=s<0 ? Math.Max(weight,freeArm):weight;
                var wrist=Vector3.Lerp(Pose[i+5].Point+shift,palm,guard);
                float flare=.53f+guard*(inside ? -.9f:1.12f);
                Chain(i+3,shoulder,wrist,new Vector3(flare*s,-.68f,-1),
                    new Vector3(.052f*s,-.34f,0),.293f);
                Pose[i+5].Rotation=Quaternion.Slerp(Pose[i+5].Rotation,Turn(-.19f*s,-2.56f,.14f*s),guard);
                if(s>0) Pose[i+5].Rotation=Quaternion.Slerp(Pose[i+5].Rotation,
                    Pose[1].Rotation*Turn(-.31f,-2.36f,.38f),Grip*(1-passWeight));
            }
        }

        internal bool CanParry => !Falling && handFreedom>.95f && passWeight==0f;

        // Resolve a displaced arm as a two-bone chain, preserving the
        // orientation of the palm and the length of each segment.
        internal void Parry(int i,Vector3 wristDelta,Vector3 elbowDelta)
        {
            int s=i==6 ? -1 : 1;
            var hand=Pose[i+2];
            var shoulder=Pose[i].Point;
            var bend=Pose[i+1].Point-shoulder+elbowDelta;
            var wrist=hand.Point+wristDelta;
            var axis=Unit(wrist-shoulder);
            bend-=axis*Vector3.Dot(bend,axis);
            if(bend.LengthSquared()<.0025f) bend+=new Vector3(.05f*s,-.08f,-.07f);
            Chain(i,shoulder,wrist,bend,new Vector3(.052f*s,-.34f,0),.293f);
            Pose[i+2].Rotation=hand.Rotation;
        }

        public void Solve(float frame, float carry = -1)
        {
            Falling=false;
            SampleFrame=frame=Clamp(frame,0,samples.Length-1);
            SprayAge=-1;
            foreach(var push in pushes)
            {
                float age=(frame-push.Frame)/hz;
                if(age>=0 && age<.5f) { Launch=push; SprayAge=age; break; }
            }
            PoseAt(frame, carry);
            if(slide>=0 && passWeight==0) FeetFirst((frame-slide)/hz);
        }

        void PoseAt(float frame, float carry = -1)
        {
            int index=(int)frame;
            float phase=cycles[index]+(cycles[Math.Min(index+1,cycles.Length-1)]-cycles[index])*(frame-index);
            var now=At(frame);
            if (carry>=0) now.Carry=carry;
            var move=Blend(dynamics[index],dynamics[Math.Min(index+1,dynamics.Length-1)],frame-index);
            float poised=SetAt(frame);
            move.Bank*=1-poised; move.Pitch*=1-poised;
            int first=samples[index].PartnerPlusOne, last=samples[Math.Min(index+1,samples.Length-1)].PartnerPlusOne;
            float change=frame-index;
            PressPartner=(change<.5f ? first : last)-1;
            if(first!=last && first>0 && last>0)
                move.Press*=Ease(Math.Abs(2*change-1));
            float cut=Math.Abs(move.Cut), lateral=Math.Abs(move.Side);
            Grip=now.Carry;
            float sec=(frame-delivery)/hz;
            passWeight=delivery<0 ? 0 : Ease((frame-snap)/(.32f*hz))*
                (1-Ease((sec-.25f)/.26f))*Math.Max(now.Carry,Ease((sec+.58f)/.15f));
            gather=now.Reach*(1-passWeight);
            handFreedom=1-Clamp(now.SnapHand+now.Reach+passWeight+now.Carry);
            float speed=move.Speed, run=Clamp(speed/7), active=Ease((speed-.24f)/1.52f);
            CurrentMove=SelectMove(frame,speed,move);
            float wave=Sin(Tau*phase)*active;
            float sprint=Ease((speed-3)/5)*(1-lateral)*(1-move.Back);
            float stride=wave*(1-1.82f*move.Back-.46f*lateral);
            var pressure=Rotate(now.Pressure,-now.Heading);
            float contact=Clamp(pressure.Length())*(1-poised);
            float ready=1-Ease((frame-snap)/(.42f*hz));
            // Lower pads into a staggered football stance without dropping
            // every lineman into a deep squat before the snap.
            // Offset the cadence across the formation. Weight shifts affect
            // the upper body only, leaving both cleats fixed on the field.
            float set=ready*(1-active);
            float breath=set*Sin(rhythm+frame/hz*2.6f);
            // Even when the film has no depth chart, distinguish a down
            // lineman, pass protector, split receiver and shotgun passer.
            float down=line && now.Defense ? set : 0;
            float hinge=Math.Max(down,now.SnapHand);
            float readyDepth=line ? .68f : now.ReceivingSnap ? .14f : now.Defense ? .44f : .32f;
            float cover=now.Defense && !line ? 1-Ease((speed-2.4f)/2.55f) : 0;
            float crouch=Clamp(Math.Max(.405f*cover,readyDepth*ready)+setDepth*set+.12f*(1-active)+.34f*contact+.10f*hinge);
            // Lower the center of mass on entry, then extend the loaded knee
            // on exit. Braking and backpedaling remain different postures.
            float sink=.082f*cut+.052f*move.Brake*active+.064f*move.Back+.052f*lateral;
            float dip=Math.Min(.143f,sink)*(1-crouch)+.068f+.204f*crouch+.122f*hinge;
            // Stance absorbs load. Only a forward run has a flight phase.
            float bounce=CurrentMove.Mix(.027f,.052f,.072f,.017f,.021f,.012f,.014f);
            dip+=bounce*(.66f-Sq(wave))*active;
            float bank=Clamp(move.Bank+.09f*pressure.X,-.24f,.24f);
            float lean=Clamp(.126f-.115f*move.Back-.05f*lateral+.048f*move.Drive*active+.29f*hinge+.63f*crouch+.133f*run+move.Pitch-.052f*pressure.Z+
                .008f*breath+(line?.24f:.062f)*set,-.09f,1.28f);
            float yaw=.36f*move.Side;
            // Weight crosses the stance leg at mid-plant. The hips turn
            // with the advancing thigh, the pads with the opposite arm.
            float shift=.016f*active*Sin(Tau*(phase-.25f));
            LineLoad(CurrentMove,move,phase,ref dip,ref lean,ref bank,ref shift,ref yaw,out float blockTwist);
            // The belt opens before the pads. Shift from the loaded back
            // leg onto the planted left foot and keep the eyes downfield.
            float load=Ease((sec+.46f)/.24f), drive=Ease((sec+.22f)/.22f);
            float clear=Ease((sec+.132f)/.23f), finish=Ease((sec-.025f)/.18f);
            float reset=Ease((sec-.17f)/.32f);
            float belt=(.27f+.32f*load-.89f*drive)*(1-reset);
            float coil=(.37f+.60f*load-1.50f*clear-.42f*finish)*(1-reset);
            float driveStep=passWeight*load*(1-reset);
            shift+=driveStep*(.046f-.092f*drive);
            dip+=(.173f-.077f*drive+.060f*finish-dip)*driveStep;
            lean+=(.063f-.12f*load+.21f*clear+.22f*finish-lean)*passWeight;
            bank+=(.035f+.112f*drive-.13f*finish-bank)*passWeight;
            yaw+=move.HipTurn;
            var hips=new Joint(new Vector3(shift+.03f*move.Cut,1.01f-dip+.004f*breath,-.144f*crouch-.041f*move.Brake*active-.065f*CurrentMove.Guard+driveStep*(.14f*drive-.085f))-pressure*.032f,
                Turn((yaw-.11f*stride)*(1-passWeight)+belt*passWeight,.08f*crouch,bank*.22f));
            Pose[0]=hips;
            float lead=move.Lead*active*(1-contact)*(1-passWeight);
            float twist=((.118f*stride+.095f*move.Cut+.22f*lead)*(1-CurrentMove.Guard)+blockTwist)*(1-passWeight)+coil*passWeight;
            float chestTurn=move.HipTurn*(.54f-.34f*now.Reach)*(1-passWeight);
            twist+=chestTurn;
            Pose[1]=new Joint(hips.At(Up*.09f),Turn(twist,lean,bank));
            var ball=Rotate(now.Ball-now.Center,-now.Heading);
            float look=move.Look*(1-.55f*sprint);
            float scan=set*(line?.022f:.07f)*Sin(rhythm+frame/hz*1.55f);
            Pose[2]=new Joint(Pose[1].At(new Vector3(0,.602f,.025f)),
                    Turn((look*.47f*(1-now.Carry)+.12f*move.Cut+lead+scan)*(1-passWeight),lean*.20f,bank*.22f));

            var stance=now;
            if(groundAt!=null) stance.Center=groundAt(frame);
            float running=CurrentMove.Jog*(1-CurrentMove.Side)*(1-CurrentMove.Back)*(1-CurrentMove.Guard)
                *(1-contact)*(1-set)*(1-.55f*cut);
            for(int s=-1;s<=1;s+=2)
            {
                int i=s<0?3:9;
                var ankle=Foot(frame,phase+(s<0?0:.5f),s,stance,move,speed,crouch,out float pitch,out float footYaw);
                if(driveStep>0) PlantPass(sec,s,now,ref ankle,ref pitch,ref footYaw);
                var knee=Rotate(new Vector3(.095f*s,0,1),.5f*(footYaw+yaw));
                Chain(i,hips.At(new Vector3(.117f*s,0,0)),ankle,knee,-Up*.462f,.456f);
                Pose[i+2].Rotation=Turn(footYaw,pitch);
                var shoulder=Pose[1].At(new Vector3(.263f*s,.468f,0));
                float pump=-s*stride;
                // Extend the inside arm as a counterweight. The outside
                // elbow tucks in and drives forward on the exit stride.
                float inside=s*move.Cut;
                var wrist=shoulder+new Vector3(s*(.092f-.052f*pump+.177f*cut+.098f*lateral+.094f*inside),
                    -.531f+.293f*run+(.18f+.108f*sprint)*pump+.079f*inside+.16f*sprint*Sq(Clamp(-pump)),
                    .15f+(.28f+.086f*sprint)*pump-.084f*inside);
                var arm=RunArm(s,-s*Sin(Tau*(phase-.032f)),CurrentMove.Fast,out var pole);
                wrist=Vector3.Lerp(wrist,shoulder+Rotate(arm,chestTurn),running);
                if (set>0)
                {
                    // Hands ready for the exchange, or staggered out in
                    // front of the knees, rather than hanging at the hips.
                    var readyHand=now.ReceivingSnap ? new Vector3(s*.122f,1.24f+.016f*breath,.48f)
                        : shoulder+new Vector3(-s*.054f,-.39f+.079f*s*Sin(rhythm),.27f+.04f*breath);
                    if (line && !now.ReceivingSnap)
                    {
                        bool handDown=now.Defense && s==(Sin(rhythm)<0 ? -1 : 1);
                        readyHand=handDown ? new Vector3(s*.26f,.152f,.426f)
                            : shoulder+new Vector3(s*.046f,-.272f+.048f*s*Sin(rhythm),-.086f);
                    }
                    wrist=Vector3.Lerp(wrist,readyHand,set);
                }
                var guard=shoulder+new Vector3(-s*.055f,-.075f,.52f);
                wrist=Vector3.Lerp(wrist,guard,contact);
                wrist=ReadyArms(s,shoulder,CurrentMove,move,phase,wrist);
                // High and tight, with the right elbow pulled back to the ribs.
                if(s>0) wrist=Vector3.Lerp(wrist,Pose[1].At(new Vector3(.198f,.266f,.271f)),now.Carry);
                else wrist=Vector3.Lerp(wrist,shoulder+new Vector3(.159f,-.17f,.294f),now.Carry*contact*.54f);
                // At arrival a tracked ball may be projected behind a shoulder.
                // Gather in front of the pads, then tuck under the carrying arm.
                var catchPoint=new Vector3(Clamp(ball.X,-.29f,.29f),
                    Clamp(ball.Y,1.08f,1.92f),Clamp(ball.Z,.41f,.71f));
                wrist=Vector3.Lerp(wrist,catchPoint+new Vector3(.113f*s,-.04f,0),now.Reach);
                float free=running*(1-now.Reach)*(1-(s>0 ? Math.Max(now.Carry,now.SnapHand) : 0));
                var elbow=Vector3.Lerp(new Vector3(.53f*s,-.68f,-1),Rotate(pole,chestTurn),free);
                if(s>0) wrist=Vector3.Lerp(wrist,new Vector3(.085f,.22f,.68f),now.SnapHand);
                Chain(i+3,shoulder,wrist,elbow,
                    new Vector3(.052f*s,-.34f,0),.293f);
                if(s>0) Pose[i+5].Rotation=Quaternion.Slerp(Pose[i+5].Rotation,
                    Pose[1].Rotation*Turn(-.31f,-2.36f,.38f),Grip*(1-passWeight));
            }
            if(passWeight>0) PassArms(sec);
        }
    }
}
