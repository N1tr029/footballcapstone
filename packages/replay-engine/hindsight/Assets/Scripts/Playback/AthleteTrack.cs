using System.Runtime.CompilerServices;
using UnityEngine;
using V = System.Numerics.Vector3;

namespace Hindsight.Playback
{
    // Convert measured field positions to motion cues once per play. Pressure
    // and gestures are visual estimates, never changes to recorded outcomes.
    internal static class AthleteTrack
    {
        static V Ground(Vector2 xy) => new V(xy.x,0,xy.y);

        public static bool IsLine(string position) => position is "C" or "G" or "T" or "OL"
            or "LT" or "RT" or "LG" or "RG" or "DL" or "DE" or "DT" or "NT";

        // Only one athlete can hold the ball at each sample. Build the same
        // event history for the whole roster even when seeking out of order.
        enum Phase { Exchange, Run, Pass, Loose, Caught, Recovery, Dead }

        readonly struct Grip
        {
            public readonly int Owner;
            public readonly float Strength;
            public Grip(int owner, float strength) { Owner=owner; Strength=strength; }
        }

        static readonly ConditionalWeakTable<PlayTimeline,Grip[]> Grips = new();

        static Grip[] InferGrips(PlayTimeline play)
        {
            var result=new Grip[play.FrameCount];
            int qb=System.Array.FindIndex(play.Players,player=>player.position=="QB" && player.side!="defense");
            int previous=-1, transition=play.SnapIndex, giver=-1;
            bool defense=false;
            var phase=Phase.Exchange;
            for(int f=play.SnapIndex;f<play.FrameCount;f++)
            {
                var frame=play.Play.frames[f];
                switch(frame.@event)
                {
                    case "handoff":
                    case "lateral":
                        giver=previous>=0 ? previous : qb;
                        transition=f;
                        phase=Phase.Run;
                        break;
                    case "run":
                        phase=Phase.Run;
                        break;
                    case "pass_forward":
                    case "pass_shovel":
                    case "pass_tipped":
                    case "pass_arrived":
                    case "dropped_pass":
                        // Proximity is not possession. Even a dropped pass
                        // can be intercepted several samples later.
                        phase=Phase.Pass;
                        break;
                    case "pass_outcome_incomplete":
                        phase=Phase.Dead;
                        break;
                    case "pass_outcome_caught":
                    case "pass_outcome_touchdown":
                    case "pass_outcome_interception":
                        defense=frame.@event=="pass_outcome_interception";
                        phase=play.Play.passResult=="I" ? Phase.Dead : Phase.Caught;
                        transition=f;
                        break;
                    case "fumble":
                        phase=Phase.Loose;
                        break;
                    case "fumble_offense_recovered":
                    case "fumble_defense_recovered":
                        defense=frame.@event=="fumble_defense_recovered";
                        phase=Phase.Recovery;
                        transition=f;
                        break;
                }

                // No pocket on the snap, at release, while loose, or on
                // absent observations. Zero grip at transitions also keeps
                // linear interpolation from inventing an early reception.
                if(f==transition || phase==Phase.Pass || phase==Phase.Loose || phase==Phase.Dead ||
                    frame.ball==null || frame.players==null || frame.players.Length==0)
                {
                    previous=-1;
                    continue;
                }

                var ball=play.BallPosition(f);
                int best=-1;
                float score=1.22f,distance=0;
                for(int p=0;p<play.Players.Length;p++)
                {
                    var player=play.Players[p];
                    if(player.side==(defense ? "offense" : "defense")) continue;
                    if(phase==Phase.Exchange && (player.position=="C" || (qb>=0 && p!=qb))) continue;
                    if(phase==Phase.Run && (p==giver || IsLine(player.position))) continue;

                    // Ignore positions filled by PlayTimeline for a missing track.
                    float d=Vector2.Distance(play.PlayerPosition(p,f),ball);
                    float cost=d-(p==previous ? .24f:0);
                    if(cost>=score || d>=1.22f) continue;
                    bool visible=false;
                    foreach(var sample in frame.players)
                        if(sample.nflId==player.nflId) { visible=true; break; }
                    if(!visible) continue;
                    best=p;
                    distance=d;
                    score=cost;
                }
                if(best<0) { previous=-1; continue; }
                float proximity=Mathf.Clamp01((1.22f-distance)/.57f);
                float blend=Mathf.Clamp01((f-transition)/(.16f*play.FrameRate));
                result[f]=new Grip(best,proximity*blend);
                previous=best;
            }
            return result;
        }

        // Use the established holder before and after a handoff, since both
        // athletes can be within a few inches of the ball at the exchange.
        static int NearbyHolder(Grip[] grips,int frame,int step,float frameRate)
        {
            for(int i=1;i<=Mathf.CeilToInt(.4f*frameRate);i++)
            {
                int index=frame+i*step;
                if(index<0 || index>=grips.Length) break;
                if(grips[index].Strength>.15f) return grips[index].Owner;
            }
            return -1;
        }

        public static AthleteMotion Build(PlayTimeline play,int p)
        {
            var info=play.Players[p];
            var track=new AthleteMotion.Sample[play.FrameCount];
            var pass=play.Throw;
            var grips=Grips.GetValue(play,InferGrips);
            var pressure=V.Zero;
            var velocity=V.Zero;
            float tick=1/play.FrameRate;
            bool line=IsLine(info.position);
            // A depth-chart position is not a snap assignment. Two rostered
            // centers can play on the same line, but only one reaches down.
            bool snapper=info.position=="C" && info.side!="defense" &&
                play.Play.frames[play.SnapIndex].ball!=null;
            if(snapper)
            {
                var spot=play.BallPosition(play.SnapIndex);
                float d=Vector2.Distance(play.PlayerPosition(p,play.SnapIndex),spot);
                snapper=d<1.5f;
                for(int j=0;snapper && j<play.Players.Length;j++)
                {
                    if(play.Players[j].position!="C" || play.Players[j].side=="defense") continue;
                    float other=Vector2.Distance(play.PlayerPosition(j,play.SnapIndex),spot);
                    if(other<d || (other==d && j<p)) snapper=false;
                }
            }
            for(int f=0;f<track.Length;f++)
            {
                V pos=Ground(play.PlayerPosition(p,f));
                V force=V.Zero;
                for(int j=0;j<play.Players.Length;j++)
                {
                    if (play.Players[j].club==info.club) continue;
                    var delta=Ground(play.PlayerPosition(j,f))-pos;
                    float d=delta.Length();
                    if (d<.001f || d>1.04f) continue;
                    force+=delta*(Mathf.Clamp01((1.04f-d)/.39f)/d);
                }
                force/=Mathf.Max(1,force.Length());
                // Damped compression of shoulder pads under opposing contact.
                int steps=Mathf.CeilToInt(tick*90);
                float dt=tick/steps, stiffness=line ? 152 : 210;
                for(int i=0;i<steps;i++)
                {
                    velocity+=((force-pressure)*stiffness-velocity*23)*dt;
                    pressure+=velocity*dt;
                }
                var ball=Ground(play.BallPosition(f));
                float distance=V.Distance(pos,ball);
                float carry=grips[f].Owner==p ? grips[f].Strength : 0;
                float reach=0,release=0;
                if (pass.IsValid)
                {
                    float windup=(pass.Start-f)*tick;
                    if (windup>=0 && windup<.45f && info.position=="QB" && f>play.SnapIndex)
                        release=Mathf.Sin(Mathf.PI*windup/.45f);
                    if (info.position=="QB" && windup<=0 && windup>-.22f && distance<3)
                        reach=1+windup/.22f;
                    float arrival=(pass.End-f)*tick;
                    if (arrival>=-.12f && arrival<.3f &&
                        V.Distance(Ground(play.PlayerPosition(p,pass.End)),Ground(play.BallPosition(pass.End)))<1.5f)
                        reach=Mathf.Clamp01(1-Mathf.Abs(arrival)*4);
                }
                ball.Y=1.2f+ThrowArc.HeightAt(pass,f);
                track[f]=new AthleteMotion.Sample {
                    Center=pos,Heading=play.PlayerOrientation(p,f)*Mathf.Deg2Rad,
                    Pressure=pressure,Ball=ball,Carry=carry,Reach=reach,Release=release,
                    SnapHand=snapper ? Mathf.Clamp01(1-(f-play.SnapIndex)*tick*5) : 0
                };
            }
            for(int f=play.SnapIndex+1;f<track.Length;f++)
            {
                if(play.Play.frames[f].@event!="handoff") continue;
                if(NearbyHolder(grips,f,-1,play.FrameRate)!=p && NearbyHolder(grips,f,1,play.FrameRate)!=p)
                    continue;
                int radius=Mathf.CeilToInt(.22f*play.FrameRate);
                for(int j=Mathf.Clamp(f-radius,play.SnapIndex+1,f);j<=Mathf.Min(track.Length-1,f+radius);j++)
                {
                    if(play.Play.frames[j].ball==null) continue;
                    float distance=Vector2.Distance(play.PlayerPosition(p,j),play.BallPosition(j));
                    float range=Mathf.Clamp01((1.5f-distance)/.65f);
                    float ease=Mathf.Clamp01(1-Mathf.Abs(j-f)*tick/.22f);
                    track[j].Reach=Mathf.Max(track[j].Reach,range*ease);
                }
            }
            return new AthleteMotion(track,play.FrameRate,play.SnapIndex,line,info.jerseyNumber);
        }
    }
}
