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
        public readonly ThrowArc.Window Throw;
        /// <summary>On an incomplete pass, the frame it arrives (and falls dead), else -1. From then on
        /// the ball stays where it arrived: in the data someone soon picks it up and walks it back,
        /// which would otherwise drag it around the field or put it in a nearby player's hands.</summary>
        public readonly int DeadBallIndex = -1;
        /// <summary>Frame of the tackle or sack event, or -1 (incompletions, touchdowns, out of bounds).</summary>
        public readonly int TackleIndex = -1;
        /// <summary>Player index brought down at TackleIndex (the ball carrier), or -1.</summary>
        public readonly int TackledPlayer = -1;
        readonly float[] travel;
        readonly bool[] tackleParticipants;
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
            var explicitCarrier = new long[FrameCount];
            bool anyExplicitCarrier = false;
            string lastEvent = null;
            SnapIndex = 0;

            for (int f = 0; f < FrameCount; f++)
            {
                FrameData frame = play.frames[f];
                if (!string.IsNullOrEmpty(frame.@event)) lastEvent = frame.@event;
                latestEvent[f] = lastEvent;
                if (frame.frameId == play.snapFrameId) SnapIndex = f;

                // JsonUtility turns a missing ball into a default one: (0, 0) with no origin. A real
                // ball is never exactly on that corner of the field. Only video plays omit it.
                bool hasBall = frame.ball != null &&
                    (frame.ball.x != 0f || frame.ball.y != 0f || !string.IsNullOrEmpty(frame.ball.dataOrigin));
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
                }
            }

            FillGaps();
            travel = new float[playerCount * FrameCount];
            for (int p = 0; p < playerCount; p++)
                for (int f = 1; f < FrameCount; f++)
                {
                    int row = p * FrameCount;
                    travel[row+f] = travel[row+f-1] + Vector2.Distance(positions[row+f-1], positions[row+f]);
                }
            FillBallGaps();
            Throw = ThrowArc.FindWindow(play.frames, ballPositions);
            if (Throw.IsValid && play.passResult == "I") DeadBallIndex = Throw.End;

            // A completed or intercepted pass: whoever the ball reached is the carrier from the catch
            // on. The tracked ball often sits a few yards off the receiver after the catch, too far
            // for the distance guess, which would leave it floating loose.
            int catcher = -1, catchFrame = -1;
            if (!anyExplicitCarrier && Throw.IsValid && (play.passResult == "C" || play.passResult == "IN"))
            {
                (catcher, catchFrame) = FindCatch(play.passResult == "IN");
                // pass_arrived can fire while the ball is still yards short; fly it all the way in.
                if (catcher >= 0 && catchFrame > Throw.End)
                    Throw = new ThrowArc.Window(Throw.Start, catchFrame, Throw.Peak);
            }

            carriers = anyExplicitCarrier ? CarriersFromData(explicitCarrier, slot) : FindCarriers();
            if (catcher >= 0) KeepCarrier(catcher, catchFrame);
            carrierSince = new int[FrameCount];
            for (int f = 0; f < FrameCount; f++)
                carrierSince[f] = f > 0 && carriers[f] == carriers[f - 1] ? carrierSince[f - 1] : f;
            (TackleIndex, TackledPlayer) = FindTackle();
            tackleParticipants = new bool[playerCount];
            if (TackledPlayer >= 0)
            {
                var near = new List<(int player,float distance)>();
                for (int p = 0; p < playerCount; p++)
                {
                    if (p == TackledPlayer || Players[p].club == Players[TackledPlayer].club ||
                        string.IsNullOrEmpty(Players[p].club) || Players[p].club == "unknown" || Players[p].club == "?" || !PlayerObserved(p,TackleIndex)) continue;
                    float distance = Vector2.Distance(PlayerPosition(p,TackleIndex),PlayerPosition(TackledPlayer,TackleIndex));
                    if (distance <= 1.8f) near.Add((p,distance));
                }
                near.Sort((a,b)=>a.distance.CompareTo(b.distance));
                for (int i=0;i<Mathf.Min(2,near.Count);i++) tackleParticipants[near[i].player]=true;
            }
            for (int f=0;f<FrameCount;f++)
                if (play.frames[f].@event == "fumble" || System.Array.IndexOf(play.frames[f].events ?? System.Array.Empty<string>(),"fumble") >= 0)
                { FumbleIndex=f; break; }
        }

        static readonly string[] CatchEvents = { "pass_outcome_caught", "pass_outcome_interception", "pass_outcome_touchdown" };
        static readonly string[] HandOffEvents = { "fumble", "lateral", "fumble_offense_recovered", "fumble_defense_recovered" };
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
                if (System.Array.IndexOf(CatchEvents, Play.frames[f].@event) >= 0) outcome = f;
            int last = Mathf.Min(FrameCount - 1, (outcome >= 0 ? outcome : Throw.End + 4) + 2);

            int best = -1, bestFrame = -1;
            float bestDistance = CatchRadius;
            for (int f = Throw.End; f <= last; f++)
            for (int p = 0; p < Players.Length; p++)
            {
                if ((Players[p].side == "offense") == interception || !seen[p * FrameCount + f]) continue;
                float d = Vector2.Distance(positions[p * FrameCount + f], ballPositions[f]);
                if (d < bestDistance) { bestDistance = d; best = p; bestFrame = f; }
            }
            if (best < 0) return (-1, -1);
            for (int f = Throw.End; f < bestFrame; f++)
                if (seen[best * FrameCount + f] &&
                    Vector2.Distance(positions[best * FrameCount + f], ballPositions[f]) <= CarrierRadius)
                    return (best, f);
            return (best, bestFrame);
        }

        /// <summary>The catcher has the ball from the catch until the play ends, a fumble or a lateral.</summary>
        void KeepCarrier(int player, int from)
        {
            for (int f = from; f < FrameCount; f++)
            {
                if (f > from && System.Array.IndexOf(HandOffEvents, Play.frames[f].@event) >= 0) break;
                carriers[f] = player;
            }
        }

        static readonly string[] TackleEvents = { "tackle", "qb_sack" };

        /// <summary>The ball carrier when the play's tackle (or sack) event fires. The ball can be
        /// loose for a frame or two in the pile, so look back briefly for whoever last had it.</summary>
        (int frame, int player) FindTackle()
        {
            for (int f = 0; f < FrameCount; f++)
            {
                FrameData frame = Play.frames[f];
                bool tackle = System.Array.IndexOf(TackleEvents, frame.@event) >= 0 ||
                              (frame.events != null && System.Array.Exists(frame.events, e => System.Array.IndexOf(TackleEvents, e) >= 0));
                if (!tackle) continue;
                for (int back = 0; back <= 5 && f - back >= 0; back++)
                    if (carriers[f - back] >= 0) return (f, carriers[f - back]);
                return (f, -1);
            }
            return (-1, -1);
        }

        /// <summary>Interpolated field position (data x, y) of a player at a fractional frame.</summary>
        public Vector2 PlayerPosition(int player, float frame)
        {
            Split(frame, out int a, out int b, out float t);
            int row = player * FrameCount;
            t = GapSafe(seen[row + a], seen[row + b], t);
            return Vector2.Lerp(positions[row + a], positions[row + b], t);
        }

        public float PlayerTravel(int player,float frame)
        {
            Split(frame,out int a,out int b,out float t);int row=player*FrameCount;
            return Mathf.Lerp(travel[row+a],travel[row+b],t);
        }

        public bool TackleParticipant(int player) => tackleParticipants[player];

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
        /// loose. The data has no carrier column; this is inferred from distance to the ball
        /// (see FindCarriers), so it is a best guess, not a fact from the data.
        /// </summary>
        public int CarrierAt(float frame) => carriers[Mathf.Clamp(Mathf.RoundToInt(frame), 0, FrameCount - 1)];

        /// <summary>
        /// Who the ball should be drawn in the hands of, and how firmly (0 = at its tracked
        /// position, 1 = in their hands). Ramps up over blendFrames when someone gains the ball
        /// and down over blendFrames after they lose it, so catches, handoffs and throws ease
        /// instead of popping. -1 before the snap: the ball sits where it was tracked.
        /// </summary>
        public int BallHolderAt(float frame, float blendFrames, out float weight)
        {
            weight = 0f;
            if (frame < SnapIndex || FrameCount == 0 || IsBallDead(frame)) return -1;
            int f = Mathf.Clamp(Mathf.FloorToInt(frame), 0, FrameCount - 1);
            int since = carrierSince[f];
            float blend = Mathf.Max(blendFrames, 0.01f);
            if (carriers[f] >= 0)
            {
                weight = Mathf.Clamp01((frame - Mathf.Max(since, SnapIndex)) / blend);
                return carriers[f];
            }
            // Just let go: keep easing out of the previous holder's hands.
            if (since > 0 && carriers[since - 1] >= 0)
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
            // otherwise a tackler or a lineman over the ball would steal it. Fumbles recovered by
            // the defense fall back to following the ball.
            bool interception = Play.passResult == "IN" && Throw.IsValid;
            var raw = new int[FrameCount];
            int carrier = -1;
            for (int f = 0; f < FrameCount; f++)
            {
                if (InThrow(f) || (DeadBallIndex >= 0 && f >= DeadBallIndex))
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

                bool defenseEligible = interception && f >= Throw.Start;
                carrier = -1;
                float best = CarrierRadius;
                for (int p = 0; p < Players.Length; p++)
                {
                    if (Players[p].side != "offense" && !defenseEligible) continue;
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

        bool InThrow(int f) => Throw.IsValid && f > Throw.Start && f < Throw.End;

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
