using System;
using System.Collections.Generic;
using Hindsight.Data;
using UnityEngine;

namespace Hindsight.Playback
{
    /// <summary>
    /// Interpolates recorded field tracks and reconstructs body poses and ball height
    /// at the same fractional frame. Data (x, y) maps to Unity (x, height, y). One unit is a yard.
    /// </summary>
    public class PlaybackController : MonoBehaviour
    {
        public static readonly float[] Speeds = { 0.25f, 0.5f, 1f, 2f };

        [SerializeField] PlayerView playerPrefab;
        [SerializeField] BallView ballPrefab;
        [Tooltip("Restart begins this many seconds before the snap. Negative = from the first frame.")]
        [SerializeField] float leadInSeconds = 1.5f;
        [Tooltip("Ball height when on the ground before the snap.")]
        [SerializeField] float ballGroundHeight = 0.15f;
        [Tooltip("Ball height while carried. Above the player bodies so it stays visible top-down.")]
        [SerializeField] float ballCarryHeight = 1.2f;
        [Tooltip("Frames to ease the ball into a carrier's hands (catch, handoff) and back out (throw). " +
                 "While carried it sits at the carrier's hold point instead of its jittery tracked position.")]
        [SerializeField] float carryBlendFrames = 3f;
        [Tooltip("Spiral of a thrown ball, degrees per second of play time (a real spiral is ~3600).")]
        [SerializeField] float spiralDegreesPerSecond = 2400f;
        [Tooltip("The tackled ball carrier starts falling this many seconds before the tackle event, " +
                 "so they hit the turf about when the data says they were down.")]
        [SerializeField] float fallLeadSeconds = 0.5f;

        public PlayTimeline Timeline { get; private set; }
        public CoachAssignments Assignments { get; private set; }
        public string AssignmentHint => Assignments?.Hint;
        public bool IsPlaying { get; private set; }
        public bool HideEstimates { get; private set; }
        public void ToggleEstimates()
        {
            HideEstimates = !HideEstimates;
            Apply();
        }
        public bool ShowPlayer(int p, float frame) => Timeline.PlayerVisible(p, frame) &&
            (!HideEstimates || !Timeline.Play.IsFilm || Timeline.Play.simulated || Timeline.PlayerObserved(p, frame));

        public bool WaitingForFootage { get; set; }
        public int SpeedIndex { get; private set; } = 2;
        public float Speed => Speeds[SpeedIndex];
        /// <summary>Current fractional frame index into the timeline.</summary>
        public float CurrentFrame => elapsed * FrameRate;
        public OriginalFilm Film { get; private set; }
        public float FrameRate => Timeline?.FrameRate ?? Film?.FrameRate ?? 0f;
        public float LastFrame => Timeline?.LastFrame ?? Film?.LastFrame ?? 0f;
        public bool CanPlay => FrameRate > 0f;
        public float LoopInFrame { get; private set; } = -1f;
        public float LoopOutFrame { get; private set; } = -1f;
        public bool HasLoop => LoopInFrame >= 0f && LoopOutFrame > LoopInFrame;
        public bool CanMarkIn => CanPlay && CurrentFrame <= LastFrame - 1f + .0001f;
        public bool CanMarkOut => CanPlay && LoopInFrame >= 0f && CurrentFrame >= LoopInFrame + 1f - .0001f;
        public BallView Ball => ball;
        /// <summary>The spawned player views, in the play's roster order. Read-only:
        /// the list is rebuilt on every SetPlay, so hold an index, not a reference.</summary>
        public IReadOnlyList<PlayerView> Players => views;
        /// <summary>Spawned player visuals, in the same order as Timeline.Players.</summary>
        public IReadOnlyList<PlayerView> PlayerViews => views;

        public event Action<PlayTimeline> PlayChanged;
        public event Action FilmReady;
        public event Action LoopWrapped;

        readonly List<PlayerView> views = new();
        readonly Stack<PlayerView> parked = new();
        Transform viewRoot;
        BallView ball;
        AthleteContact athletes;
        // Retain the December FBX rig for comparison and fallback.
        static readonly bool Varsity = Environment.GetEnvironmentVariable("HINDSIGHT_CLASSIC_RIG") != "1";
        float elapsed; // seconds of play time since frame 0
        float endTime; // when playback stops: the last frame, or later if a tackle animation is still going
        float loopHold; // elapsed part of the final sample, which is included in the loop

        public void Configure(PlayerView player, BallView ballView)
        {
            playerPrefab = player;
#if UNITY_STANDALONE_WIN && !UNITY_EDITOR
            if (Varsity && playerPrefab && playerPrefab.transform.Find("Model"))
                AthleteSkin.Prime();
#endif
            ballPrefab = ballView;
        }

        public void SetPlay(PlayData play)
        {
            bool aligned = Film != null && !string.IsNullOrEmpty(Film.Id) && Film.Id == play.sourceVideo?.videoId && CanPlay;
            float at = elapsed, oldRate = FrameRate, loopIn = LoopInFrame, loopOut = LoopOutFrame;
            bool running = IsPlaying;
            Film = null;
            ClearLoop();
            Assignments = CoachAssignments.Eligible(play) ? new CoachAssignments(play) : null;
            Timeline = new PlayTimeline(Assignments?.View ?? play);
            SpawnViews();
            endTime = EndTime();
            ball.ResetHeading();
            Restart();
            IsPlaying = true;
            if (aligned)
            {
                float origin = play.sourceVideo.Origin(Timeline.SnapIndex, FrameRate);
                float target = (at - origin) * FrameRate;
                if (target >= -.5f && target <= LastFrame + .5f)
                {
                    SeekFrame(target);
                    IsPlaying = running;
                    float start = (loopIn / oldRate - origin) * FrameRate;
                    float end = (loopOut / oldRate - origin) * FrameRate;
                    if (loopIn >= 0 && start >= 0 && end <= LastFrame && end - start >= 1f)
                    {
                        LoopInFrame = start;
                        LoopOutFrame = end;
                    }
                }
            }
            PlayChanged?.Invoke(Timeline);
        }

        public bool LabelJersey(int index, int? number) =>
            RefreshAssignments(Assignments?.Number(index, number, Mathf.Clamp(Mathf.RoundToInt(CurrentFrame), 0, Timeline.FrameCount - 1)) == true);

        public bool SwapAssignments(int index, int other) =>
            !IsPlaying && RefreshAssignments(Assignments?.Swap(index, other, Mathf.RoundToInt(CurrentFrame)) == true);

        public bool MarkTackle(int runner, int defender) =>
            !IsPlaying && RefreshAssignments(Assignments?.Tackle(runner, defender, Mathf.RoundToInt(CurrentFrame)) == true);

        public bool ReviewAssignment(bool skip, int player, int partner) =>
            !IsPlaying && Assignments != null && RefreshAssignments(skip ? Assignments.Skip() :
                Assignments.Relink(player, partner, Mathf.RoundToInt(CurrentFrame)));

        public bool UndoAssignment() => RefreshAssignments(Assignments?.Undo() == true);

        bool RefreshAssignments(bool changed)
        {
            if (!changed) return false;
            // Rebuild derived contacts, possession and movement, keeping the
            // original source clock, camera, notes, drawings and loop intact.
            float frame = CurrentFrame;
            Timeline = new PlayTimeline(Assignments.View);
            SpawnViews();
            endTime = EndTime();
            Scrub(frame);
            return true;
        }

        public void Clear() => OpenFilm(null);

        public void OpenFilm(OriginalFilm film)
        {
            Assignments = null;
            Film = film;
            WaitingForFootage = film != null;
            ClearLoop();
            IsPlaying = film != null; Timeline = null; elapsed = endTime = 0f;
            ParkViews(0);
            athletes = null;
            if (ball != null) ball.SetVisible(false);
            PlayChanged?.Invoke(null);
        }

        void ParkViews(int keep)
        {
            // A coach can return to the same shot on the next frame. Do
            // not destroy the entire skinned roster while the render thread
            // may still be consuming the last split view.
            for (int i=views.Count-1; i>=keep; --i)
            {
                var view=views[i];
                if (view.Athlete!=null && parked.Count+keep<22)
                {
                    view.Park();
                    parked.Push(view);
                }
                else Destroy(view.gameObject);
            }
            if (views.Count>keep) views.RemoveRange(keep,views.Count-keep);
        }

        public void FilmPrepared(float rate, float last)
        {
            if (Film == null || rate <= 0f) return;
            Film.FrameRate = rate;
            Film.LastFrame = Mathf.Max(0f, last);
            endTime = LastFrame / rate;
            FilmReady?.Invoke();
        }

        public void TogglePlay()
        {
            if (!CanPlay) return;
            // Scrubbing and event jumps can inspect any frame while paused.
            bool restart = HasLoop ? CurrentFrame < LoopInFrame - .0001f || CurrentFrame >= LoopOutFrame
                : elapsed >= endTime - .0001f;
            if (!IsPlaying && restart) Restart();
            IsPlaying = !IsPlaying;
        }

        /// <summary>Begin a new range without interrupting a running play.</summary>
        public void MarkIn()
        {
            if (!CanMarkIn) return;
            ClearLoop();
            LoopInFrame = CurrentFrame;
        }

        /// <summary>Replay both marked frames and everything between them at the selected speed.</summary>
        public void MarkOut()
        {
            if (!CanMarkOut) return;
            LoopOutFrame = Mathf.Min(CurrentFrame, LastFrame);
            Restart();
            IsPlaying = true;
        }

        public void ClearLoop()
        {
            LoopInFrame = LoopOutFrame = -1f;
            loopHold = 0f;
        }

        /// <summary>Pause and move to the next/previous whole frame.</summary>
        public void Step(int direction)
        {
            if (!CanPlay) return;
            IsPlaying = false;
            float frame = CurrentFrame;
            if (Film != null)
            {
                // The decoder displays the closest frame to a paused seek.
                // A step must leave that picture even at fractional frame rates.
                SeekFrame(Mathf.Round(frame) + Math.Sign(direction));
                return;
            }
            float target = direction > 0
                ? Mathf.Floor(frame + 0.001f) + 1f
                : Mathf.Ceil(frame - 0.001f) - 1f;
            SeekFrame(target);
        }

        public void Restart()
        {
            if (!CanPlay) return;
            if (Film != null) { SeekFrame(HasLoop ? LoopInFrame : 0f); return; }
            bool comparison = Timeline.Play.suggested || !string.IsNullOrEmpty(Timeline.Play.scenario?.kind);
            float start = comparison ? Timeline.ComparisonStartIndex
                : leadInSeconds < 0f ? 0f : Timeline.SnapIndex - leadInSeconds * FrameRate;
            SeekFrame(HasLoop ? LoopInFrame : start);
        }

        /// <summary>Pause and jump to a fractional frame (the control bar's scrubber).</summary>
        public void Scrub(float frame)
        {
            if (!CanPlay) return;
            IsPlaying = false;
            SeekFrame(frame);
        }

        public void SetSpeedIndex(int index) => SpeedIndex = Mathf.Clamp(index, 0, Speeds.Length - 1);

        public void SeekFrame(float frame)
        {
            if (!CanPlay) return;
            loopHold = 0f;
            if (Film != null && !IsPlaying) frame = Mathf.Round(frame);
            elapsed = Mathf.Clamp(frame, 0f, LastFrame) / FrameRate;
            Apply();
        }

        void OnEnable()
        {
            if (Timeline != null) Apply();
        }

        void Update() => Advance(Time.deltaTime);

        void Advance(float deltaTime)
        {
            if (!CanPlay || !IsPlaying || WaitingForFootage) return;
            float next = elapsed + deltaTime * Speed;
            bool wrapped = false;
            if (HasLoop)
            {
                // Show the marked out frame for one tracking interval. This keeps
                // a catch or tackle visible even when a render lands past it.
                float start = LoopInFrame / FrameRate;
                float end = LoopOutFrame / FrameRate;
                float period = end - start + 1f / FrameRate;
                next += loopHold;
                wrapped = next >= start + period;
                if (wrapped) next = start + Mathf.Repeat(next - start, period);
                elapsed = Mathf.Min(end, next);
                loopHold = next - elapsed;
            }
            else
            {
                elapsed = Mathf.Min(endTime, next);
                if (elapsed >= endTime) IsPlaying = false;
            }
            Apply();
            if (wrapped) LoopWrapped?.Invoke();
        }

        void Apply()
        {
            if (Timeline == null) return;
            float frame = CurrentFrame, rate = Timeline.FrameRate;
            float seconds = Mathf.Min(frame, Timeline.LastFrame) / rate;
            int holder = Timeline.BallHolderAt(frame, carryBlendFrames, out float hold);
            ReplayContact action = Timeline.Contact;
            athletes?.Begin();
            for (int p = 0; p < views.Count; p++)
            {
                PlayerView view = views[p];
                bool visible = ShowPlayer(p, frame);
                view.SetTracked(visible);
                view.SetEstimated(!Timeline.PlayerObserved(p, frame));
                if (!visible)
                {
                    athletes?.Skip(p);
                    continue;
                }

                float fallen = action.Tackle(p, frame, fallLeadSeconds, out float yaw, out float duration, out float wrap);
                float height = action.JumpHeight(p, frame);
                Vector2 xy = Timeline.PlayerPosition(p, frame);
                view.SetPose(new Vector3(xy.x, height, xy.y), yaw);
                view.SetFallen(fallen, duration);
                if (athletes != null)
                {
                    view.SampleAthlete(Timeline,p,frame,p==holder ? hold : 0f);
                    athletes.SamplePlayer(p,Timeline.PlayerObserved(p,frame),
                        new System.Numerics.Vector3(xy.x,height,xy.y),yaw);
                    continue;
                }
                float reach = p == Timeline.Receiver ? Pulse((frame - Timeline.Throw.End) / rate, .28f, .26f) : 0f;
                float release = p == Timeline.Passer ? Pulse((frame - Timeline.Throw.Start) / rate, .32f, .21f) : 0f;
                float carry = p == holder ? hold : 0f;
                float block = action.Block(p, frame) * (1f - Mathf.Max(carry, Mathf.Max(release, reach)));
                // Sample against a time window, avoiding a discontinuous switch
                // to Idle on the final tracked frame or in a slow-motion loop.
                float at = Mathf.Min(frame, Timeline.LastFrame);
                Vector2 velocity = Timeline.Motion(p, at, yaw, out float cut, out float drive);
                view.SetMotion(velocity, Timeline.PlayerTravel(p, frame), seconds,
                    contact: Mathf.Max(wrap, block), carry: carry, jump: Mathf.Clamp01(height / .28f),
                    reach: reach, cut: cut, release: release, cycles: Timeline.PlayerCycles(p, at),
                    drive: drive, timeline: Timeline, player: p);
            }
            if (athletes != null)
            {
                athletes.Resolve();
                for (int p=0; p<views.Count; p++)
                    if (views[p].Tracked) views[p].DisplayAthlete();
            }
            ApplyBall(frame, holder, hold);
        }

        static float Pulse(float seconds, float before, float after) =>
            Mathf.SmoothStep(1f, 0f, Mathf.Abs(seconds) / (seconds < 0f ? before : after));

        Vector3 releaseOffset, arrivalOffset, snapOffset;
        bool releasedFromHand, caughtInHands;

        // Capture the endpoints once in field space. Re-sampling the moving
        // wrist after release makes the ball follow the arm back down.
        bool GripAt(int p,int tick,out Vector3 offset)
        {
            offset=Vector3.zero;
            if(p<0 || athletes==null || !Timeline.PlayerObserved(p,tick) ||
               !Timeline.BallVisible(tick) || Timeline.BallHolderAt(tick,carryBlendFrames,out float grip)!=p ||
               grip<.99f) return false;
            var view=views[p];
            view.Athlete.Solve(tick,grip);
            var pocket=view.Athlete.Pocket;
            var xy=Timeline.PlayerPosition(p,tick);
            var shift=Timeline.BodyOffset(p,tick);
            var origin=new Vector3(xy.x+shift.X,Timeline.Contact.JumpHeight(p,tick),xy.y+shift.Y);
            var yaw=Quaternion.Euler(0,Timeline.PoseFacing(p,tick),0);
            var hand=origin+yaw*Vector3.Scale(view.BuildScale,new Vector3(pocket.X,pocket.Y,pocket.Z));
            offset=hand-TrackedBall(tick);
            return offset.sqrMagnitude<2.25f;
        }

        Vector3 FlightPoint(float frame)
        {
            var pass=Timeline.Throw;
            float u=Mathf.InverseLerp(pass.Start,pass.End,frame);
            Vector3 point=TrackedBall(frame);
            if(releasedFromHand) point+=releaseOffset*(1-Mathf.SmoothStep(0,1,u/.5f));
            if(caughtInHands) point+=arrivalOffset*Mathf.SmoothStep(0,1,(u-.5f)/.5f);
            return point;
        }

        void ApplyBall(float frame, int holder, float hold)
        {
            bool dead = Timeline.IsBallDead(frame);
            bool visible = Timeline.BallVisible(dead ? Timeline.DeadBallIndex : frame);
            ball.SetVisible(visible);
            if (!visible) return;

            ThrowArc.Window pass = Timeline.Throw;
            bool flying = pass.IsValid && frame > pass.Start && frame < pass.End;
            if (flying)
            {
                // Ease only at the endpoints. The football is free of both players
                // during flight, including passes that last fewer than six samples.
                float span = Mathf.Min(.12f * Timeline.FrameRate, (pass.End - pass.Start) * .35f);
                if (!releasedFromHand && frame < pass.Start + span)
                {
                    holder = Timeline.Passer;
                    hold = Mathf.SmoothStep(1f, 0f, (frame - pass.Start) / span);
                }
                else if (!caughtInHands && frame > pass.End - span)
                {
                    holder = Timeline.Receiver;
                    hold = Mathf.SmoothStep(1f, 0f, (pass.End - frame) / span);
                }
            }

            Vector3 position = flying ? FlightPoint(frame) : TrackedBall(frame);
            // A carrier-derived location is a body center. Draw only this
            // proxy at the snap hand until release, leaving optical samples
            // and the original ball path intact.
            int center=Timeline.FilmSnapper;
            if (center>=0 && frame<Timeline.SnapIndex+1 && ShowPlayer(center,frame) &&
                Timeline.Play.frames[Mathf.Clamp(Mathf.FloorToInt(frame),0,Timeline.FrameCount-1)].ball is BallState sampleBall &&
                sampleBall.dataOrigin=="carrier" && sampleBall.carrierNflId==Timeline.Players[center].nflId)
            {
                var hand=views[center].transform.TransformPoint(new Vector3(.085f,ballGroundHeight,.68f));
                position=Vector3.Lerp(hand,position,Mathf.Clamp01(frame-Timeline.SnapIndex));
            }
            int receive=Timeline.FilmSnapReceived;
            if(receive>=0 && frame>=Timeline.SnapIndex && frame<receive)
            {
                // Offset the source transfer at its two endpoints only.
                // The ball passes below the pads, then rises to the gloves.
                float u=Mathf.InverseLerp(Timeline.SnapIndex,receive,frame);
                var spot=Timeline.PlayerPosition(center,Timeline.SnapIndex);
                var forward=Quaternion.Euler(0,Timeline.PoseFacing(center,Timeline.SnapIndex),0);
                var start=new Vector3(spot.x,0,spot.y)+forward*new Vector3(.085f,ballGroundHeight,.68f);
                position=TrackedBall(frame)+(start-TrackedBall(Timeline.SnapIndex))*(1-u)+snapOffset*u;
                position.y=Mathf.Lerp(start.y,TrackedBall(receive).y+snapOffset.y,u)+.16f*u*(1-u);
            }
            // Derive the tangent from adjacent tracking samples instead of whichever
            // render happened last. Playback direction cannot reverse a spiral.
            float sample = dead ? Timeline.DeadBallIndex - .5f : frame;
            Vector3 delta = flying
                ? FlightPoint(Mathf.Min(pass.End,sample+.25f))-FlightPoint(Mathf.Max(pass.Start,sample-.25f))
                : TrackedBall(sample + .5f) - TrackedBall(sample - .5f);
            if (!flying) delta.y = 0;
            Quaternion rotation = frame > Timeline.SnapIndex && delta.sqrMagnitude > .0004f
                ? Quaternion.LookRotation(delta) : Quaternion.Euler(0, 90, 0);
            if (flying)
                rotation *= Quaternion.Euler(0f, 0f, (frame - pass.Start) / Timeline.FrameRate * spiralDegreesPerSecond);
            if (holder >= 0 && hold > 0 && ShowPlayer(holder, frame))
            {
                position = Vector3.Lerp(position, views[holder].BallHoldPosition, hold);
                rotation = Quaternion.Slerp(rotation, views[holder].BallHoldRotation, hold);
            }
            ball.SetCarried(position, rotation);
        }

        Vector3 TrackedBall(float frame)
        {
            Vector2 xy = Timeline.BallPosition(frame);
            return new Vector3(xy.x, BallHeight(frame), xy.y);
        }

        float EndTime()
        {
            float end = Timeline.Duration;
            int runner = Timeline.Contact.Runner;
            if (runner < 0 || (views[runner].Athlete == null && views[runner].FallClipLength <= 0f)) return end;
            if (Timeline.Contact.Recovering) return end;
            // Some recoveries and immediate tackles have less than one full fall
            // remaining on the source clock. Hold the last track until both settle.
            for (int p = 0; p < views.Count; p++)
            {
                if (p != runner && !Timeline.Contact.IsTackler(p)) continue;
                float elapsedAtEnd = Timeline.Contact.Tackle(p, Timeline.LastFrame, fallLeadSeconds,
                    out _, out float duration, out _);
                if (elapsedAtEnd < 0) continue;
                end = Mathf.Max(end, Timeline.Duration + duration + .24f - elapsedAtEnd);
            }
            return end;
        }

        /// <summary>yd/s², for the drop of an incomplete pass.</summary>
        const float Gravity = 10.7f;
        /// <summary>Share of its landing speed the ball keeps on its one bounce.</summary>
        const float Bounce = 0.3f;

        float BallHeight(float frame)
        {
            // An incomplete pass drops from where it arrived, bounces once and stays down.
            float t = Timeline.SecondsDead(frame);
            if (t >= 0f)
            {
                float drop = Mathf.Max(ballCarryHeight - ballGroundHeight, 0f);
                float fall = Mathf.Sqrt(2f * drop / Gravity);
                if (t < fall) return ballCarryHeight - 0.5f * Gravity * t * t;
                float up = Bounce * Gravity * fall, s = t - fall;
                return ballGroundHeight + Mathf.Max(0f, up * s - 0.5f * Gravity * s * s);
            }

            // A fumble follows its own tracked path until a recorded recovery.
            if (Timeline.IsLoose(frame))
            {
                float loose = (frame - Timeline.FumbleIndex) / Timeline.FrameRate;
                return Mathf.Max(ballGroundHeight, ballCarryHeight - .5f * Gravity * loose * loose);
            }
            if (Timeline.RecoveryIndex >= 0 && frame >= Timeline.RecoveryIndex &&
                frame < Timeline.RecoveryIndex + carryBlendFrames)
                return ballGroundHeight;

            float lift = Mathf.Clamp01((frame - Timeline.SnapIndex) / (.3f * Timeline.FrameRate));
            float baseHeight = Mathf.Lerp(ballGroundHeight, ballCarryHeight, lift);
            ThrowArc.Window pass = Timeline.Throw;
            if (!pass.IsValid || frame < pass.Start || frame > pass.End) return baseHeight;
            float target = Timeline.Receiver < 0 ? 0f :
                .5f + Timeline.Contact.JumpHeight(Timeline.Receiver, pass.End);
            return baseHeight + Mathf.Lerp(.62f, target, Mathf.InverseLerp(pass.Start, pass.End, frame))
                + ThrowArc.HeightAt(pass, frame);
        }

        void SpawnViews()
        {
            if (viewRoot == null)
            {
                viewRoot = new GameObject("Players").transform;
                viewRoot.SetParent(transform, false);
            }
            if (ball == null)
            {
                ball = Instantiate(ballPrefab, transform);
                if (Varsity && ball.transform.Find("Model"))
                {
                    ball.UseLeather();
                    ballGroundHeight = .097f;
                }
            }

            PlayData play = Timeline.Play;
            PlayerInfo[] players = Timeline.Players;
            while (views.Count < players.Length)
                views.Add(parked.Count>0 ? parked.Pop() : Instantiate(playerPrefab, viewRoot));
            ParkViews(players.Length);

            bool useRig = Varsity && playerPrefab && playerPrefab.transform.Find("Model");
            // On a suggested play, the receiver the model would have thrown to stands out.
            long recommended = play.suggested && play.recommendation != null ? play.recommendation.targetNflId : 0;
            for (int p = 0; p < players.Length; p++)
            {
                // A tight alignment around the snap calls for a low stance. This
                // visual cue never writes a position or assignment to the roster.
                bool lowStance = Timeline.AlignedAtLine(p);
                views[p].Setup(players[p], TeamColors.ForPlayer(players[p], play), lowStance, p == Timeline.Passer,
                    useRig ? Timeline : null, p);
                views[p].SetRecommended(recommended != 0 && players[p].nflId == recommended);
            }
            athletes = useRig ? new AthleteContact(Timeline,views.ConvertAll(v => v.Athlete).ToArray(),
                views.ConvertAll(v => new System.Numerics.Vector3(v.BuildScale.x,1,v.BuildScale.z)).ToArray()) : null;
            var pass=Timeline.Throw;
            releasedFromHand=pass.IsValid && GripAt(Timeline.Passer,pass.Start,out releaseOffset);
            caughtInHands=pass.IsValid && GripAt(Timeline.Receiver,pass.End,out arrivalOffset);
            int receive=Timeline.FilmSnapReceived;
            if(receive<0 || !GripAt(Timeline.CarrierAt(receive),receive,out snapOffset))
                snapOffset=Vector3.zero;
        }
    }
}
