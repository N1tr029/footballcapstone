using System.Collections.Generic;
using Hindsight.Data;
using UnityEngine;

namespace Hindsight.Playback
{
    /// <summary>
    /// PlayData reorganized for fast sampling: flat per-player arrays indexed by frame,
    /// plus derived info (snap frame, throw window). Frame indices here are 0-based
    /// positions in play.frames, not the 1-based frameId from the data.
    /// NGS plays have every player and the ball on every frame. Video plays don't (off camera,
    /// lost in a pile): PlayerVisible/BallVisible say when there is a sample to show, and
    /// missing replay positions are retained/interpolated and explicitly marked as estimates.
    /// </summary>
    public class PlayTimeline
    {
        public readonly PlayData Play;
        public readonly PlayerInfo[] Players;
        public readonly int FrameCount;
        public readonly float FrameRate;
        public readonly int SnapIndex;
        // A visual cue only. A film carrier placed on the line at a known
        // snap can take the center stance without changing the roster.
        public readonly int FilmSnapper = -1;
        public readonly int FilmSnapReceived = -1;
        // Video exports use frame 1 as a clock origin when the snap is
        // unidentified. Only an event is evidence of a snap on film.
        public bool HasSnap => Play.frames[SnapIndex].frameId == Play.snapFrameId &&
            (!Play.IsFilm || ThrowArc.Has(Play.frames[SnapIndex], "ball_snap"));
        public readonly ThrowArc.Window Throw;
        /// <summary>On an incomplete pass, the frame it arrives (and falls dead), else -1. From then on
        /// the ball stays where it arrived: in the data someone soon picks it up and walks it back,
        /// which would otherwise drag it around the field or put it in a nearby player's hands.</summary>
        public readonly int DeadBallIndex = -1;
        /// <summary>Frame of the tackle or sack event, or -1 (incompletions, touchdowns, out of bounds).</summary>
        public readonly int TackleIndex = -1;
        /// <summary>Player index brought down at TackleIndex (the ball carrier), or -1.</summary>
        public readonly int TackledPlayer = -1;
        readonly float[] travel, cycles, facing;
        readonly Vector2[] strideVelocity;
        public readonly ReplayContact Contact;
        ContactPath spacing;
        // Visual spacing in field yards. Do not add to source coordinates
        // for measurements, field registration, or possession decisions.
        public System.Numerics.Vector2 BodyOffset(int player, float frame) =>
            (spacing ??= new ContactPath(this)).At(player,frame);
        public readonly int Passer = -1;
        public readonly int Receiver = -1;
        public readonly int RecoveryIndex = -1;
        public readonly int FumbleIndex = -1;

        /// <summary>A player this close to the ball (yards) can pick it up as the carrier.</summary>
        const float CarrierRadius = 1.5f;
        /// <summary>The current carrier keeps the ball while within this distance, so the
        /// carrier doesn't flicker between players in a pile or at a handoff.</summary>
        const float KeepRadius = 1f;
        /// <summary>Frames a new carrier must hold the ball before the switch counts.</summary>
        const int CarrierHoldFrames = 3;

        readonly Vector2[] positions;   // [player * FrameCount + frame]
        readonly float[] orientations;  // degrees, 0 = +y, clockwise
        readonly Vector2[] ballPositions;
        readonly bool[] seen;           // [player * FrameCount + frame]: a sample exists
        readonly bool[] observed;
        readonly bool[] ballSeen;
        readonly string[] latestEvent;  // most recent event at or before each frame
        readonly int[] carriers;        // player index holding the ball per frame, -1 if loose
        readonly int[] carrierSince;    // first frame of the run of equal carriers[] containing each frame

        public float LastFrame => FrameCount - 1;
        public float Duration => LastFrame / FrameRate;
        public int ComparisonStartIndex
        {
            get
            {
                int first = Play.simulationStartFrameId > 0
                    ? System.Array.FindIndex(Play.frames, f => f.frameId >= Play.simulationStartFrameId) : -1;
                return first >= 0 ? Mathf.Max(0, first - 1) : Throw.IsValid ? Throw.Start : 0;
            }
        }

        public PlayTimeline(PlayData play)
        {
            Play = play;
            Players = play.players ?? new PlayerInfo[0];
            FrameCount = play.frames.Length;
            FrameRate = play.frameRate > 0 ? play.frameRate : 10;

            int playerCount = Players.Length;
            positions = new Vector2[playerCount * FrameCount];
            orientations = new float[playerCount * FrameCount];
            ballPositions = new Vector2[FrameCount];
            ballSeen = new bool[FrameCount];
            latestEvent = new string[FrameCount];

            var slot = new Dictionary<long, int>(playerCount);
            for (int p = 0; p < playerCount; p++)
                slot[Players[p].nflId] = p;

            seen = new bool[playerCount * FrameCount];
            observed = new bool[playerCount * FrameCount];
            var velocityHeading = new bool[observed.Length];
            var explicitCarrier = new long[FrameCount];
            bool anyExplicitCarrier = false;
            string lastEvent = null;
            SnapIndex = 0;

            for (int f = 0; f < FrameCount; f++)
            {
                FrameData frame = play.frames[f];
                if (!string.IsNullOrEmpty(frame.@event)) lastEvent = frame.@event;
                else if (frame.events?.Length > 0) lastEvent = frame.events[0];
                if (ThrowArc.Has(frame, "fumble") && FumbleIndex < 0) FumbleIndex = f;
                if (FumbleIndex >= 0 && RecoveryIndex < 0 && ThrowArc.HasAny(frame, Recoveries)) RecoveryIndex = f;
                latestEvent[f] = lastEvent;
                if (frame.frameId == play.snapFrameId) SnapIndex = f;

                // Missing video balls deserialize at the origin, or the opposite
                // corner after source orientation was restored on mirrored film.
                bool hasBall = frame.ball != null &&
                    (!string.IsNullOrEmpty(frame.ball.dataOrigin) || frame.ball.carrierNflId != 0 ||
                    ((frame.ball.x != 0f || frame.ball.y != 0f) &&
                     !(play.provenance?.mirrored == true && frame.ball.x == 120f && frame.ball.y == 160f / 3f)));
                ballSeen[f] = hasBall;
                ballPositions[f] = hasBall
                    ? new Vector2(frame.ball.x, frame.ball.y)
                    : (f > 0 ? ballPositions[f - 1] : Vector2.zero);
                if (hasBall && frame.ball.carrierNflId != 0)
                {
                    explicitCarrier[f] = frame.ball.carrierNflId;
                    anyExplicitCarrier = true;
                }

                if (frame.players == null) continue;
                foreach (PlayerState s in frame.players)
                {
                    if (!slot.TryGetValue(s.nflId, out int p)) continue;
                    int k = p * FrameCount + f;
                    positions[k] = new Vector2(s.x, s.y);
                    orientations[k] = s.o;
                    seen[k] = true;
                    observed[k] = s.PositionObserved;
                    velocityHeading[k] = play.IsFilm && s.oSource is "from_velocity" or "from_dir" or "assumed";
                }
            }

            if(play.IsFilm && !play.simulated && FrameCount>0)
                BridgeBadExits(explicitCarrier);
            FillGaps();
            if (play.IsFilm && FrameCount>0 && HasSnap && ballSeen[SnapIndex] &&
                slot.TryGetValue(explicitCarrier[SnapIndex], out int center) &&
                explicitCarrier[SnapIndex]!=0 && Players[center].side=="offense" &&
                Players[center].position!="QB" && PlayerObserved(center,SnapIndex))
            {
                var xy=positions[center*FrameCount+SnapIndex];
                float behind=(play.lineOfScrimmage-xy.x)*play.DisplayAttackSign;
                if (behind>=-.55f && behind<=1.45f && Vector2.Distance(xy,ballPositions[SnapIndex])<1.1f)
                    FilmSnapper=center;
            }
            if(FilmSnapper>=0 && !play.simulated)
                FilmSnapReceived=ResolveSnap(explicitCarrier,slot);
            travel = new float[playerCount * FrameCount];
            cycles = new float[travel.Length];
            strideVelocity = new Vector2[travel.Length];
            facing = (float[])orientations.Clone();
            BuildStride(velocityHeading);
            for (int p = 0; p < playerCount; p++)
                for (int f = 1; f < FrameCount; f++)
                {
                    int k = p * FrameCount + f;
                    float step = seen[k - 1] && seen[k] ? Vector2.Distance(positions[k - 1], positions[k]) : 0f;
                    travel[k] = travel[k - 1] + step;
                    // A change of direction is taken with shorter steps. Keep the
                    // cadence continuous by integrating cycles only once on load.
                    float turn = 0f;
                    if (f > 1 && step > .01f && observed[k - 2] && observed[k - 1] && observed[k])
                    {
                        Vector2 previous = positions[k - 1] - positions[k - 2];
                        Vector2 next = positions[k] - positions[k - 1];
                        if (previous.sqrMagnitude > .0001f)
                            turn = Mathf.Clamp01((1f - Vector2.Dot(previous.normalized, next.normalized)) * 3f);
                    }
                    // Camera jitter can add spurious mileage while the body is
                    // stationary. Use the local velocity for filmed strides only.
                    float stride = step;
                    if (play.IsFilm && step > 0f)
                    {
                        float pace = (strideVelocity[k - 1].magnitude + strideVelocity[k].magnitude) * .5f;
                        stride = Mathf.Min(step * 1.35f, pace / FrameRate);
                    }
                    cycles[k] = cycles[k - 1] + PlayerView.StrideCycles(stride, stride * FrameRate, turn);
                }
            FillBallGaps();
            Throw = ThrowArc.FindWindow(play.frames, ballPositions, FrameRate);
            if (Throw.IsValid && (play.passResult == "I" || EventIndex("pass_outcome_incomplete", Throw.End) >= 0))
                DeadBallIndex = Throw.End;

            int catcher = -1, catchFrame = -1;
            bool interception = Throw.IsValid && (play.passResult == "IN" ||
                EventIndex("pass_outcome_interception", Throw.Start) >= 0);
            if (!anyExplicitCarrier && Throw.IsValid && DeadBallIndex < 0 &&
                (play.passResult == "C" || interception || EventIndex("pass_outcome_caught", Throw.Start) >= 0 ||
                 EventIndex("pass_outcome_touchdown", Throw.Start) >= 0))
            {
                (catcher, catchFrame) = FindCatch(interception);
                if (catcher >= 0 && catchFrame > Throw.End)
                    Throw = ThrowArc.Flight(Throw.Start, catchFrame, FrameRate, Throw.Tip);
            }

            carriers = anyExplicitCarrier ? CarriersFromData(explicitCarrier, slot) : FindCarriers();
            if (!anyExplicitCarrier)
            {
                if (catcher >= 0) KeepCarrier(catcher, catchFrame);
                if (!play.IsFilm) ResolveExchanges();
            }
            for (int f = 0; f < FrameCount; f++)
            {
                if (f < SnapIndex || !ballSeen[f] || InThrow(f) || IsBallDead(f) || IsLoose(f))
                    carriers[f] = -1;
            }
            if (Throw.IsValid)
            {
                Passer = carriers[Throw.Start];
                if (catcher >= 0 || anyExplicitCarrier) Receiver = carriers[Throw.End];
            }
            if (play.IsFilm && FrameCount>0) SetFilmFacing(velocityHeading);

            carrierSince = new int[FrameCount];
            for (int f = 0; f < FrameCount; f++)
                carrierSince[f] = f > 0 && carriers[f] == carriers[f - 1] ? carrierSince[f - 1] : f;
            (TackleIndex, TackledPlayer) = FindTackle();
            Contact = new ReplayContact(this);
        }

        // The outer carrier may be a prediction filled all the way back to
        // the snap. A contiguous transfer in the source takes precedence.
        // Require the same receiver on both sides of the evidence check.
        int ResolveSnap(long[] owners,Dictionary<long,int> slot)
        {
            int start=SnapIndex;
            if(start+2>=FrameCount || Play.frames[start].ball?.observation?.carrierNflId!=owners[start])
                return -1;
            long qb=owners[start+1];
            if(qb==0 || qb==owners[start] || !slot.TryGetValue(qb,out int q) ||
               Players[q].side!="offense") return -1;
            for(int f=start+1;f<FrameCount && f-start<=.7f*FrameRate;f++)
            {
                var ball=Play.frames[f].ball;
                var raw=ball?.observation;
                if(raw==null || owners[f]!=qb || ball.dataOrigin!="carrier") break;
                if(raw.carrierNflId==qb && raw.dataOrigin=="carrier")
                {
                    if(f==start+1 || !PlayerObserved(q,f)) break;
                    var end=ballPositions[f];
                    float span=Vector2.Distance(end,ballPositions[start]);
                    if(span<2 || span>9 || span*FrameRate/(f-start)>24 ||
                       Vector2.Distance(end,new Vector2(raw.x,raw.y))>1.1f) break;
                    for(int k=start+1;k<f;k++)
                    {
                        var point=Play.frames[k].ball.observation;
                        var expected=Vector2.Lerp(ballPositions[start],end,(float)(k-start)/(f-start));
                        if(!(Vector2.Distance(expected,new Vector2(point.x,point.y))<.75f)) return -1;
                    }
                    for(int k=start+1;k<f;k++)
                    {
                        var point=Play.frames[k].ball.observation;
                        ballPositions[k]=new Vector2(point.x,point.y);
                        owners[k]=0;
                    }
                    return f;
                }
                if(raw.dataOrigin!="interpolated" || raw.carrierNflId!=0) break;
            }
            return -1;
        }

        // An ID can briefly jump onto a teammate immediately before a long
        // occlusion. A filter spreads the error into adjacent estimates.
        // Require a physically impossible raw step, stable samples on each
        // side and a nearby return. Keep the DTO and stored evidence intact.
        void BridgeBadExits(long[] owners)
        {
            for(int p=0;p<Players.Length;p++)
            {
                int row=p*FrameCount;
                long id=Players[p].nflId;
                bool Read(int f,out Vector2 xy)
                {
                    xy=default;
                    if(!observed[row+f] || owners[f]==id) return false;
                    foreach(var state in Play.frames[f].players)
                    {
                        if(state.nflId!=id || state.trackingStatus!="tracked" || state.observation?.nflId!=id) continue;
                        xy=new Vector2(state.observation.x,state.observation.y);
                        return xy.x>=0 && xy.x<=120 && xy.y>=0 && xy.y<=54;
                    }
                    return false;
                }
                for(int f=SnapIndex+3;f+2<FrameCount;f++)
                {
                    if(!observed[row+f] || observed[row+f+1] || !seen[row+f+1] ||
                       !Read(f,out var bad) || !Read(f-1,out var left) || !Read(f-2,out var before)) continue;
                    float jump=Vector2.Distance(left,bad);
                    // If upstream smoothing already absorbed the bad sample,
                    // leave that path alone. Only intervene when the replay
                    // still bursts into a sprint from a much slower approach.
                    float shown=Vector2.Distance(positions[row+f],positions[row+f-1])*FrameRate;
                    if(jump<1.25f || jump*FrameRate<18 || shown<9 ||
                       Vector2.Distance(before,left)*FrameRate>6) continue;
                    int end=f+1;
                    while(end<FrameCount && !observed[row+end] && seen[row+end] && owners[end]!=id) end++;
                    if(end+1>=FrameCount || end-f<.45f*FrameRate || end-f>2.15f*FrameRate ||
                       !Read(end,out var right) || !Read(end+1,out var next) ||
                       Vector2.Distance(right,next)*FrameRate>8 ||
                       Vector2.Distance(left,right)*FrameRate>6*(end-f+1)) continue;
                    // Roll back the two contaminated smoothing taps to
                    // their actual sightings. Only the gap is interpolated.
                    positions[row+f-2]=before;
                    positions[row+f-1]=left;
                    observed[row+f]=false;
                    for(int k=f;k<end;k++)
                        positions[row+k]=Vector2.Lerp(left,positions[row+end],(float)(k-f+1)/(end-f+1));
                }
            }
        }

        internal bool AlignedAtLine(int p)
        {
            if(!Play.IsFilm || !HasSnap || !ballSeen[SnapIndex] || p==Passer ||
               !observed[p*FrameCount+SnapIndex]) return false;
            var offset=positions[p*FrameCount+SnapIndex]-ballPositions[SnapIndex];
            return Mathf.Abs(offset.x)<=1.85f && Mathf.Abs(offset.y)<=5.1f;
        }

        // Pocket depth can increase while two opponents still face each
        // other. Read the approach from the field, independently of the
        // animation's later decision to actually make contact.
        float FrontFacing(int p,int f,float attack,float travel,bool line,bool defense)
        {
            int k=p*FrameCount+f;
            var velocity=strideVelocity[k];
            float speed=velocity.magnitude;
            if(speed>=6.7f || p==carriers[f] || p==Receiver) return travel;
            float sign=defense ? -Play.DisplayAttackSign : Play.DisplayAttackSign;
            float square=defense ? -attack : attack;
            float seconds=(f-SnapIndex)/FrameRate;
            if(line)
            {
                float best=2.84f, angle=square;
                Vector2 opponents=Vector2.zero;
                for(int q=0;q<Players.Length;q++)
                {
                    int j=q*FrameCount+f;
                    if(!observed[j] || Players[p].club==Players[q].club || carriers[f]==q) continue;
                    var delta=positions[j]-positions[k];
                    if(delta.x*sign<.08f || delta.sqrMagnitude>=2.84f*2.84f) continue;
                    float d=delta.magnitude;
                    best=Mathf.Min(best,d);
                    opponents+=delta.normalized*(2.84f-d)*(2.84f-d)*Mathf.Clamp01(delta.x*sign/.48f);
                }
                if(opponents.sqrMagnitude>.001f)
                {
                    float bearing=Mathf.Atan2(opponents.x,opponents.y)*Mathf.Rad2Deg;
                    angle=square+Mathf.Clamp(Mathf.DeltaAngle(square,bearing),-59f,59f);
                }
                float set=1-Mathf.SmoothStep(0,1,(seconds-.72f)/.58f);
                float engage=Mathf.SmoothStep(0,1,(2.84f-best)/1.42f);
                if(Throw.IsValid && f<Throw.Start && !defense)
                    set=Mathf.Max(set,1-Mathf.SmoothStep(0,1,(velocity.x*sign-.65f)/1.85f));
                float weight=Mathf.Max(set,engage)*(1-Mathf.SmoothStep(0,1,(speed-3.9f)/2.8f));
                return Mathf.LerpAngle(travel,Mathf.LerpAngle(square,angle,engage),weight);
            }
            // A defender reading the backfield pedals or shuffles. Open
            // the hips into pursuit when he accelerates or the pass leaves.
            if(!defense || !ballSeen[f] || !ballSeen[SnapIndex]) return travel;
            Vector2 look=ballPositions[f]-positions[k];
            if(look.x*sign<=.3f) return travel;
            float open=Mathf.SmoothStep(0,1,(speed-3.15f)/2.35f);
            float until=Throw.IsValid ? Throw.Start : SnapIndex+1.65f*FrameRate;
            open=Mathf.Max(open,Mathf.SmoothStep(0,1,(f-until)/(.42f*FrameRate)));
            float read=Mathf.Atan2(look.x,look.y)*Mathf.Rad2Deg;
            return Mathf.LerpAngle(travel,square+Mathf.Clamp(Mathf.DeltaAngle(square,read),-38,38),1-open);
        }

        // Velocity is not a body measurement. A QB drops back, hitches and
        // steps across the pocket while watching the field. Aim the delivery
        // down the initial pass segment, before a possible tip.
        void SetFilmFacing(bool[] derived)
        {
            float upfield=Play.DisplayAttackSign*90f, aim=upfield;
            if(Passer>=0 && Throw.IsValid)
            {
                int end=Throw.Tip>Throw.Start ? Mathf.Min(Throw.Tip,Throw.End) : Throw.End;
                Vector2 flight=ballPositions[end]-ballPositions[Throw.Start];
                if(flight.sqrMagnitude>.25f) aim=Mathf.Atan2(flight.x,flight.y)*Mathf.Rad2Deg;
            }
            for(int p=0;p<Players.Length;p++)
            {
                int row=p*FrameCount;
                bool line=AlignedAtLine(p) || AthleteTrack.IsLine(Players[p].position);
                bool defense=Players[p].side=="defense";
                for(int f=0;f<FrameCount;f++)
                {
                    int k=row+f;
                    if(!seen[k] || !derived[k]) continue;
                    float desired=facing[k];
                    if(p==Passer && Throw.IsValid && f>=SnapIndex)
                    {
                        float sec=(f-Throw.Start)/FrameRate;
                        float turn=Mathf.SmoothStep(0,1,(sec+1.22f)/.72f);
                        float exit=Mathf.SmoothStep(0,1,(sec-.22f)/.44f);
                        float scramble=Mathf.InverseLerp(3.4f,6.5f,strideVelocity[k].magnitude);
                        float aimWeight=(1f-exit)*(1f-scramble*(1f-turn));
                        desired=Mathf.LerpAngle(desired,Mathf.LerpAngle(upfield,aim,turn),aimWeight);
                    }
                    else if(HasSnap && f>SnapIndex)
                    {
                        if(!observed[k] && seen[k-1]) desired=facing[k-1];
                        else if(observed[k] && (line || defense))
                            desired=FrontFacing(p,f,upfield,desired,line,defense);
                        else if(observed[k] && observed[k-1])
                        {
                            // Route runners can plant and turn quickly. A
                            // low-speed reversal from a box wobble is weak
                            // evidence for opening all the way to the sideline.
                            float turn=Mathf.SmoothStep(.16f,1,Mathf.InverseLerp(.8f,3.6f,strideVelocity[k].magnitude));
                            desired=Mathf.LerpAngle(facing[k-1],desired,turn);
                        }
                    }
                    float rate=365;
                    if(f>SnapIndex && p!=Passer && HasSnap)
                        rate=Mathf.Lerp(line ? 126f : defense ? 166f : 204f,335f,Mathf.InverseLerp(3.8f,7f,strideVelocity[k].magnitude));
                    // Never snap through 180 degrees on the first estimated
                    // or reacquired tick. A missing player still breaks a run.
                    facing[k]=f>0 && seen[k-1] && derived[k-1]
                        ? Mathf.MoveTowardsAngle(facing[k-1],desired,rate/FrameRate) : desired;
                }
                // A short symmetric filter suppresses a single bad velocity
                // reading or a tie between two closing defenders. Do not
                // smooth across a gap, an actual heading or the release.
                if(p!=Passer && HasSnap)
                    SmoothBodyTurns(row,derived,line || defense ? .32f : .21f);
                // Remove single-tick reversals before interpolating yaw.
                // Leave actual orientation readings and the source intact.
                float previous=facing[row];
                for(int f=1;f<FrameCount-1;f++)
                {
                    int k=row+f;
                    float here=facing[k];
                    if(derived[k-1] && derived[k] && derived[k+1] && seen[k-1] && seen[k] && seen[k+1])
                        facing[k]+= .25f*(Mathf.DeltaAngle(here,previous)+Mathf.DeltaAngle(here,facing[k+1]));
                    previous=here;
                }
            }
        }

        void SmoothBodyTurns(int row,bool[] derived,float seconds)
        {
            int radius=Mathf.CeilToInt(seconds*FrameRate);
            var filtered=new float[FrameCount];
            for(int f=SnapIndex+1;f<FrameCount;f++)
            {
                int k=row+f;
                float sum=0, mass=1;
                if(seen[k] && derived[k])
                    for(int dir=-1;dir<=1;dir+=2)
                    for(int n=1;n<=radius;n++)
                    {
                        int i=f+dir*n;
                        if(i<SnapIndex || i>=FrameCount || !seen[row+i] || !derived[row+i]) break;
                        float w=1-(float)n/(radius+1);
                        mass+=w;
                        sum+=w*Mathf.DeltaAngle(facing[k],facing[row+i]);
                    }
                filtered[f]=facing[k]+sum/mass;
            }
            for(int f=SnapIndex+1;f<FrameCount;f++) facing[row+f]=filtered[f];
        }

        int EventIndex(string name, int from)
        {
            for (int f = from; f < FrameCount; f++)
                if (ThrowArc.Has(Play.frames[f], name)) return f;
            return -1;
        }

        public bool IsLoose(float frame) => FumbleIndex >= 0 && frame >= FumbleIndex &&
            (RecoveryIndex < 0 || frame < RecoveryIndex);

        static readonly string[] Recoveries = { "fumble_offense_recovered", "fumble_defense_recovered" };
        static readonly string[] CatchEvents = { "pass_outcome_caught", "pass_outcome_interception", "pass_outcome_touchdown" };
        static readonly string[] Exchanges = { "fumble", "lateral", "handoff", "pass_forward", "pass_shovel" };
        /// <summary>A catch further than this from the ball at its closest isn't trusted.</summary>
        const float CatchRadius = 3f;

        /// <summary>The eligible player who comes closest to the ball between the arrival and a few
        /// frames after the catch event, and the first frame the ball is within CarrierRadius of
        /// them (when it lands in their hands; on BUF @ LA 0-3 frames after pass_arrived). (-1, -1)
        /// if nobody gets within CatchRadius.</summary>
        (int player, int frame) FindCatch(bool interception)
        {
            int outcome = -1;
            for (int f = Throw.Start; f < FrameCount && outcome < 0; f++)
                if (ThrowArc.HasAny(Play.frames[f], CatchEvents)) outcome = f;
            int last = Mathf.Min(FrameCount - 1, (outcome >= 0 ? outcome : Throw.End + 4) + 2);

            int best = -1, bestFrame = -1;
            float bestDistance = CatchRadius;
            for (int f = Throw.End; f <= last; f++)
            for (int p = 0; p < Players.Length; p++)
            {
                if (Players[p].side != (interception ? "defense" : "offense") || !observed[p * FrameCount + f] || !ballSeen[f]) continue;
                float d = Vector2.Distance(positions[p * FrameCount + f], ballPositions[f]);
                if (d < bestDistance) { bestDistance = d; best = p; bestFrame = f; }
            }
            if (best < 0) return (-1, -1);
            for (int f = Throw.End; f < bestFrame; f++)
                if (ballSeen[f] && observed[best * FrameCount + f] &&
                    Vector2.Distance(positions[best * FrameCount + f], ballPositions[f]) <= CarrierRadius)
                    return (best, f);
            return (best, bestFrame);
        }

        // Confirm who received a snap or handoff across several samples, then retain
        // possession through a pile. The tracked ball can drift onto a nearby lineman.
        void ResolveExchanges()
        {
            int handoff = EventIndex("handoff", SnapIndex);
            if (handoff >= 0)
            {
                int runner = Recipient(handoff, "offense", true);
                if (runner >= 0) KeepCarrier(runner, handoff);
            }

            if (RecoveryIndex >= 0)
            {
                string side = ThrowArc.Has(Play.frames[RecoveryIndex], "fumble_defense_recovered") ? "defense" : "offense";
                KeepCarrier(Recipient(RecoveryIndex, side, false), RecoveryIndex);
            }

            int lateral = EventIndex("lateral", SnapIndex);
            if (!Throw.IsValid && handoff < 0 && lateral < 0 && Play.passResult != "S" &&
                Play.passResult != "R" && EventIndex("run", SnapIndex) < 0) return;

            int last = Throw.IsValid ? Throw.Start : FrameCount - 1;
            if (lateral >= 0) last = Mathf.Min(last, lateral - 1);
            if (handoff >= 0) last = Mathf.Min(last, handoff - 1);
            if (FumbleIndex >= 0) last = Mathf.Min(last, FumbleIndex - 1);
            for (int p = 0; p < Players.Length; p++)
            {
                if (Players[p].position != "QB" || Players[p].side != "offense") continue;
                int first = SnapIndex;
                while (first <= last && (!ballSeen[first] || !observed[p * FrameCount + first] ||
                       Vector2.Distance(positions[p * FrameCount + first], ballPositions[first]) > CarrierRadius))
                    first++;
                if (first > last && handoff < 0) continue;
                for (int f = SnapIndex; f <= last; f++)
                    carriers[f] = f >= first && seen[p * FrameCount + f] ? p : -1;
                break;
            }
        }

        int Recipient(int from, string side, bool handoff)
        {
            int end = Mathf.Min(FrameCount, from + Mathf.Max(1, Mathf.RoundToInt(FrameRate * (handoff ? .7f : .3f))));
            int best = -1;
            float closest = CarrierRadius;
            for (int p = 0; p < Players.Length; p++)
            {
                if (Players[p].side != side || (handoff && Players[p].position == "QB")) continue;
                float sum = 0;
                float count = 0;
                for (int f = from; f < end; f++)
                {
                    if (!observed[p * FrameCount + f] || !ballSeen[f]) continue;
                    // A blocker can cross the exchange. Prefer whoever travels with the ball.
                    float weight = handoff ? f - from + 1 : 1;
                    sum += Vector2.Distance(positions[p * FrameCount + f], ballPositions[f]) * weight;
                    count += weight;
                }
                if (count == 0 || sum / count >= closest) continue;
                closest = sum / count;
                best = p;
            }
            return best;
        }

        void KeepCarrier(int player, int from)
        {
            for (int f = from; f < FrameCount; f++)
            {
                if (f > from && ThrowArc.HasAny(Play.frames[f], Exchanges)) break;
                carriers[f] = player >= 0 && seen[player * FrameCount + f] ? player : -1;
            }
        }

        static readonly string[] TackleEvents = { "tackle", "qb_sack" };

        /// <summary>The ball carrier when the play's tackle (or sack) event fires. The ball can be
        /// loose for a frame or two in the pile, so look back briefly for whoever last had it.</summary>
        (int frame, int player) FindTackle()
        {
            for (int f = 0; f < FrameCount; f++)
            {
                if (!ThrowArc.HasAny(Play.frames[f], TackleEvents)) continue;
                for (int i = f; i >= 0 && f - i <= FrameRate * .5f; i--)
                {
                    if (IsLoose(i) || InThrow(i) || IsBallDead(i)) break;
                    int player = carriers[i];
                    if (player >= 0 && PlayerObserved(player, f)) return (f, player);
                    if (Play.IsFilm) break;
                }
                return (f, -1);
            }
            return (-1, -1);
        }

        /// <summary>Interpolated field position (data x, y) of a player at a fractional frame.</summary>
        public Vector2 PlayerPosition(int player, float frame)
        {
            Split(frame, out int a, out int b, out float t);
            int row = player * FrameCount;
            int i = row + a, j = row + b;
            t = GapSafe(seen[i], seen[j], t);
            Vector2 start = positions[i], end = positions[j];
            if (t <= 0f) return start;
            if (t >= 1f) return end;
            if (!Play.IsFilm || Play.simulated || !observed[i] || !observed[j])
                return Vector2.Lerp(start, end, t);

            // Shape-preserving cubic interpolation. Match the velocity at each
            // observed sample, stop at a reversal and never round off a cut
            // past the recorded coordinate. Estimates do not supply tangents.
            Vector2 step = end - start;
            Vector2 before = a > 0 && observed[i-1] ? start - positions[i-1] : step;
            Vector2 after = b+1 < FrameCount && observed[j+1] ? positions[j+1] - end : step;
            float u = 1f-t;
            return start + step * (t*t*(3f-2f*t)) +
                (Tangent(before, step)*u - Tangent(step, after)*t) * (u*t);
        }

        static Vector2 Tangent(Vector2 a, Vector2 b)
        {
            static float Slope(float x, float y) => x*y <= 0f ? 0f : 2f*x*y/(x+y);
            return new Vector2(Slope(a.x, b.x), Slope(a.y, b.y));
        }

        public float PlayerTravel(int player, float frame) => Sample(travel, player, frame);
        public float PlayerCycles(int player, float frame) => Sample(cycles, player, frame);

        // Estimate velocity from a short, contiguous piece of the path. A
        // least-squares slope damps box jitter without moving a tracked root.
        // Do not carry measurements through an occlusion or into a forecast.
        void BuildStride(bool[] velocityHeading)
        {
            int radius = Mathf.Max(1, Mathf.RoundToInt((Play.IsFilm ? .20f : .10f) * FrameRate));
            for (int p = 0; p < Players.Length; p++)
            for (int f = 0; f < FrameCount; f++)
            {
                int k = p * FrameCount + f;
                if (!seen[k]) continue;
                int left = k, right = k;
                while (left > k - Mathf.Min(radius,f) && seen[left-1] && observed[left-1] == observed[k]) left--;
                while (right < k + Mathf.Min(radius,FrameCount-f-1) && seen[right+1] && observed[right+1] == observed[k]) right++;
                if (right > left)
                {
                    Vector2 slope = Vector2.zero;
                    float sum = 0f, center = (left + right) * .5f;
                    for (int i = left; i <= right; i++)
                    {
                        float t = i - center;
                        slope += (positions[i] - positions[k]) * t;
                        sum += t * t;
                    }
                    Vector2 velocity = slope * (FrameRate / sum);
                    strideVelocity[k] = Play.IsFilm ? Vector2.ClampMagnitude(velocity,11.5f) : velocity;
                }
                if (!velocityHeading[k]) continue;
                var v = strideVelocity[k];
                // Use the current display direction. During the set,
                // box jitter and lateral adjustments are not body turns.
                // Angle the secondary toward the middle, but leave motion
                // men free to cross the formation at speed.
                bool continuous = f>0 && seen[k-1] && observed[k-1]==observed[k];
                if (f<=SnapIndex && HasSnap && Players[p].side is "offense" or "defense")
                {
                    bool defense=Players[p].side=="defense";
                    float inside=0f;
                    if (defense && ballSeen[SnapIndex])
                        inside=Mathf.Clamp((ballPositions[SnapIndex].y-positions[k].y)*1.6f,-22f,22f);
                    float set=Play.DisplayAttackSign*(defense ? -90f+inside : 90f);
                    // A snapper cannot be a motion man. The slope window
                    // otherwise borrows the first block from after the snap.
                    if (p==FilmSnapper && SnapIndex-f<=.55f*FrameRate)
                    {
                        facing[k]=set;
                        continue;
                    }
                    float motion=Mathf.SmoothStep(0,1,Mathf.InverseLerp(1.45f,3.65f,v.magnitude));
                    float angle=Mathf.LerpAngle(set,Mathf.Atan2(v.x,v.y)*Mathf.Rad2Deg,motion);
                    facing[k]=continuous ? Mathf.MoveTowardsAngle(facing[k-1],angle,335f/FrameRate) : angle;
                    continue;
                }
                if (!continuous) continue;
                // Velocity-derived heading is undefined at a standstill. Hold
                // the last bearing until there is enough motion for a turn.
                float confidence = Mathf.SmoothStep(0,1,Mathf.InverseLerp(.6f,2.2f,v.magnitude));
                float bearing = Mathf.Atan2(v.x,v.y) * Mathf.Rad2Deg;
                float desired = Mathf.LerpAngle(orientations[k],bearing,confidence * .72f);
                facing[k] = Mathf.MoveTowardsAngle(facing[k-1],desired,confidence * 390f / FrameRate);
            }
        }

        public float PoseFacing(int player, float frame)
        {
            Split(frame, out int a, out int b, out float t);
            int row = player * FrameCount;
            int i=row+a,j=row+b;
            float start=facing[i];
            if(!Play.IsFilm || !seen[i] || !seen[j] || a==b)
                return Mathf.LerpAngle(start,facing[j],GapSafe(seen[i],seen[j],t));
            // Match angular velocity across exposure boundaries. A genuine
            // change of direction first comes to rest at the turn.
            float step=Mathf.DeltaAngle(start,facing[j]);
            float before=a>0 && seen[i-1] ? Mathf.DeltaAngle(facing[i-1],start) : step;
            float after=b+1<FrameCount && seen[j+1] ? Mathf.DeltaAngle(facing[j],facing[j+1]) : step;
            static float Slope(float x,float y) => x*y<=0 ? 0 : 2*x*y/(x+y);
            float u=1-t;
            return start+step*t*t*(3-2*t)+(Slope(before,step)*u-Slope(step,after)*t)*u*t;
        }

        Vector2 StrideAt(int player, float frame)
        {
            Split(frame, out int a, out int b, out float t);
            int row = player * FrameCount;
            return Vector2.Lerp(strideVelocity[row+a],strideVelocity[row+b],t);
        }

        /// <summary>Local right/forward speed in yards per second. Lateral
        /// impulse drives the plant separately from longitudinal acceleration.</summary>
        public Vector2 Motion(int player, float frame, float yaw, out float cut, out float drive)
        {
            frame = Mathf.Clamp(frame, 0f, LastFrame);
            float span = .16f * FrameRate;
            Vector2 velocity = StrideAt(player,frame);
            float angle = yaw * Mathf.Deg2Rad;
            Vector2 forward = new(Mathf.Sin(angle),Mathf.Cos(angle));
            Vector2 right = new(forward.y,-forward.x);
            cut = drive = 0f;
            int row = player * FrameCount;
            int first = Mathf.Max(0,Mathf.FloorToInt(frame - span));
            int last = Mathf.Min(FrameCount - 1,Mathf.CeilToInt(frame + span));
            bool measured = true;
            for (int i = first; i <= last; i++)
                if (!observed[row+i]) { measured = false; break; }
            if (measured && velocity.sqrMagnitude > .36f)
            {
                Vector2 a = StrideAt(player,frame - span), b = StrideAt(player,frame + span);
                float weight = Mathf.InverseLerp(.6f,2.8f,velocity.magnitude);
                float speed = Mathf.Min(a.magnitude,b.magnitude);
                Vector2 across = (b.normalized - a.normalized) * speed;
                cut = Mathf.Clamp(Vector2.Dot(across,right) / 2.5f,-1f,1f) * weight;
                drive = Mathf.Clamp((b.magnitude-a.magnitude) / 2.4f,-1f,1f) * weight;
            }
            return new Vector2(Vector2.Dot(velocity,right),Vector2.Dot(velocity,forward));
        }

        internal readonly struct FootPlant
        {
            public readonly Vector3 Ankle, Forward;
            public readonly float Weight;

            public FootPlant(Vector3 ankle, Vector3 forward, float weight)
            {
                Ankle = ankle;
                Forward = forward;
                Weight = weight;
            }
        }

        /// <summary>Each support phase has one fixed field anchor. Invert the
        /// monotonic stride clock to find the mid-stance sample, so it works
        /// on a cold seek with no previous rendered frame or foot history.</summary>
        internal FootPlant Plant(int player, float frame, float phase, float speed, float side)
        {
            if (speed < .35f || !PlayerObserved(player, frame)) return default;
            float signed = Mathf.Repeat(phase + (side < 0f ? .5f : 0f), 1f) - .5f;
            float window = Mathf.Lerp(.29f, .175f, Mathf.InverseLerp(1.1f, 3.5f, speed));
            window = Mathf.Lerp(window, .115f, Mathf.InverseLerp(3.5f, 7.5f, speed));
            float weight = Mathf.SmoothStep(1f, 0f, Mathf.InverseLerp(window * .53f, window, Mathf.Abs(signed)))
                * Mathf.InverseLerp(.35f, 1.25f, speed);
            if (weight <= 0f) return default;

            int row = player * FrameCount;
            float target = PlayerCycles(player, frame) - signed;
            int hi = Mathf.CeilToInt(frame);
            while (hi > 0 && cycles[row + hi - 1] >= target)
            {
                if (!observed[row + hi] || frame - hi > .38f * FrameRate) return default;
                hi--;
            }
            while (hi < FrameCount - 1 && cycles[row + hi] < target)
            {
                if (!observed[row + hi] || hi - frame > .38f * FrameRate) return default;
                hi++;
            }
            int lo = Mathf.Max(0, hi - 1);
            if (!observed[row + lo] || !observed[row + hi]) return default;
            float anchor = lo + Mathf.InverseLerp(cycles[row + lo], cycles[row + hi], target);
            Vector2 center = PlayerPosition(player, anchor);
            float yaw = PoseFacing(player, anchor) * Mathf.Deg2Rad;
            Vector2 facing = new(Mathf.Sin(yaw), Mathf.Cos(yaw));
            Vector2 right = new(facing.y, -facing.x);
            float span = .16f * FrameRate;
            Vector2 before = StrideAt(player,anchor - span) * .16f;
            Vector2 after = StrideAt(player,anchor + span) * .16f;
            Vector2 direction = (after + before).normalized;
            // On a rightward cut the left cleat plants wider and vice versa.
            bool continuous = true;
            int first = Mathf.Max(0, Mathf.FloorToInt(anchor - span));
            int last = Mathf.Min(FrameCount - 1, Mathf.CeilToInt(anchor + span));
            for (int i = first; i <= last; i++)
                if (!observed[row + i]) { continuous = false; break; }
            float outside = continuous ? Mathf.Clamp01(-side * Vector2.Dot(after - before, right) / .32f) : 0f;
            float braking = continuous ? Mathf.Clamp01((before.magnitude - after.magnitude) / .36f) : 0f;
            float shuffle = Mathf.Abs(Vector2.Dot(direction, right));
            // Drive out of a broad, staggered base against a rusher. Place a
            // braking foot ahead of the hips and point it into the exit lane.
            float brace = Contact.Block(player, anchor);
            float width = Mathf.Min(.33f, .10f + .10f * shuffle + .16f * outside + .115f * brace);
            Vector2 ankle = center + right * (side * width) - facing * (side * .09f * brace)
                + before.normalized * (.075f * braking);
            Vector2 toe = (facing + right * (.09f * side) + direction * .42f + after.normalized * (.27f * outside)).normalized;
            return new FootPlant(new Vector3(ankle.x, .14f, ankle.y), new Vector3(toe.x, 0, toe.y), weight);
        }

        float Sample(float[] values, int player, float frame)
        {
            Split(frame, out int a, out int b, out float t);
            int row = player * FrameCount;
            return Mathf.Lerp(values[row + a], values[row + b], t);
        }

        public bool TackleParticipant(int player) => Contact.IsTackler(player);

        /// <summary>Interpolated orientation in degrees (0 = +y, clockwise), shortest path.</summary>
        public float PlayerOrientation(int player, float frame)
        {
            Split(frame, out int a, out int b, out float t);
            int row = player * FrameCount;
            t = GapSafe(seen[row + a], seen[row + b], t);
            return Mathf.LerpAngle(orientations[row + a], orientations[row + b], t);
        }

        public Vector2 BallPosition(float frame)
        {
            if (IsBallDead(frame)) return ballPositions[DeadBallIndex];
            Split(frame, out int a, out int b, out float t);
            t = GapSafe(ballSeen[a], ballSeen[b], t);
            return Vector2.Lerp(ballPositions[a], ballPositions[b], t);
        }

        /// <summary>True after an incomplete pass has arrived.</summary>
        public bool IsBallDead(float frame) => DeadBallIndex >= 0 && frame >= DeadBallIndex;

        /// <summary>Seconds since an incomplete pass arrived; negative before (or on other plays).</summary>
        public float SecondsDead(float frame) => DeadBallIndex < 0 ? -1f : (frame - DeadBallIndex) / FrameRate;

        /// <summary>Whether the player was tracked at the nearest frame (always, on NGS plays).</summary>
        public bool PlayerVisible(int player, float frame) => seen[player * FrameCount + Nearest(frame)];

        public bool PlayerObserved(int player, float frame) => observed[player * FrameCount + Nearest(frame)];

        public enum FollowEvidence { Tracked, Estimated, LastSeen, Waiting }

        /// <summary>Keep a pinned camera on the same identity. A bounded
        /// interpolation between sightings is a camera cue only. Missing
        /// bodies, possession, contact and tracking evidence remain missing.</summary>
        public FollowEvidence FollowAt(int player, float frame, out Vector2 point, out float yaw)
        {
            int row = player * FrameCount;
            int at = Nearest(frame);
            point = PlayerPosition(player, frame);
            yaw = PoseFacing(player, frame);
            if (observed[row + at]) return FollowEvidence.Tracked;
            if (seen[row + at])
            {
                // Completed film exports retain estimates, including a held
                // last-known position. Preserve their rendered pose exactly.
                var states = Play.frames[at].players;
                if (states != null)
                    foreach (var state in states)
                        if (state.nflId == Players[player].nflId && state.trackingStatus == "last_known")
                            return FollowEvidence.LastSeen;
                return FollowEvidence.Estimated;
            }

            int before = at - 1;
            while (before >= 0 && !observed[row + before]) before--;
            if (before < 0) return FollowEvidence.Waiting;
            point = positions[row + before];
            yaw = facing[row + before];
            int after = at + 1;
            int limit = Mathf.Min(FrameCount - 1, before + Mathf.Max(2, Mathf.RoundToInt(FrameRate * .85f)));
            while (after <= limit && !observed[row + after]) after++;
            if (after > limit) return FollowEvidence.LastSeen;
            float elapsed = (after - before) / FrameRate;
            if (Vector2.Distance(point, positions[row + after]) > 11f * elapsed)
                return FollowEvidence.LastSeen;
            float t = Mathf.InverseLerp(before, after, frame);
            point = Vector2.Lerp(point, positions[row + after], t);
            yaw = Mathf.LerpAngle(yaw, facing[row + after], t);
            return FollowEvidence.Estimated;
        }


        /// <summary>Whether the ball has a position at the nearest frame (always, on NGS plays).</summary>
        public bool BallVisible(float frame) => ballSeen[Nearest(frame)];

        /// <summary>Players with a sample at the nearest frame.</summary>
        public int VisiblePlayers(float frame)
        {
            int f = Nearest(frame), count = 0;
            for (int p = 0; p < Players.Length; p++)
                if (observed[p * FrameCount + f]) count++;
            return count;
        }

        int Nearest(float frame) => Mathf.Clamp(Mathf.RoundToInt(frame), 0, FrameCount - 1);

        /// <summary>Between a seen and an unseen sample, hold the seen one instead of sliding
        /// toward the held value on the other side of the gap.</summary>
        static float GapSafe(bool seenA, bool seenB, float t) => seenA == seenB ? t : (seenA ? 0f : 1f);

        /// <summary>
        /// Player index of whoever has the ball at a frame, or -1 while it is in the air or
        /// loose. Video can explicitly identify a carrier. Otherwise infer one from
        /// events and tracked distances. Changes occur at the tagged sample.
        /// </summary>
        public int CarrierAt(float frame) => InThrow(frame) ? -1 :
            carriers[Mathf.Clamp(Mathf.FloorToInt(frame), 0, FrameCount - 1)];

        /// <summary>
        /// Who the ball should be drawn in the hands of, and how firmly (0 = at its tracked
        /// position, 1 = in their hands). Ramps up over blendFrames when someone gains the ball
        /// and down over blendFrames after they lose it, so catches, handoffs and throws ease
        /// instead of popping. -1 before the snap: the ball sits where it was tracked.
        /// </summary>
        public int BallHolderAt(float frame, float blendFrames, out float weight)
        {
            weight = 0f;
            if (frame < SnapIndex || FrameCount == 0 || IsBallDead(frame) || IsLoose(frame) || !BallVisible(frame)) return -1;
            if(frame>SnapIndex && frame<FilmSnapReceived) return -1;
            if (InThrow(frame)) return -1;
            int f = Mathf.Clamp(Mathf.FloorToInt(frame), 0, FrameCount - 1);
            int since = carrierSince[f];
            float blend = Mathf.Max(blendFrames, 0.01f);
            if (carriers[f] >= 0)
            {
                if (TackledPlayer == carriers[f] && TackleIndex >= since)
                    blend = Mathf.Min(blend, Mathf.Max(.01f, TackleIndex - since));
                weight = since==FilmSnapReceived || (Receiver >= 0 && since == Throw.End) || (TackledPlayer == carriers[f] && frame >= TackleIndex)
                    ? 1f : Mathf.SmoothStep(0f, 1f, (frame - since) / blend);
                // Release progressively into a handoff or a fumble. A pass stays
                // secured all the way through its exact release frame.
                if (f + 1 < FrameCount && (carriers[f + 1] >= 0 || f + 1 == FumbleIndex)
                    && carriers[f + 1] != carriers[f] && (!Throw.IsValid || f != Throw.Start))
                    weight *= Mathf.SmoothStep(1f, 0f, frame - f);
                return carriers[f];
            }
            // Just let go: keep easing out of the previous holder's hands.
            if (since > 0 && carriers[since - 1] >= 0 && frame < since + blend && PlayerVisible(carriers[since - 1], frame))
            {
                weight = 1f - Mathf.Clamp01((frame - since) / blend);
                return carriers[since - 1];
            }
            return -1;
        }

        /// <summary>Most recent event at or before the given frame, or null.</summary>
        public string EventAt(float frame) => latestEvent[Mathf.Clamp(Mathf.FloorToInt(frame), 0, FrameCount - 1)];

        /// <summary>The data's frameId for a fractional frame index.</summary>
        public int FrameIdAt(float frame) => Play.frames[Mathf.Clamp(Mathf.FloorToInt(frame), 0, FrameCount - 1)].frameId;

        void Split(float frame, out int a, out int b, out float t)
        {
            frame = Mathf.Clamp(frame, 0f, LastFrame);
            a = Mathf.FloorToInt(frame);
            b = Mathf.Min(a + 1, FrameCount - 1);
            t = frame - a;
        }

        int[] FindCarriers()
        {
            // Raw pass: nearest eligible player within CarrierRadius, sticky within KeepRadius.
            // Only the offense can carry, except a defender after the throw on an interception;
            // otherwise a tackler or a lineman over the ball would steal it.
            // Tagged exchanges and recoveries are resolved separately.
            bool interception = Play.passResult == "IN" && Throw.IsValid;
            var raw = new int[FrameCount];
            int carrier = -1;
            for (int f = 0; f < FrameCount; f++)
            {
                if (f < SnapIndex || !ballSeen[f] || InThrow(f) || IsBallDead(f) || IsLoose(f))
                {
                    raw[f] = carrier = -1;
                    continue;
                }

                Vector2 ball = ballPositions[f];
                if (carrier >= 0 && seen[carrier * FrameCount + f] &&
                    Vector2.Distance(positions[carrier * FrameCount + f], ball) <= KeepRadius)
                {
                    raw[f] = carrier;
                    continue;
                }

                bool defenseEligible = interception && f >= Throw.End;
                carrier = -1;
                float best = CarrierRadius;
                for (int p = 0; p < Players.Length; p++)
                {
                    if (Players[p].side != (defenseEligible ? "defense" : "offense")) continue;
                    if (!seen[p * FrameCount + f]) continue;
                    float d = Vector2.Distance(positions[p * FrameCount + f], ball);
                    if (d <= best) { best = d; carrier = p; }
                }
                raw[f] = carrier;
            }

            // Debounce: a new carrier only counts once it has held the ball for CarrierHoldFrames,
            // so noisy ball samples don't flick the camera to someone for a frame or two.
            // The release is exact (from the pass_forward event), so it switches immediately.
            var result = new int[FrameCount];
            int current = FrameCount > 0 ? raw[0] : -1;
            for (int f = 0; f < FrameCount; f++)
            {
                if (raw[f] != current && (InThrow(f) || Holds(raw, f)))
                    current = raw[f];
                result[f] = current;
            }
            return result;
        }

        /// <summary>Video plays say who has the ball (carrierNflId); use that instead of guessing.
        /// Only while that player is on camera, since the ball is drawn in their hands.</summary>
        int[] CarriersFromData(long[] ids, Dictionary<long, int> slot)
        {
            var result = new int[FrameCount];
            for (int f = 0; f < FrameCount; f++)
                result[f] = ids[f] != 0 && slot.TryGetValue(ids[f], out int p) && seen[p * FrameCount + f] ? p : -1;
            return result;
        }

        bool InThrow(float f) => Throw.IsValid && f > Throw.Start && f < Throw.End;

        static bool Holds(int[] raw, int from)
        {
            for (int f = from; f < Mathf.Min(from + CarrierHoldFrames, raw.Length); f++)
                if (raw[f] != raw[from]) return false;
            return true;
        }

        // A missing ball holds the previous position (set while reading); before the first
        // sighting it takes the first one, so it doesn't fly in from (0, 0).
        void FillBallGaps()
        {
            int first = System.Array.IndexOf(ballSeen, true);
            for (int f = 0; f < first; f++) ballPositions[f] = ballPositions[first];
        }

        // A player missing from some frames holds their nearest known sample.
        void FillGaps()
        {
            for (int p = 0; p < Players.Length; p++)
            {
                int row = p * FrameCount;
                int firstSeen = -1;
                for (int f = 0; f < FrameCount; f++)
                {
                    if (seen[row + f]) { if (firstSeen < 0) firstSeen = f; continue; }
                    if (f > 0 && firstSeen >= 0)
                    {
                        positions[row + f] = positions[row + f - 1];
                        orientations[row + f] = orientations[row + f - 1];
                    }
                }
                for (int f = 0; f < firstSeen; f++)
                {
                    positions[row + f] = positions[row + firstSeen];
                    orientations[row + f] = orientations[row + firstSeen];
                }
            }
        }
    }
}
