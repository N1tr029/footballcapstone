using UnityEngine;

namespace Hindsight.Playback
{
    /// <summary>
    /// Reconstructs poses, never player tracks. Contact requires observed opponents.
    /// Build once from play time so reversing, stepping and slow motion agree.
    /// </summary>
    public sealed class ReplayContact
    {
        readonly PlayTimeline timeline;
        readonly float[] blocks;
        readonly int[] partners;
        readonly Engagement lead, assist;
        readonly float jumpHeight;
        readonly int runner;

        /// <summary>A pose cue only. Never add an inferred finish to source events.</summary>
        public int FinishIndex { get; }
        public bool Inferred => FinishIndex >= 0 && timeline.TackleIndex < 0;
        public int Lead => lead.Player;
        public int Support => assist.Player;
        public bool Pile { get; }
        int recovery = -1;

        public readonly struct Impact
        {
            public readonly Vector3 Opponent;
            public readonly float Weight, Side;
            public readonly bool Carrier, Blocking, OutsideHands;

            public Impact(Vector3 opponent, float weight, float side, bool carrier,
                bool blocking = false, bool outsideHands = false)
            {
                Opponent = opponent;
                Weight = weight;
                Side = side;
                Carrier = carrier;
                Blocking = blocking;
                OutsideHands = outsideHands;
            }
        }

        /// <summary>Where the pair actually met. Freeze the approach side so
        /// a tracking crossover cannot flip a shoulder during the fall.</summary>
        public Impact ImpactAt(int player, float frame)
        {
            float strength = Block(player, frame);
            if (strength > 0f)
            {
                int q = BlockPartner(player, frame);
                Vector2 opponent = timeline.PlayerPosition(q, frame);
                Vector2 delta = opponent - timeline.PlayerPosition(player, frame);
                float facing = timeline.PoseFacing(player, frame) * Mathf.Deg2Rad;
                float lateral = Vector2.Dot(delta.normalized, new Vector2(Mathf.Cos(facing), -Mathf.Sin(facing)));
                bool offense = timeline.Players[player].side == "offense";
                bool outside = offense == (timeline.Players[q].side == "offense") ? player > q : !offense;
                return new Impact(new Vector3(opponent.x, 1.21f, opponent.y), strength, lateral, false, true, outside);
            }
            if (runner < 0 || Lead < 0 || (player != runner && !IsTackler(player))) return default;
            bool carrier = player == runner;
            int other = carrier ? Lead : runner;
            Engagement hit = player == assist.Player ? assist : lead;
            float rate = timeline.FrameRate;
            if (frame < hit.First - .26f * rate) return default;
            Vector2 offset = timeline.PlayerPosition(other,hit.First) - timeline.PlayerPosition(player,hit.First);
            float angle = timeline.PoseFacing(player,hit.First) * Mathf.Deg2Rad;
            float side = Vector2.Dot(offset / Mathf.Max(.4f,offset.magnitude),new Vector2(Mathf.Cos(angle),-Mathf.Sin(angle)));
            // Retain the shoulder that took the hit for the landing, even if
            // the opponents separate. Do not pull the arms toward a missing row.
            if (frame > hit.Last + .24f * rate || !Measured(player,frame) || !Measured(other,frame)) return new Impact(default, 0, side, carrier);
            Vector2 target = timeline.PlayerPosition(other, frame);
            float gap = (target - timeline.PlayerPosition(player,frame)).magnitude;
            float weight = Mathf.SmoothStep(0f,1f,Pressure(gap)) *
                Mathf.SmoothStep(0f,1f,1f+(frame-hit.First)/(.26f*rate)) *
                Mathf.SmoothStep(1f,0f,(frame-hit.Last)/(.24f*rate));
            return new Impact(new Vector3(target.x,1.08f,target.y),weight,side,carrier);
        }

        public Impact PoseImpact(int player,float frame)
        {
            var hit=ImpactAt(player,frame);
            if(hit.Blocking || hit.Weight<=0) return hit;
            float release=ContactWindow(player,hit.Carrier ? Lead : runner,frame);
            return new Impact(hit.Opponent,hit.Weight*release,hit.Side,hit.Carrier);
        }

        // A reach must already be unwinding when one of the two players
        // drops out of view. Otherwise the elbow snaps back in one render.
        internal float ContactWindow(int p,int q,float frame)
        {
            if(!timeline.Play.IsFilm) return 1;
            float span=.14f*timeline.FrameRate;
            int start=Mathf.Max(0,Mathf.FloorToInt(frame-span)-1);
            int end=Mathf.Min(timeline.FrameCount-1,Mathf.CeilToInt(frame+span)+1);
            float room=span;
            for(int i=start;i<=end;i++)
                if(!timeline.PlayerObserved(p,i) || !timeline.PlayerObserved(q,i))
                    room=Mathf.Min(room,Mathf.Abs(frame-i)-1);
            return Mathf.SmoothStep(0,1,room/span);
        }
        // During a pile-up a projected boot location can sit behind both pads.
        // Only the stricter two-opponent test below permits the wider approach.
        float Pressure(float gap) => Pile ? Mathf.InverseLerp(2.25f, 1.24f, gap)
            : Mathf.InverseLerp(1.65f, .85f, gap);

        public bool IsTackler(int player) => player >= 0 && (player == lead.Player || player == assist.Player);

        struct Engagement
        {
            public int Player, First, Last;
            public float Score;

            public static Engagement Empty => new() { Player = -1, First = -1, Last = -1 };
        }

        public ReplayContact(PlayTimeline play)
        {
            timeline = play;
            blocks = new float[play.Players.Length * play.FrameCount];
            partners = new int[blocks.Length];

            FinishIndex = play.TackleIndex;
            runner = play.TackledPlayer;
            lead = assist = Engagement.Empty;
            if (runner >= 0)
            {
                for (int p = 0; p < play.Players.Length; p++)
                {
                    if (!Opponents(runner, p)) continue;
                    Engagement candidate = MeasureTackle(p, runner);
                    if (candidate.Score > lead.Score) { assist = lead; lead = candidate; }
                    else if (candidate.Score > assist.Score) assist = candidate;
                }
            }
            else if (play.TackleIndex < 0 && TryFilmFinish(out int finish, out Engagement defender, out Engagement support))
            {
                runner = play.Receiver;
                FinishIndex = finish;
                lead = defender;
                assist = support;
                Pile = support.Player >= 0;
            }

            CacheBlocks();

            // Height isn't measured. Reserve aerial catches for contested, longer
            // flights with enough time to land before contact.
            if (play.Receiver >= 0 && play.PlayerObserved(play.Receiver, play.Throw.End) &&
                play.Throw.End - play.Throw.Start >= .85f * play.FrameRate &&
                (runner != play.Receiver || FinishIndex - play.Throw.End > .75f * play.FrameRate))
            {
                for (int p = 0; p < play.Players.Length; p++)
                {
                    if (!Opponents(play.Receiver, p) || !play.PlayerObserved(p, play.Throw.End)) continue;
                    if (Distance(p, play.Receiver, play.Throw.End) > 1.8f) continue;
                    jumpHeight = Mathf.Clamp(play.Throw.Peak * .12f, .2f, .43f);
                    break;
                }
            }
        }

        bool Opponents(int a, int b)
        {
            string home = timeline.Players[a].club, away = timeline.Players[b].club;
            return Known(home) && Known(away) && home != away;
        }

        static bool Known(string club) => !string.IsNullOrWhiteSpace(club) && club != "?" &&
            !string.Equals(club, "unknown", System.StringComparison.OrdinalIgnoreCase);

        bool Measured(int p, float frame) => timeline.PlayerObserved(p, Mathf.Floor(frame)) &&
            timeline.PlayerObserved(p, Mathf.Ceil(frame));

        float Distance(int p, int q, float frame) =>
            Vector2.Distance(timeline.PlayerPosition(p, frame), timeline.PlayerPosition(q, frame));

        static readonly string[] OtherEndings =
        {
            "out_of_bounds", "touchdown", "pass_outcome_touchdown", "pass_outcome_incomplete",
            "pass_outcome_interception", "lateral", "safety", "qb_slide"
        };

        // A missing status is accepted as measured for legacy league tracks.
        // Inferring a finish from video needs an affirmative observation.
        bool SeenOnFilm(int player, int frame)
        {
            var players = timeline.Play.frames[frame].players;
            if (players == null) return false;
            foreach (var sample in players)
                if (sample.nflId == timeline.Players[player].nflId)
                    return sample.observed && (string.IsNullOrEmpty(sample.trackingStatus) || sample.trackingStatus == "tracked");
            return false;
        }

        // Video can identify a receiver but never mark the end of the run. Only
        // animate a possible finish when the same explicit carrier runs into a
        // closing defender, stops in bounds and stays there through the last frame.
        bool TryFilmFinish(out int finish, out Engagement defender, out Engagement support)
        {
            finish = -1;
            defender = support = Engagement.Empty;
            var play = timeline.Play;
            int receiver = timeline.Receiver;
            if (!play.IsFilm || play.simulated || play.suggested || play.reviewOnly || play.passResult == "IN" ||
                !string.IsNullOrWhiteSpace(play.scenario?.kind) ||
                !timeline.Throw.IsValid || receiver < 0 || timeline.Passer < 0 ||
                timeline.Passer == receiver || timeline.DeadBallIndex >= 0 || timeline.FumbleIndex >= 0 ||
                timeline.Players[receiver].side != "offense" ||
                timeline.Players[receiver].club != timeline.Players[timeline.Passer].club ||
                !SeenOnFilm(timeline.Passer, timeline.Throw.Start) || !SeenOnFilm(receiver, timeline.Throw.End))
                return false;
            long id = timeline.Players[receiver].nflId;
            for (int f = timeline.Throw.End; f < timeline.FrameCount; f++)
                if (id == 0 || play.frames[f].ball?.carrierNflId != id ||
                    timeline.CarrierAt(f) != receiver || ThrowArc.HasAny(play.frames[f], OtherEndings))
                    return false;

            int second = Mathf.RoundToInt(timeline.FrameRate);
            int before = Mathf.Max(2, Mathf.CeilToInt(.2f * second));
            int after = Mathf.Max(3, Mathf.CeilToInt(.4f * second));
            int last = timeline.FrameCount - 1;
            int first = Mathf.Max(timeline.Throw.End + second, last - 2 * second);
            for (int f = first; f + after <= last; f++)
            {
                Vector2 stop = timeline.PlayerPosition(receiver, f);
                if (stop.x < 11f || stop.x > 109f || stop.y < 1f || stop.y > 160f / 3f - 1f ||
                    !SeenOnFilm(receiver, f - second) ||
                    Vector2.Distance(stop, timeline.PlayerPosition(receiver, f - second)) < 1.5f)
                    continue;
                bool stopped = true;
                for (int i = f - before; i <= last; i++)
                    if (!SeenOnFilm(receiver, i) ||
                        (i >= f && Vector2.Distance(stop, timeline.PlayerPosition(receiver, i)) > .45f))
                    {
                        stopped = false;
                        break;
                    }
                if (!stopped) continue;

                // Require continuous joint sightings around the stop. A defender
                // coasting through an occlusion or crossing the pile is insufficient.
                for (int p = 0; p < timeline.Players.Length; p++)
                {
                    if (!Opponents(receiver, p) || timeline.Players[p].side != "defense" ||
                        !SeenOnFilm(p, f - second) || Distance(receiver, p, f - second) < 1.6f)
                        continue;
                    float score = 0f;
                    for (int i = f - before; i <= f + after; i++)
                    {
                        float gap = Distance(receiver, p, i);
                        if (gap > 1.1f || !SeenOnFilm(p, i)) { score = 0f; break; }
                        score += 1.1f - gap;
                    }
                    if (score > defender.Score)
                        defender = new Engagement { Player = p, First = f - before, Last = f + after, Score = score };
                }
                if (defender.Player < 0) continue;
                finish = f;
                return true;
            }
            return TryPileFinish(out finish, out defender, out support);
        }

        // A target can disappear behind the two defenders at the end of a run.
        // A stationary extrapolated position is never sufficient. Require a
        // measured run, a measured deceleration, two independent closures and
        // an opponent who remains observed at the stop through the landing.
        // The pass, possession and negative-event checks above still apply.
        bool TryPileFinish(out int finish, out Engagement primary, out Engagement secondary)
        {
            finish = -1;
            primary = secondary = Engagement.Empty;
            int receiver = timeline.Receiver, last = timeline.FrameCount - 1;
            float rate = timeline.FrameRate;
            int approach = Mathf.Max(5, Mathf.RoundToInt(rate));
            int brake = Mathf.Max(2, Mathf.RoundToInt(.2f * rate));
            int settle = Mathf.Max(4, Mathf.RoundToInt(.65f * rate));
            int first = Mathf.Max(timeline.Throw.End + approach, last - 6 * approach);
            for (int stop = first; stop + settle <= last; stop++)
            {
                int earlier = stop - approach;
                if (!SeenOnFilm(receiver, earlier) || !SeenOnFilm(receiver, stop)) continue;
                Vector2 spot = timeline.PlayerPosition(receiver, stop);
                if (spot.x < 12f || spot.x > 108f || spot.y < 2f || spot.y > 160f / 3f - 2f ||
                    Vector2.Distance(spot, timeline.PlayerPosition(receiver, earlier)) < 2.1f) continue;
                int seen = 0;
                bool stopped = true;
                for (int f = earlier; f <= stop; f++)
                {
                    bool measured = SeenOnFilm(receiver, f);
                    if (f <= stop && measured) seen++;
                    if ((f >= stop - brake && f <= stop && !measured) ||
                        (f >= stop - brake && Vector2.Distance(spot,timeline.PlayerPosition(receiver,f)) > .53f))
                    {
                        stopped = false;
                        break;
                    }
                }
                if (!stopped || seen < .75f * (approach + 1)) continue;

                Engagement leadCandidate = Engagement.Empty, supportCandidate = Engagement.Empty;
                for (int p = 0; p < timeline.Players.Length; p++)
                {
                    if (!Opponents(receiver, p) || timeline.Players[p].side != "defense" ||
                        !SeenOnFilm(p, stop)) continue;
                    int approachFrame = earlier;
                    while (approachFrame < earlier + brake && !SeenOnFilm(p, approachFrame)) approachFrame++;
                    if (!SeenOnFilm(p,approachFrame) || !SeenOnFilm(receiver,approachFrame)) continue;
                    float gap = Distance(receiver, p, stop);
                    Vector2 start = timeline.PlayerPosition(p, approachFrame);
                    if (gap > 2.12f || Distance(receiver, p, approachFrame) - gap < 1.6f ||
                        Vector2.Distance(spot, start) - gap < .54f) continue;
                    int contact = stop;
                    while (contact > stop - brake - 1 && SeenOnFilm(p, contact - 1) &&
                        SeenOnFilm(receiver,contact - 1) && Distance(receiver,p,contact - 1) < 2.85f) contact--;
                    if (contact > stop - brake) continue;
                    int until = stop;
                    while (until < stop + settle && SeenOnFilm(p, until + 1) &&
                        Vector2.Distance(spot, timeline.PlayerPosition(p, until + 1)) < 2.12f) until++;
                    bool sustained = until == stop + settle && gap <= 1.82f;
                    var hit = new Engagement { Player = p, First = contact, Last = until,
                        Score = (sustained ? 10f : 0f) + 2.2f - gap };
                    if (hit.Score > leadCandidate.Score)
                    {
                        supportCandidate = leadCandidate;
                        leadCandidate = hit;
                    }
                    else if (hit.Score > supportCandidate.Score) supportCandidate = hit;
                }
                if (leadCandidate.Score < 10f || supportCandidate.Player < 0 ||
                    Distance(leadCandidate.Player, supportCandidate.Player, stop) < .78f) continue;
                // The projected foot can move as a standing silhouette turns
                // horizontal. Permit that only if a missing target reappears
                // between both measured defenders and stays in the pile.
                int rejoined = stop + 1;
                while (rejoined <= last && !SeenOnFilm(receiver,rejoined)) rejoined++;
                bool joined = rejoined <= Mathf.Min(last, stop + 2 * approach) && rejoined > stop + 1 &&
                    SeenOnFilm(leadCandidate.Player,rejoined) && SeenOnFilm(supportCandidate.Player,rejoined) &&
                    Distance(receiver,leadCandidate.Player,rejoined) < 1.35f &&
                    Distance(receiver,supportCandidate.Player,rejoined) < 1.9f;
                int rise = -1;
                for (int i = stop + 1; i <= last; i++)
                {
                    Vector2 point = timeline.PlayerPosition(receiver,i);
                    if (Vector2.Distance(spot,point) < .53f) continue;
                    if (joined && Vector2.Distance(spot,point) < 3.2f &&
                        Vector2.Distance(point,timeline.PlayerPosition(receiver,i-1)) < .48f &&
                        Distance(receiver,leadCandidate.Player,i) < 2.12f) continue;
                    if (joined && i > rejoined + approach && i >= stop + 3 * approach &&
                        SeenOnFilm(receiver,i)) rise = i - brake;
                    else stopped = false;
                    break;
                }
                if (!stopped) continue;
                recovery = rise;
                primary = leadCandidate;
                secondary = supportCandidate;
                finish = stop + Mathf.Max(1, Mathf.RoundToInt(.3f * rate));
                return true;
            }
            return false;
        }

        // A defender who initiated the tackle can have separated by the whistle.
        // Rank sustained close contact, including the approach, over final distance.
        Engagement MeasureTackle(int p, int runner)
        {
            var hit = Engagement.Empty;
            int end = timeline.TackleIndex;
            int start = Mathf.Max(timeline.SnapIndex, end - Mathf.CeilToInt(1.5f * timeline.FrameRate));
            for (int f = start; f <= end; f++)
            {
                if (timeline.CarrierAt(f) != runner || !timeline.PlayerObserved(p, f) ||
                    !timeline.PlayerObserved(runner, f)) continue;
                float distance = Distance(p, runner, f);
                if (distance > 1.4f) continue;
                if (hit.First < 0) hit.First = f;
                hit.Last = f;
                float close = Mathf.Clamp01((1.45f - distance) / .9f);
                float recent = Mathf.Lerp(.45f, 1f, Mathf.InverseLerp(start, end, f));
                hit.Score += close * recent;
                if (ThrowArc.Has(timeline.Play.frames[f], "first_contact")) hit.Score += 1.5f * close;
            }
            // Official play descriptions can disambiguate two nearby tacklers.
            // Credit alone never creates contact without a close observed sample.
            if (hit.First < 0) return Engagement.Empty;
            if (Credited(p)) hit.Score = 2f * hit.Score + 2f;
            if (hit.Score < .35f) return Engagement.Empty;
            hit.Player = p;
            return hit;
        }

        bool Credited(int player)
        {
            var play = timeline.Play;
            if (play.IsFilm || play.simulated || timeline.FumbleIndex >= 0) return false;
            string name = timeline.Players[player].name;
            int space = name?.LastIndexOf(' ') ?? -1;
            if (space <= 0 || string.IsNullOrEmpty(play.description)) return false;
            string token = name[0] + "." + name.Substring(space + 1);
            int at = play.description.IndexOf(token, System.StringComparison.Ordinal);
            return at > 0 && play.description.LastIndexOf('(', at) > play.description.LastIndexOf(')', at);
        }

        // Hand fighting needs two free opponents. Exclude the pass window
        // and anyone already committed to the tackle.
        bool Free(int p, int f)
        {
            if (p == timeline.CarrierAt(f) || !timeline.PlayerObserved(p, f)) return false;
            if (timeline.Throw.IsValid && ((p == timeline.Receiver && Mathf.Abs(f - timeline.Throw.End) < .32f * timeline.FrameRate) ||
                (p == timeline.Passer && Mathf.Abs(f - timeline.Throw.Start) < .32f * timeline.FrameRate))) return false;
            if (runner < 0 || Lead < 0 || (p != runner && !IsTackler(p))) return true;
            Engagement hit = p == assist.Player ? assist : lead;
            return f < hit.First - .32f * timeline.FrameRate;
        }

        // Select reciprocal partners, with a small preference for continuing
        // an engagement. Two men can't each have both hands on different rushers.
        void CacheBlocks()
        {
            int count = timeline.FrameCount, n = timeline.Players.Length;
            var facing = new Vector2[n];
            var best = new float[n];
            var choice = new int[n];
            int end = FinishIndex >= 0 ? FinishIndex : count - 1;
            int span = Mathf.Max(1, Mathf.RoundToInt(.1f * timeline.FrameRate));
            for (int f = timeline.SnapIndex + span; f <= end; f++)
            {
                for (int p = 0; p < n; p++)
                {
                    choice[p] = -1;
                    best[p] = 0;
                    facing[p] = Vector2.zero;
                    if (!Free(p, f) || !Free(p, f - span)) continue;
                    float yaw = (timeline.Play.IsFilm ? timeline.PoseFacing(p,f)
                                                       : timeline.PlayerOrientation(p,f)) * Mathf.Deg2Rad;
                    facing[p] = new Vector2(Mathf.Sin(yaw), Mathf.Cos(yaw));
                    Vector2 xy = timeline.PlayerPosition(p, f);
                    for (int q = 0; q < p; q++)
                    {
                        if (facing[q].sqrMagnitude < .5f) continue;
                        Vector2 delta = timeline.PlayerPosition(q, f) - xy;
                        if (delta.sqrMagnitude > 1.5f || !Opponents(p, q)) continue;
                        float gap = delta.magnitude;
                        if (Vector2.Dot(facing[p], delta) < .2f * gap || Vector2.Dot(facing[q], delta) > -.2f * gap ||
                            Vector2.Dot(facing[p], facing[q]) > -.2f) continue;
                        Vector2 previous = timeline.PlayerPosition(q, f - span) - timeline.PlayerPosition(p, f - span);
                        if (previous.sqrMagnitude > 1.35f * 1.35f || Vector2.Dot(previous, delta) <= 0f) continue;
                        bool measured = true;
                        for (int i = f - span + 1; i < f; i++)
                            if (!Free(p, i) || !Free(q, i)) { measured = false; break; }
                        if (!measured) continue;
                        float score = 1.3f - gap + (partners[p * count + f - 1] == q + 1 ? .18f : 0);
                        if (score > best[p]) { choice[p] = q; best[p] = score; }
                        if (score > best[q]) { choice[q] = p; best[q] = score; }
                    }
                }
                for (int p = 0; p < n; p++)
                {
                    int q = choice[p];
                    if (q < 0 || q > p || choice[q] != p) continue;
                    int a = p * count + f, b = q * count + f;
                    partners[a] = q + 1;
                    partners[b] = p + 1;
                    blocks[a] = blocks[b] = Mathf.SmoothStep(0f, .94f, Mathf.InverseLerp(1.23f, .74f, Distance(p,q,f)));
                }
            }

            // A single fleeting overlap never becomes a block. Ease the hands
            // in and out over the measured span, also when assignments change.
            float fade = Mathf.Max(1f, .14f * timeline.FrameRate);
            for (int p = 0; p < n; p++)
            {
                int first = p * count, limit = first + count;
                while (first < limit)
                {
                    int last = first;
                    while (last + 1 < limit && partners[last + 1] == partners[first]) last++;
                    if (partners[first] > 0)
                        for (int i = first; i <= last; i++)
                        {
                            if (last - first < span) { partners[i] = 0; blocks[i] = 0; }
                            else blocks[i] *= Mathf.Clamp01(Mathf.Min(i - first + 1, last - i + 1) / fade);
                        }
                    first = last + 1;
                }
            }
        }

        public int BlockPartner(int player, float frame) =>
            partners[player * timeline.FrameCount + Mathf.RoundToInt(Mathf.Clamp(frame, 0f, timeline.LastFrame))] - 1;

        public float Block(int p, float frame)
        {
            frame = Mathf.Clamp(frame, 0, timeline.LastFrame);
            int a = Mathf.FloorToInt(frame), b = Mathf.Min(a + 1, timeline.FrameCount - 1);
            int row = p * timeline.FrameCount;
            float t = frame - a;
            if (partners[row + a] == partners[row + b]) return Mathf.Lerp(blocks[row + a], blocks[row + b], t);
            if (t == 0f) return blocks[row + a];
            int other = BlockPartner(p, frame);
            if (other < 0 || !Measured(p,frame) || !Measured(other,frame)) return 0f;
            // Release before changing partners, with a continuous zero at the midpoint.
            return t < .5f ? blocks[row + a] * (1 - 2 * t) : blocks[row + b] * (2 * t - 1);
        }

        internal const float Gravity = 10.73f; // yards per second squared

        // Countermovement before takeoff and shock absorption after landing
        // share the exact ground crossings of the parabolic flight.
        public float JumpCompression(int player, float frame)
        {
            if (jumpHeight <= 0f || player != timeline.Receiver || !timeline.PlayerObserved(player, frame)) return 0f;
            float t = (frame - timeline.Throw.End) / timeline.FrameRate;
            float grounded = Mathf.Abs(t) - Mathf.Sqrt(2f*jumpHeight / Gravity);
            if (grounded <= 0f) return 0f;
            float peak = t < 0f ? .11f : .08f;
            float duration = t < 0f ? .25f : .32f;
            return Mathf.SmoothStep(0f,1f,grounded / peak) *
                   Mathf.SmoothStep(1f,0f,(grounded-peak) / (duration-peak));
        }

        public float JumpHeight(int player, float frame)
        {
            if (jumpHeight <= 0f || player != timeline.Receiver) return 0f;
            float seconds = (frame - timeline.Throw.End) / timeline.FrameRate;
            return Mathf.Max(0f, jumpHeight - .5f * Gravity * seconds * seconds);
        }

        // Sample the bearing at approach and impact only. Steering every frame
        // flips the defender through 180 degrees as the two chest tracks cross.
        float Turn(int defender, float frame, float facing, bool landing)
        {
            Vector2 delta = timeline.PlayerPosition(runner, frame) - timeline.PlayerPosition(defender, frame);
            if (delta.sqrMagnitude < .09f) return 0f;
            float aim = Mathf.Atan2(delta.x, delta.y) * Mathf.Rad2Deg;
            float angle = Mathf.DeltaAngle(facing, aim);
            // Let a shoulder lead the wrap, leaving room for both helmets.
            float shoulder = landing ? Mathf.Atan2(.28f, delta.magnitude) * Mathf.Rad2Deg : 0f;
            return Mathf.Clamp(Mathf.MoveTowards(angle, 0f, shoulder), -55f, 55f);
        }

        /// <summary>Time since the start of a fall. A negative value means upright.
        /// The lead tackler drives through the wrap, the assist stays on their feet.</summary>
        public float Tackle(int player, float frame, float leadSeconds,
                            out float yaw, out float duration, out float wrap)
        {
            duration = Mathf.Max(.32f, leadSeconds);
            wrap = 0f;
            yaw = timeline.PoseFacing(player, frame);
            if (runner < 0 || (player != runner && !IsTackler(player))) return -1f;

            float rate = timeline.FrameRate;
            float start = FinishIndex - duration * rate;
            if (Lead >= 0) start = Mathf.Max(start, lead.First - .12f * rate);
            // Can't fall before taking possession, including a recovery in the pile.
            if (runner == timeline.Receiver) start = Mathf.Max(start, timeline.Throw.End);
            if (timeline.RecoveryIndex >= 0 && timeline.RecoveryIndex <= FinishIndex)
                start = Mathf.Max(start, timeline.RecoveryIndex);
            float down = FinishIndex;
            if (player != runner)
            {
                Engagement hit = player == Lead ? lead : assist;
                float engage = Mathf.SmoothStep(0f, 1f, 1f + (frame - hit.First) / (.25f * rate));
                float gap = Distance(player, runner, frame);
                float near = Pile ? Pressure(gap) : Mathf.InverseLerp(1.75f, 1f, gap);
                wrap = Measured(player,frame) && Measured(runner,frame)
                    ? engage * near * ContactWindow(player,runner,frame) : 0f;
                if (player != Lead)
                {
                    wrap *= Mathf.SmoothStep(1f, 0f, (frame - hit.Last) / (.28f * rate));
                    yaw += Turn(player, hit.First, timeline.PoseFacing(player, hit.First), false) * wrap;
                    return -1f;
                }
                // A defender who peeled away during the tackle lands earlier.
                start = Mathf.Max(hit.First, Mathf.Min(start + .05f * rate, hit.Last));
                down = Mathf.Min(down + .05f * rate, hit.Last + .32f * rate);
                yaw = timeline.PoseFacing(player, Mathf.Min(frame, start));
                float facing = timeline.PoseFacing(player, start);
                float approach = Turn(player, start, facing, false);
                float landing = hit.Last < FinishIndex ? approach : Turn(player, FinishIndex, facing, true);
                float follow = Mathf.InverseLerp(start, Mathf.Max(down, start + .32f * rate), frame);
                yaw += engage * Mathf.SmoothStep(approach, landing, follow);
            }
            else
            {
                yaw = timeline.PoseFacing(player, Mathf.Min(frame, start));
            }
            if (Pile)
            {
                // Face the measured meeting point before the carrier vanishes.
                // Leave the two skeletons on their own tracks. The offsets
                // put the lead shoulder alongside the runner's near shoulder.
                int stop = FinishIndex - Mathf.Max(1, Mathf.RoundToInt(.3f * rate));
                int other = player == runner ? Lead : runner;
                Vector2 line = timeline.PlayerPosition(other, stop) - timeline.PlayerPosition(player, stop);
                float approach = Mathf.Atan2(line.x, line.y) * Mathf.Rad2Deg;
                float angle = Mathf.Atan2(.24f, Mathf.Max(.35f,line.magnitude)) * Mathf.Rad2Deg;
                float steer = lead.First - .32f * rate;
                if (frame >= steer)
                {
                    float blend = Mathf.SmoothStep(0f, 1f, Mathf.InverseLerp(steer, down, frame));
                    yaw = Mathf.LerpAngle(timeline.PoseFacing(player, steer), approach + angle, blend);
                }
            }
            duration = Mathf.Max(.32f, (down - start) / rate);
            if (recovery >= 0 && frame >= recovery)
            {
                float rise = Mathf.InverseLerp(recovery, recovery + .8f * rate, frame);
                yaw = Mathf.LerpAngle(yaw, timeline.PoseFacing(player, frame), Mathf.SmoothStep(0f,1f,rise));
                wrap = 0;
                return rise >= 1f ? -1f : (duration + .24f) * (1f - rise);
            }
            return (frame - start) / rate;
        }
    }
}
