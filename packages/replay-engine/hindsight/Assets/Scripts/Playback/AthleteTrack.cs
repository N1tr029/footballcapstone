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
            or "OG" or "OT" or "LT" or "RT" or "LG" or "RG" or "DL" or "DE" or "DT" or "NT";

        // Match the timeline's possession decisions, including multi-event
        // frames, manual corrections and deliberately absent ball samples.
        static int NearbyHolder(PlayTimeline play,int frame,int step)
        {
            for(int i=1;i<=Mathf.CeilToInt(.4f*play.FrameRate);i++)
            {
                int f=frame+i*step;
                if(f<0 || f>=play.FrameCount) break;
                int owner=play.CarrierAt(f);
                if(owner>=0 && play.PlayerObserved(owner,f)) return owner;
            }
            return -1;
        }

        public static AthleteMotion Build(PlayTimeline play,int p,bool lowStance=false,V? build=null)
        {
            var info=play.Players[p];
            var track=new AthleteMotion.Sample[play.FrameCount];
            var pass=play.Throw;
            var pressure=V.Zero;
            var velocity=V.Zero;
            float tick=1/play.FrameRate;
            bool line=lowStance || IsLine(info.position);
            // A depth-chart position is not a snap assignment. Two rostered
            // centers can play on the same line, but only one reaches down.
            bool snapper=play.FilmSnapper<0 && info.position=="C" && info.side!="defense" &&
                play.BallVisible(play.SnapIndex) && play.PlayerObserved(p,play.SnapIndex);
            if(snapper)
            {
                var spot=play.BallPosition(play.SnapIndex);
                float d=Vector2.Distance(play.PlayerPosition(p,play.SnapIndex),spot);
                snapper=d<1.5f;
                for(int j=0;snapper && j<play.Players.Length;j++)
                {
                    if(!play.PlayerObserved(j,play.SnapIndex) || play.Players[j].position!="C" || play.Players[j].side=="defense") continue;
                    float other=Vector2.Distance(play.PlayerPosition(j,play.SnapIndex),spot);
                    if(other<d || (other==d && j<p)) snapper=false;
                }
            }
            snapper |= play.FilmSnapper==p;
            for(int f=0;f<track.Length;f++)
            {
                V pos=Ground(play.PlayerPosition(p,f));
                bool measured=play.PlayerObserved(p,f);
                if(!measured) pressure=velocity=V.Zero;
                V force=V.Zero;
                for(int j=0;j<play.Players.Length;j++)
                {
                    if (!measured || play.Players[j].club==info.club || !play.PlayerObserved(j,f)) continue;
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
                var ball=play.BallVisible(f) ? Ground(play.BallPosition(f)) : pos;
                float distance=V.Distance(pos,ball);
                float carry=play.BallHolderAt(f,3,out float grip)==p ? grip : 0;
                float reach=0,release=0,through=0;
                if (pass.IsValid)
                {
                    float windup=(pass.Start-f)*tick;
                    if (windup>=0 && windup<.45f && p==play.Passer && f>play.SnapIndex)
                        release=Mathf.Sin(Mathf.PI*windup/.45f);
                    if (p==play.Passer && windup<.14f && windup>-.22f && distance<3)
                        through=Mathf.SmoothStep(1f,0f,Mathf.Abs(windup)/(windup>0 ? .14f : .22f));
                    float arrival=(pass.End-f)*tick;
                    if (arrival>=-.30f && arrival<.3f && p==play.Receiver)
                        reach=Mathf.SmoothStep(1,0,Mathf.Abs(arrival)/.30f);
                }
                ball.Y=1.2f+ThrowArc.HeightAt(pass,f);
                if(pass.IsValid && p==play.Receiver) ball.Y+=.5f;
                ball.Y-=play.Contact.JumpHeight(p,f);
                track[f]=new AthleteMotion.Sample {
                    Center=pos,Heading=play.PoseFacing(p,f)*Mathf.Deg2Rad, Unobserved=!measured,
                    Pressure=pressure,Ball=ball,Carry=carry,Reach=reach,Release=release,ThrowThrough=through,
                    ReceivingSnap=info.position=="QB" || p==play.Passer,
                    SnapHand=snapper ? Mathf.Clamp01(1-(f-play.SnapIndex)*tick*5) : 0
                };
            }
            for(int f=play.SnapIndex+1;f<track.Length;f++)
            {
                var sample=play.Play.frames[f];
                if(!ThrowArc.Has(sample,"handoff")) continue;
                if(NearbyHolder(play,f,-1)!=p && NearbyHolder(play,f,1)!=p)
                    continue;
                int radius=Mathf.CeilToInt(.22f*play.FrameRate);
                for(int j=Mathf.Clamp(f-radius,play.SnapIndex+1,f);j<=Mathf.Min(track.Length-1,f+radius);j++)
                {
                    if(!play.BallVisible(j) || !play.PlayerObserved(p,j)) continue;
                    float distance=Vector2.Distance(play.PlayerPosition(p,j),play.BallPosition(j));
                    float range=Mathf.Clamp01((1.5f-distance)/.65f);
                    float ease=Mathf.Clamp01(1-Mathf.Abs(j-f)*tick/.22f);
                    track[j].Reach=Mathf.Max(track[j].Reach,range*ease);
                }
            }
            return new AthleteMotion(track,play.FrameRate,play.SnapIndex,line, (int)(info.nflId % 997),build);
        }
    }
}
