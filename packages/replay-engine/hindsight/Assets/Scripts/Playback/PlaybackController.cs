using System;
using System.Collections.Generic;
using Hindsight.Data;
using UnityEngine;

namespace Hindsight.Playback
{
    /// <summary>
    /// Replays a play exactly as recorded. Nothing is simulated: each Update turns elapsed
    /// playback time into a fractional frame and interpolates between the two nearest
    /// tracking frames. Data (x, y) maps to Unity (x, height, y); 1 unit = 1 yard.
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
        [Tooltip("How far the ball rolls out of a tackled carrier's hands once they hit the turf, yards.")]
        [SerializeField] float tackleRollYards = 1.2f;

        public PlayTimeline Timeline { get; private set; }
        public bool IsPlaying { get; private set; }
        public int SpeedIndex { get; private set; } = 2;
        public float Speed => Speeds[SpeedIndex];
        /// <summary>Current fractional frame index into the timeline.</summary>
        public float CurrentFrame => Timeline == null ? 0f : elapsed * Timeline.FrameRate;
        public BallView Ball => ball;
        /// <summary>The spawned player views, in the play's roster order. Read-only:
        /// the list is rebuilt on every SetPlay, so hold an index, not a reference.</summary>
        public IReadOnlyList<PlayerView> Players => views;
        /// <summary>Spawned player visuals, in the same order as Timeline.Players.</summary>
        public IReadOnlyList<PlayerView> PlayerViews => views;

        public event Action<PlayTimeline> PlayChanged;

        readonly List<PlayerView> views = new();
        Transform viewRoot;
        BallView ball;
        float elapsed; // seconds of play time since frame 0
        float endTime; // when playback stops: the last frame, or later if a tackle animation is still going

        public void Configure(PlayerView player, BallView ballView)
        {
            playerPrefab = player;
            ballPrefab = ballView;
        }

        public void SetPlay(PlayData play)
        {
            Timeline = new PlayTimeline(play);
            SpawnViews();
            endTime = EndTime();
            ball.ResetHeading();
            Restart();
            IsPlaying = true;
            PlayChanged?.Invoke(Timeline);
        }

        public void Clear()
        {
            IsPlaying = false; Timeline = null; elapsed = 0;
            foreach (var view in views) Destroy(view.gameObject);
            views.Clear();
            if (ball != null) ball.SetVisible(false);
            PlayChanged?.Invoke(null);
        }

        public void TogglePlay()
        {
            if (Timeline == null) return;
            if (!IsPlaying && elapsed >= endTime - 1e-4f) Restart();
            IsPlaying = !IsPlaying;
        }

        /// <summary>Pause and move to the next/previous whole frame.</summary>
        public void Step(int direction)
        {
            if (Timeline == null) return;
            IsPlaying = false;
            float frame = CurrentFrame;
            float target = direction > 0
                ? Mathf.Floor(frame + 0.001f) + 1f
                : Mathf.Ceil(frame - 0.001f) - 1f;
            SeekFrame(target);
        }

        public void Restart()
        {
            if (Timeline == null) return;
            float start = Timeline.Play.suggested || Timeline.Play.scenario!=null ? Timeline.ComparisonStartIndex
                : leadInSeconds < 0f ? 0f : Timeline.SnapIndex - leadInSeconds * Timeline.FrameRate;
            SeekFrame(start);
        }

        /// <summary>Pause and jump to a fractional frame (the control bar's scrubber).</summary>
        public void Scrub(float frame)
        {
            if (Timeline == null) return;
            IsPlaying = false;
            SeekFrame(frame);
        }

        public void SetSpeedIndex(int index) => SpeedIndex = Mathf.Clamp(index, 0, Speeds.Length - 1);

        public void SeekFrame(float frame)
        {
            if (Timeline == null) return;
            elapsed = Mathf.Clamp(frame, 0f, Timeline.LastFrame) / Timeline.FrameRate;
            Apply();
        }

        void Update()
        {
            if (Timeline == null) return;
            if (IsPlaying)
            {
                elapsed += Time.deltaTime * Speed;
                // Past the last frame everyone holds their final position while the fall finishes.
                if (elapsed >= endTime)
                {
                    elapsed = endTime;
                    IsPlaying = false;
                }
            }
            Apply();
        }

        void Apply()
        {
            float frame = CurrentFrame;
            for (int p = 0; p < views.Count; p++)
            {
                Vector2 xy = Timeline.PlayerPosition(p, frame);
                float fallen = p == Timeline.TackledPlayer
                    ? (frame - Timeline.TackleIndex) / Timeline.FrameRate + fallLeadSeconds
                    : -1f;
                // Once falling, keep the facing they went down with. The tracked orientation keeps
                // drifting in the pile, which would spin the body on the turf.
                float yaw = Timeline.PlayerOrientation(p, fallen >= 0f ? frame - fallen * Timeline.FrameRate : frame);
                views[p].SetPose(new Vector3(xy.x, 0f, xy.y), yaw);
                views[p].SetFallen(fallen,fallLeadSeconds);
                float contact=Timeline.TackleIndex>=0 && Timeline.TackleParticipant(p)
                    ? (fallLeadSeconds<=0 ? (frame>=Timeline.TackleIndex?1f:0f) : Mathf.SmoothStep(0,1,(frame-Timeline.TackleIndex+fallLeadSeconds*Timeline.FrameRate)/(fallLeadSeconds*Timeline.FrameRate))) : 0f;
                Vector2 velocity=frame>=Timeline.LastFrame ? Vector2.zero : LocalVelocity(p,frame,yaw);
                views[p].SetMotion(velocity,Timeline.PlayerTravel(p,frame),Mathf.Min(frame,Timeline.LastFrame)/Timeline.FrameRate,contact);
                views[p].SetTracked(Timeline.PlayerVisible(p, frame));
                views[p].SetEstimated(!Timeline.PlayerObserved(p, frame));
            }

            Vector2 b = Timeline.BallPosition(frame);
            var position = new Vector3(b.x, BallHeight(frame), b.y);
            // The ball is tracked separately from the players and wobbles around the carrier by up
            // to a yard; pin it to their hands instead. Players are posed above, so this is current.
            int holder = Timeline.BallHolderAt(frame, carryBlendFrames, out float hold);
            if(Timeline.TackledPlayer>=0 && Timeline.PlayerVisible(Timeline.TackledPlayer,frame) && frame>=Timeline.TackleIndex && (Timeline.FumbleIndex<0||frame<Timeline.FumbleIndex))
            {holder=Timeline.TackledPlayer;hold=1f;}
            if (holder >= 0 && holder < views.Count)
                position = Vector3.Lerp(position, views[holder].BallHoldPosition, hold);
            bool dead = Timeline.IsBallDead(frame);
            // The tackled player is the carrier at the tackle by definition, so this doesn't depend on
            // the carrier guess surviving the pile.
            if (Timeline.TackledPlayer >= 0 && Timeline.FumbleIndex>=0 && frame>=Timeline.FumbleIndex &&
                TackleBall(frame, position, out Vector3 loose, out float rollYaw, out float roll))
                ball.SetRolling(loose, rollYaw, roll);
            else
                ball.SetPosition(position, Spiral(frame), lying: dead);
            ball.SetVisible(dead || Timeline.BallVisible(frame));
        }

        const float BallRadius = 0.1f; // yd, across the middle of the ball, for how fast it turns as it rolls
        const float RollSeconds = 0.35f; // time constant of the roll slowing down
        const float RollAngle = 25f; // degrees off the faller's facing, so it squirts out to the side

        /// <summary>The tackled carrier's ball: from their hands down to the turf just ahead of them by
        /// the time they land (the tackle event), then rolling out a little and stopping. Worked out
        /// from the frame alone, so scrubbing and slow motion agree. False until they start to fall.</summary>
        bool TackleBall(float frame, Vector3 held, out Vector3 position, out float rollYaw, out float roll)
        {
            position = held; rollYaw = 0f; roll = 0f;
            float fallen = (frame - Timeline.TackleIndex) / Timeline.FrameRate + fallLeadSeconds;
            if (fallen < 0f || views[Timeline.TackledPlayer].FallClipLength <= 0f) return false;

            int p = Timeline.TackledPlayer;
            float startFrame = Timeline.TackleIndex - fallLeadSeconds * Timeline.FrameRate;
            float yaw = Timeline.PlayerOrientation(p, startFrame); // the facing they went down with
            Vector3 forward = Quaternion.Euler(0f, yaw, 0f) * Vector3.forward;
            Vector2 down = Timeline.PlayerPosition(p, Timeline.TackleIndex);
            // Where their arms hit the turf, about a yard ahead of their feet.
            Vector3 landing = new Vector3(down.x, ballGroundHeight, down.y) + forward * 0.9f;

            float impact = Mathf.Max(fallLeadSeconds, 0.05f);
            if (fallen < impact)
            {
                float t = fallen / impact;
                position = Vector3.Lerp(held, landing, t * t); // accelerating, like the body
                rollYaw = yaw + RollAngle;
                return true;
            }

            rollYaw = yaw + RollAngle;
            Vector3 direction = Quaternion.Euler(0f, rollYaw, 0f) * Vector3.forward;
            float distance = tackleRollYards * (1f - Mathf.Exp(-(fallen - impact) / RollSeconds));
            position = landing + direction * distance;
            roll = distance / BallRadius * Mathf.Rad2Deg;
            return true;
        }

        /// <summary>The tracking often stops right at the tackle, before the fall is over, so play
        /// on until it lands. Scrubbing still stops at the last frame.</summary>
        float EndTime()
        {
            float end = Timeline.Duration;
            int p = Timeline.TackledPlayer;
            if (p >= 0 && p < views.Count && views[p].FallClipLength > 0f)
                end = Mathf.Max(end, Timeline.TackleIndex / Timeline.FrameRate + .25f);
            return end;
        }

        /// <summary>Roll of the ball in flight, from the release; 0 otherwise. Derived from the frame,
        /// not accumulated, so scrubbing and slow motion stay consistent.</summary>
        float Spiral(float frame)
        {
            ThrowArc.Window t = Timeline.Throw;
            if (!t.IsValid || frame <= t.Start || frame >= t.End) return 0f;
            return (frame - t.Start) / Timeline.FrameRate * spiralDegreesPerSecond;
        }

        /// <summary>Velocity in yd/s relative to the player's facing (x = right, y = forward),
        /// over two frames to smooth the 10 Hz tracking noise.</summary>
        Vector2 LocalVelocity(int player, float frame, float yaw)
        {
            Vector2 v = (Timeline.PlayerPosition(player, frame + 1f) - Timeline.PlayerPosition(player, frame - 1f))
                * (Timeline.FrameRate * 0.5f);
            float r = yaw * Mathf.Deg2Rad, sin = Mathf.Sin(r), cos = Mathf.Cos(r);
            return new Vector2(v.x * cos - v.y * sin, v.x * sin + v.y * cos);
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

            // Rises from the turf into the QB's hands over the first few frames after the snap.
            float lift = Mathf.Clamp01((frame - Timeline.SnapIndex) / 3f);
            float baseHeight = Mathf.Lerp(ballGroundHeight, ballCarryHeight, lift);
            return baseHeight + ThrowArc.HeightAt(Timeline.Throw, frame);
        }

        void SpawnViews()
        {
            if (viewRoot == null)
            {
                viewRoot = new GameObject("Players").transform;
                viewRoot.SetParent(transform, false);
            }
            if (ball == null) ball = Instantiate(ballPrefab, transform);

            PlayData play = Timeline.Play;
            PlayerInfo[] players = Timeline.Players;
            while (views.Count < players.Length)
                views.Add(Instantiate(playerPrefab, viewRoot));
            for (int i = players.Length; i < views.Count; i++)
                Destroy(views[i].gameObject);
            if (views.Count > players.Length)
                views.RemoveRange(players.Length, views.Count - players.Length);

            // On a suggested play, the receiver the model would have thrown to stands out.
            long recommended = play.suggested && play.recommendation != null ? play.recommendation.targetNflId : 0;
            for (int p = 0; p < players.Length; p++)
            {
                views[p].Setup(players[p], TeamColors.ForPlayer(players[p], play));
                views[p].SetRecommended(recommended != 0 && players[p].nflId == recommended);
            }
        }
    }
}
