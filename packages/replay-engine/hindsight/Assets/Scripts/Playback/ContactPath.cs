using System;
using System.Collections.Generic;
using V = System.Numerics.Vector2;

namespace Hindsight.Playback
{
    // A replay can be sought in any order. Solve the swept paths once in
    // play time. Offsets belong to the skeleton, never the tracking record.
    internal sealed class ContactPath
    {
        readonly int steps, ticks;
        readonly V[] shift;

        struct Body
        {
            public V Point, Front, Ground;
            public float Mobility, Width;
            public bool Estimated;
        }

        readonly struct Pair
        {
            public readonly int A, B;
            public readonly V Side;
            public readonly float Radius, Share;
            public Pair(int a, int b, Body first, Body second, V side)
            {
                A=a; B=b;
                Side=side;
                // Measured players have precedence. A coasting player may
                // steer around them but can never supply an impulse to them.
                Share=first.Estimated==second.Estimated ?
                    first.Mobility/(first.Mobility+second.Mobility) : first.Estimated ? 1 : 0;
                V normal=Unit(second.Point-first.Point,side);
                Radius=Support(first,normal)+Support(second,normal);
                if(first.Estimated || second.Estimated) Radius+=.085f;
            }
            // Tighter chest-to-chest than shoulder-to-shoulder.
            static float Support(Body body,V normal)
            {
                float dot=V.Dot(body.Front,normal);
                return body.Width*(.411f-.068f*dot*dot);
            }
        }

        static V Unit(V v,V fallback) => v.LengthSquared()>.000001f ? V.Normalize(v) : fallback;

        public ContactPath(PlayTimeline play)
        {
            steps=Math.Max(1,(int)Math.Ceiling(30/play.FrameRate));
            ticks=(play.FrameCount-1)*steps+1;
            int n=play.Players.Length;
            shift=new V[n*ticks];
            if(n==0) return;
            var bodies=new Body[shift.Length];
            var pairs=new List<Pair>();
            for(int p=0;p<n;p++)
            {
                var player=play.Players[p];
                bool line=play.AlignedAtLine(p)||AthleteTrack.IsLine(player.position);
                float width=player.padScale>0 ? Math.Max(.95f,Math.Min(1.24f,player.padScale*(line?1.13f:1.045f)))
                    : line ? 1.105f : 1;
                for(int k=0;k<ticks;k++)
                {
                    float f=(float)k/steps;
                    if(!play.PlayerVisible(p,f)) continue;
                    float angle=play.PoseFacing(p,f)*(float)Math.PI/180;
                    var xy=play.PlayerPosition(p,f);
                    float invMass=line ? .68f : 1;
                    if(p==play.CarrierAt(f) || p==play.FilmSnapper && f<=play.SnapIndex) invMass*=.32f;
                    // The pad line leads the tracked feet, especially as
                    // a rusher lowers his shoulders or a tackler rolls over.
                    float falling=play.Contact.Tackle(p,f,.5f,out float yaw,out float duration,out _);
                    float down=falling>0 ? Math.Min(1,falling/duration) : 0;
                    if(down>0) angle=yaw*(float)Math.PI/180;
                    V front=new V((float)Math.Sin(angle),(float)Math.Cos(angle));
                    float lead=(line ? .14f : .085f)+.16f*down*down*(3-2*down);
                    bodies[p*ticks+k]=new Body{
                        Point=new V(xy.x,xy.y)+front*lead, Front=front, Ground=new V(xy.x,xy.y),
                        Estimated=!play.PlayerObserved(p,f), Mobility=invMass, Width=width
                    };
                }
            }

            // The soles of a bounding box can alternate between the front
            // and rear cleat every exposure. Centre the mass over the stride
            // before planning contact. Symmetric taps preserve constant
            // velocity and can't borrow a position through a tracking gap.
            var balance=play.Play.IsFilm ? new V[shift.Length] : null;
            if(balance!=null)
            {
                int radius=(int)Math.Ceiling(.32f*steps*play.FrameRate);
                for(int i=0;i<bodies.Length;i++)
                {
                    var b=bodies[i];
                    if(b.Width==0) continue;
                    int k=i%ticks;
                    V delta=default;
                    float mass=1;
                    for(int r=1;r<radius && r<=k && k+r<ticks;r++)
                    {
                        var a=bodies[i-r]; var c=bodies[i+r];
                        if(a.Width==0 || c.Width==0 || a.Estimated!=b.Estimated || c.Estimated!=b.Estimated ||
                           !Compatible(a,bodies[i-r+1]) || !Compatible(c,bodies[i+r-1])) break;
                        float u=(float)r/radius;
                        float w=(1-u*u)*(1-u*u);
                        delta+=((a.Ground-b.Ground)+(c.Ground-b.Ground))*w;
                        mass+=2*w;
                    }
                    delta/=mass;
                    if(delta.LengthSquared()<1e-9f) continue;
                    float limit=b.Mobility<.4f ? .14f : .24f;
                    balance[i]=delta/Math.Max(1,delta.Length()/limit);
                    bodies[i].Point+=balance[i];
                }
            }
            // For a crossing choose a side from the closest approach over
            // the entire encounter. Instantaneous normals alone flip 180
            // degrees when two tracked points exchange places between ticks.
            for(int p=1;p<n;p++)
            for(int q=0;q<p;q++)
            {
                int a=p*ticks,b=q*ticks;
                int k=0;
                while(k<ticks)
                {
                    if(!Near(bodies[a+k],bodies[b+k])) { k++; continue; }
                    int start=k, closest=k;
                    float min=float.MaxValue;
                    do
                    {
                        float d=V.DistanceSquared(bodies[a+k].Point,bodies[b+k].Point);
                        if(d<min) { closest=k; min=d; }
                        k++;
                    } while(k<ticks && Near(bodies[a+k],bodies[b+k]));
                    if(min>1.45f) continue;
                    V side=V.Zero;
                    if(min<.56f*.56f)
                    {
                        int reach=(int)Math.Ceiling(.22f*steps*play.FrameRate);
                        V entry=Delta(Math.Max(start,closest-reach));
                        V exit=Delta(Math.Min(k-1,closest+reach));
                        V path=exit-entry;
                        if(path.LengthSquared()>.09f && V.Dot(entry,exit)<0)
                        {
                            side=V.Normalize(new V(-path.Y,path.X));
                            if(V.Dot(side,Delta(closest))<0) side=-side;
                        }
                        else if(min<.04f) side=Unit(entry+exit,V.UnitX);
                    }
                    // A teammate crossing a stationary passer's mark is
                    // predictable several steps ahead. Share the lane
                    // before their centers meet and hold the set through
                    // the crossing instead of recoiling on the overlap tick.
                    if(play.Play.IsFilm && side!=V.Zero && min<.24f*.24f &&
                       play.Players[p].club==play.Players[q].club)
                    {
                        var first=bodies[a+closest]; var second=bodies[b+closest];
                        int carrier=play.CarrierAt((float)closest/steps);
                        if(!first.Estimated && !second.Estimated && (carrier==p || carrier==q))
                        {
                            int row=carrier==p ? a : b;
                            int reach=(int)Math.Ceiling(.42f*steps*play.FrameRate);
                            int lo=Math.Max(start,closest-reach),hi=Math.Min(k-1,closest+reach);
                            float travel=V.Distance(bodies[row+lo].Ground,bodies[row+hi].Ground);
                            if(travel<.65f)
                            {
                                float width=Math.Min(.35f,.5f*(.73f-(float)Math.Sqrt(min)));
                                for(int i=lo;i<=hi;i++)
                                {
                                    if(bodies[a+i].Estimated || bodies[b+i].Estimated) continue;
                                    float x=Math.Abs(i-closest)/(steps*play.FrameRate);
                                    float u=Math.Max(0,Math.Min(1,(.44f-x)/.31f));
                                    V lane=side*(width*u*u*(3-2*u));
                                    shift[a+i]=Bound(shift[a+i]-lane,bodies[a+i]);
                                    shift[b+i]=Bound(shift[b+i]+lane,bodies[b+i]);
                                }
                            }
                        }
                    }
                    for(int i=start;i<k;i++)
                        pairs.Add(new Pair(a+i,b+i,bodies[a+i],bodies[b+i],side));
                }
                V Delta(int t) => bodies[b+t].Point-bodies[a+t].Point;
            }
            if(pairs.Count==0)
            {
                if(balance!=null) shift=balance;
                return;
            }
            // Alternate compliant positional constraints with a temporal
            // bend penalty. This distributes a sidestep across approach,
            // weight transfer and recovery instead of popping on contact.
            var work=new V[shift.Length];
            for(int pass=0;pass<18;pass++)
            {
                if(pass>0)
                {
                    float blend=pass<10 ? .88f : .38f;
                    for(int i=0;i<shift.Length;i++)
                    {
                        var body=bodies[i];
                        if(body.Width==0) continue;
                        int a=i%ticks>0 && Compatible(body,bodies[i-1]) ? i-1 : i;
                        int b=i%ticks<ticks-1 && Compatible(body,bodies[i+1]) ? i+1 : i;
                        work[i]=V.Lerp(shift[i],.5f*(shift[a]+shift[b]),blend);
                    }
                    Array.Copy(work,shift,shift.Length);
                }
                // Leave the last inches of compression to the padded body
                // solver. A sharp normal change must not teleport both boots.
                if(pass>=14) continue;
                foreach(var pair in pairs)
                {
                    int a=pair.A,b=pair.B;
                    var raw=bodies[b].Point-bodies[a].Point;
                    var gap=raw+shift[b]-shift[a];
                    bool crossing=pair.Side!=V.Zero && raw.LengthSquared()<pair.Radius*pair.Radius;
                    if(!crossing && gap.LengthSquared()>=pair.Radius*pair.Radius) continue;
                    var axis=Unit(gap,V.UnitX);
                    if(crossing)
                    {
                        // Steer off the line of travel before the two
                        // centers coincide. Preserve tangential motion.
                        float side=V.Dot(pair.Side,raw);
                        float rise=1-raw.LengthSquared()/(pair.Radius*pair.Radius);
                        axis=Unit(raw+pair.Side*(rise*pair.Radius-Math.Min(0,side)),pair.Side);
                    }
                    float penetration=pair.Radius-V.Dot(gap,axis);
                    if(penetration<=0) continue;
                    V correction=axis*(penetration*(pass<10 ? .74f : .91f));
                    shift[a]=Bound(shift[a]-correction*pair.Share,bodies[a]);
                    shift[b]=Bound(shift[b]+correction*(1-pair.Share),bodies[b]);
                }
            }
            if(balance!=null)
                for(int i=0;i<shift.Length;i++)
                    shift[i]=Bound(shift[i]+balance[i],bodies[i]);
        }

        static bool Near(Body a,Body b) => a.Width>0 && b.Width>0 && V.DistanceSquared(a.Point,b.Point)<2.25f;
        static bool Compatible(Body a,Body b) => b.Width>0 && V.DistanceSquared(a.Point,b.Point)<.64f;
        static V Bound(V delta,Body body)
        {
            float limit=body.Estimated ? .98f : .38f;
            return delta/Math.Max(1,delta.Length()/limit);
        }

        public V At(int p,float frame)
        {
            float sample=Math.Max(0,Math.Min(frame*steps,ticks-1));
            int i=(int)sample;
            return V.Lerp(shift[p*ticks+i],shift[p*ticks+Math.Min(i+1,ticks-1)],sample-i);
        }
    }
}
