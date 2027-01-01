using System;
using System.Numerics;

namespace Hindsight.Playback
{
    // Projection in field space, followed by limb IK in player space.
    // Rebuilt per sample so frame stepping and slow motion are deterministic.
    internal sealed class AthleteContact
    {
        const int Shapes = 5;
        readonly PlayTimeline play;
        readonly AthleteMotion[] players;
        readonly Vector3[] center, footprintCenter, offset, shape;
        readonly Quaternion[] yaw;
        readonly float[] radius, mobility;
        readonly int[] pairs;
        readonly bool[] active, observed, grounded, landingObserved;
        readonly Vector3[] scale;
        int used;

        public AthleteContact(PlayTimeline timeline, AthleteMotion[] motions, Vector3[] builds = null)
        {
            play=timeline;
            players=motions;
            int n=players.Length;
            active=new bool[n];
            observed=new bool[n];
            grounded=new bool[n];
            landingObserved=new bool[n];
            scale=new Vector3[n];
            center=new Vector3[n];
            footprintCenter=new Vector3[n];
            offset=new Vector3[n];
            yaw=new Quaternion[n];
            shape=new Vector3[n*Shapes];
            radius=new float[n*Shapes];
            mobility=new float[n];
            pairs=new int[n*(n-1)];
            for(int p=0;p<n;p++)
            {
                int k=p*Shapes;
                bool heavy=AthleteTrack.IsLine(play.Players[p].position) || play.AlignedAtLine(p);
                scale[p]=builds?[p] ?? (heavy ? AthleteMotion.LineBuild : Vector3.One);
                // Relative effective mass. Linemen resist displacement more.
                mobility[p]=heavy ? .72f:1f;
                float width=.2f+.8f*scale[p].X;
                radius[k]=.184f*width;
                radius[k+1]=.205f*width;
                radius[k+2]=radius[k+3]=.153f*width;
                radius[k+4]=.19f*width;
            }
        }

        Vector3 World(int p,Vector3 local)
        {
            local*=scale[p];
            return center[p]+Vector3.Transform(local,yaw[p]);
        }

        Vector3 Local(int p,Vector3 delta)
        {
            var v=Vector3.Transform(delta,Quaternion.Conjugate(yaw[p]));
            v/=scale[p];
            return v;
        }

        public void Skip(int p) => active[p]=false;
        public void Begin() => used=0;

        public void Sample(float frame)
        {
            Begin();
            for(int p=0;p<players.Length;p++)
            {
                if(!play.PlayerVisible(p,frame)) { Skip(p); continue; }
                var xy=play.PlayerPosition(p,frame);
                players[p].Solve(frame);
                SamplePlayer(p,play.PlayerObserved(p,frame),new Vector3(xy.x,0,xy.y),
                    play.PoseFacing(p,frame));
            }
        }

        // All visible bodies need space. Only measured opponents can brace
        // against each other or displace a measured player.
        public void SamplePlayer(int p,bool measured,Vector3 position,float degrees)
        {
            active[p]=true;
            observed[p]=measured;
            center[p]=position;
            yaw[p]=Quaternion.CreateFromAxisAngle(Vector3.UnitY,degrees*((float)Math.PI/180));
            offset[p]=Vector3.Zero;
            var pose=players[p].Pose;
            float frame=players[p].SampleFrame;
            grounded[p]=play.Contact.Grounded(p,frame);
            landingObserved[p]=grounded[p] ? play.PlayerObserved(p,play.Contact.FinishIndex) : measured;
            float footprint=play.Contact.Footprint(p,frame);
            footprintCenter[p]=position;
            var path=play.BodyOffset(p,footprint);
            if(footprint!=frame)
            {
                var spot=play.PlayerPosition(p,footprint);
                footprintCenter[p]=new Vector3(spot.x,position.Y,spot.y);
                path+=new Vector2(spot.x-position.X,spot.y-position.Z);
            }
            if(path.X!=0 || path.Y!=0)
            {
                var step=Local(p,new Vector3(path.X,0,path.Y));
                for(int i=0;i<pose.Length;i++) pose[i].Point+=step;
            }
            int k=p*Shapes;
            shape[k]=World(p,pose[2].At(new Vector3(0,.175f,.055f)));
            shape[k+1]=World(p,pose[1].At(Vector3.UnitY*.396f));
            shape[k+2]=World(p,pose[6].Point);
            shape[k+3]=World(p,pose[12].Point);
            shape[k+4]=World(p,pose[0].Point);
            for(int j=0;j<p;j++)
            {
                if(!active[j] || Vector3.DistanceSquared(footprintCenter[p],footprintCenter[j])>4.84f) continue;
                pairs[used++]=p;
                pairs[used++]=j;
            }
        }

        // A fixed tracked root and a bounded, mobile upper body. Project the
        // deepest penetration per pair, with extra passes for crowded lines.
        float Overlap(int a,int b,out Vector3 normal)
        {
            Vector3 baseline=shape[b*Shapes+4]-shape[a*Shapes+4];
            baseline.Y=0;
            float len=baseline.Length();
            baseline=len>.001f ? baseline/len : Vector3.UnitX;
            normal=baseline;
            float depth=0;
            for(int i=a*Shapes;i<(a+1)*Shapes;i++)
            for(int j=b*Shapes;j<(b+1)*Shapes;j++)
            {
                Vector3 delta=shape[j]+offset[b]-shape[i]-offset[a];
                float r=radius[i]+radius[j];
                if(delta.LengthSquared()>=r*r) continue;
                float horizontal=(float)Math.Sqrt(Math.Max(0,r*r-delta.Y*delta.Y));
                delta.Y=0;
                // Do not push crossed helmets further through one another.
                var axis=delta+baseline*(.11f+Math.Max(0,-Vector3.Dot(delta,baseline)));
                axis=Vector3.Normalize(axis);
                float along=Vector3.Dot(delta,axis);
                float d=(float)Math.Sqrt(Math.Max(0,horizontal*horizontal-delta.LengthSquared()+along*along))-along;
                if(d>depth) {depth=d; normal=axis;}
            }
            return depth;
        }

        public float TotalOverlap()
        {
            float total=0;
            for(int i=0;i<used;i+=2) total+=Overlap(pairs[i],pairs[i+1],out _);
            return total;
        }

        Vector3 Limit(int p,Vector3 value)
        {
            // If separation would overextend a planted leg, sink the pelvis
            // rather than dragging the shoe across the turf.
            value.Y=0;
            float limit=players[p].Falling ? (landingObserved[p] ? .34f : .58f) : .235f;
            value/=Math.Max(1,value.Length()/limit);
            if(players[p].Falling) return value;
            var local=Local(p,value);
            var pose=players[p].Pose;
            for(int i=3;i<=9;i+=6)
            {
                if(pose[i+2].Point.Y>.11f) continue;
                var leg=pose[i].Point+local-pose[i+2].Point;
                float y=(float)Math.Sqrt(Math.Max(0,.9178f*.9178f-leg.X*leg.X-leg.Z*leg.Z));
                value.Y=Math.Max(-.095f,Math.Min(value.Y,y-leg.Y));
            }
            return value;
        }

        // Push the free forearm out of a nearby solid pad, including
        // between the elbow and wrist. Keep the elbow on its natural side
        // of the rib cage. Never turn a guessed opponent into a hand target.
        void ClearArm(int p,int other,int i)
        {
            if(!players[p].CanParry || (observed[p] && !observed[other])) return;
            var arm=players[p].Pose;
            Vector3 shoulder=World(p,arm[i].Point);
            Vector3 elbow=World(p,arm[i+1].Point);
            Vector3 wrist=World(p,arm[i+2].Point);
            Vector3 span=wrist-elbow;
            float length=Math.Max(.001f,span.LengthSquared());
            var elbowShift=Vector3.Zero;
            var handShift=Vector3.Zero;
            for(int j=other*Shapes;j<(other+1)*Shapes;j++)
            {
                var c=shape[j]+offset[other];
                float u=Math.Max(0,Math.Min(1,Vector3.Dot(c-elbow,span)/length));
                var point=elbow+span*u;
                float r=radius[j]+.091f;
                Vector3 delta=point-c;
                if(delta.LengthSquared()>=r*r) continue;
                // A wrist past the far side of a pad retracts toward its
                // own shoulder instead of popping out through the back.
                var back=shoulder-c;
                back/=Math.Max(.001f,back.Length());
                float along=Vector3.Dot(delta,back);
                var dir=delta+back*(.055f-Math.Min(0,along));
                dir/=Math.Max(.001f,dir.Length());
                float depth=r-Vector3.Dot(delta,dir);
                Vector3 response=dir*depth;
                var a=response*(1-.65f*u);
                var b=response*(.36f+.64f*u);
                if(a.LengthSquared()>elbowShift.LengthSquared()) elbowShift=a;
                if(b.LengthSquared()>handShift.LengthSquared()) handShift=b;
            }
            if(handShift.LengthSquared()+elbowShift.LengthSquared()<.000001f) return;
            handShift/=Math.Max(1,handShift.Length()/.117f);
            elbowShift/=Math.Max(1,elbowShift.Length()/.065f);
            players[p].Parry(i,Local(p,handShift),Local(p,elbowShift));
        }

        // The feet remain in tracked field space. Bring the defender's
        // pads into contact first, then solve the arms against the actual
        // displaced runner after the crowd pass. Never stretch a limb to
        // make up for an impossible gap.
        void Connect(int defender,bool hands)
        {
            var eventPlan=play.Contact;
            int runner=eventPlan.Runner;
            if(runner<0 || defender<0 || !active[runner] || !active[defender]) return;
            float weight=eventPlan.Connection(defender,players[defender].SampleFrame,hands);
            if(weight<=0) return;
            bool low=eventPlan.Kind==ReplayContact.FinishKind.Chase || eventPlan.Joins(defender);
            float level=low ? .17f : .74f;
            int r=runner*Shapes,d=defender*Shapes;
            var point=Vector3.Lerp(shape[r+4],shape[r+1],level)+offset[runner];
            if(!hands)
            {
                var pull=point-shape[d+1];
                pull.Y=0;
                float gap=pull.Length();
                if(gap<.49f) return;
                float drive=Math.Min(gap-.49f,players[defender].Falling ? .33f : .18f);
                offset[defender]=Limit(defender,pull*(drive*weight/gap));
                return;
            }
            var target=Local(defender,point-center[defender]);
            for(int s=-1;s<=1;s+=2)
            {
                // Opposite sides of the waist, with palms staggered so the
                // forearms close around the torso rather than its center.
                var shoulder=players[defender].Pose[s<0 ? 6 : 12].Point;
                var near=shoulder-target;
                near/=Math.Max(.1f,near.Length());
                var palm=target+new Vector3(s*.19f,.048f*s,0)+near*.108f;
                players[defender].WrapArm(s,palm,weight);
            }
        }

        void TacklePair(bool hands)
        {
            Connect(play.Contact.Lead,hands);
            Connect(play.Contact.Support,hands);
            Connect(play.Contact.Third,hands);
        }

        public void Resolve()
        {
            TacklePair(false);
            for(int pass=0;pass<4;pass++)
            {
                for(int i=0;i<used;i+=2)
                {
                    int a=pairs[i],b=pairs[i+1];
                    float d=Overlap(a,b,out var axis);
                    if(d<.0005f) continue;
                    // A glimpse of the downed runner cannot abruptly shift
                    // the collision response to the other player.
                    bool pinned=grounded[a] && grounded[b];
                    bool seenA=pinned ? landingObserved[a] : observed[a];
                    bool seenB=pinned ? landingObserved[b] : observed[b];
                    float ma=seenA && !seenB ? 0 : mobility[a];
                    float mb=seenB && !seenA ? 0 : mobility[b];
                    Vector3 push=axis*(.96f*d/(ma+mb));
                    if(ma>0) offset[a]=Limit(a,offset[a]-push*ma);
                    if(mb>0) offset[b]=Limit(b,offset[b]+push*mb);
                }
            }
            for(int p=0;p<players.Length;p++)
            {
                if (!active[p]) continue;
                float strongest=0;
                Vector3 target=Vector3.Zero;
                int partner=players[p].PressPartner;
                for(int i=0;i<used;i+=2)
                {
                    int j=pairs[i]==p ? pairs[i+1] : pairs[i+1]==p ? pairs[i] : -1;
                    if(j<0 || !observed[p] || !observed[j] || play.Players[j].club==play.Players[p].club) continue;
                    if(partner>=0 && j!=partner) continue;
                    var delta=shape[j*Shapes+1]+offset[j]-shape[p*Shapes+1]-offset[p];
                    var front=Local(p,delta);
                    float distance=delta.Length();
                    if(distance<.001f || distance>1.23f || front.Z<=0) continue;
                    float pressure=Math.Min(1,(1.01f-distance)/.32f);
                    if(j==partner) pressure=Math.Max(pressure,players[p].CurrentMove.Press);
                    float weight=pressure*Math.Min(1,front.Z/distance*1.6f);
                    if(weight<=strongest) continue;
                    weight*=play.Contact.ContactWindow(p,j,players[p].SampleFrame);
                    if(weight<=strongest) continue;
                    strongest=weight;
                    var surface=shape[j*Shapes+1]+offset[j]-delta*((radius[j*Shapes+1]+.095f)/distance);
                    target=Local(p,surface-center[p]);
                }
                players[p].Brace(Local(p,offset[p]),target,strongest,play.Players[p].side=="offense");
            }
            for(int pass=0;pass<2;pass++)
                for(int i=0;i<used;i+=2)
                {
                    int a=pairs[i], b=pairs[i+1];
                    ClearArm(a,b,6); ClearArm(a,b,12);
                    ClearArm(b,a,6); ClearArm(b,a,12);
                }
            TacklePair(true);
        }
    }
}
