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
        readonly Engagement lead, assist, third;
        readonly float jumpHeight;
        readonly int runner;

        /// <summary>A pose cue only. Never add an inferred finish to source events.</summary>
        public int FinishIndex { get; }
        public bool Inferred => FinishIndex >= 0 && timeline.TackleIndex < 0 && !Reviewed;
        public bool Reviewed { get; }
        public int Runner => runner;
        public bool Recovering => recovery >= 0;
        public int Lead => lead.Player;
        public int Support => assist.Player;
        public int Third => third.Player;
        public int ContactFrame => lead.First;
        public enum FinishKind { None, Drive, Chase, SideWrap, Group }
        public FinishKind Kind { get; }
        public bool Joins(int p) => p >= 0 && ((p == Support && assist.Joins) || p == Third);
        Engagement Hit(int p) => p == Third ? third : p == Support ? assist : lead;

        // Animation weights, distinct from observations. In a validated
        // pile we can finish the motion across an occlusion, but never turn
        // a guessed body into a fresh source of hits.
        internal float Connection(int defender,float frame,bool hands)
        {
            if (Runner<0 || defender<0 || (defender!=Lead && !Joins(defender))) return 0;
            var hit=Hit(defender);
            float rate=timeline.FrameRate;
            float contact=Mathf.Max(hit.First,FinishIndex-.61f*rate);
            float weight=Mathf.SmoothStep(0,1,(frame-contact+.13f*rate)/(.24f*rate));
            float end=Pile || Reviewed ? FinishIndex : Mathf.Min(hit.Last, FinishIndex);
            float letGo=Mathf.Min(end+.44f*rate,recovery>=0 ? recovery : float.PositiveInfinity);
            // Releasing a grip must not translate both grounded bodies.
            if (!Pile || hands || recovery>=0 && frame>=recovery)
            {
                if (Pile && !hands) letGo=recovery;
                weight*=Mathf.SmoothStep(1,0,(frame-letGo)/(.26f*rate));
            }
            if(!Pile && !Reviewed) weight*=ContactWindow(defender,Runner,frame);
            return weight;
        }

        internal bool Grounded(int player,float frame) => Pile && frame>=FinishIndex &&
            (player==Runner || IsTackler(player)) && (recovery<0 || frame<recovery);

        internal float Footprint(int player,float frame)
        {
            // Decelerate the rendered base into its landing, then hold the
            // entire footprint (track + spacing). A foot projected from a
            // prone body may still travel several feet after impact.
            if (!Pile || (player!=Runner && !IsTackler(player))) return frame;
            float rate=timeline.FrameRate;
            float span=.105f*rate;
            if (frame<=FinishIndex-span) return frame;
            float u=Mathf.Clamp01((FinishIndex+span-frame)/(2*span));
            float baseFrame=FinishIndex-span*u*u;
            return recovery<0 ? baseFrame : Mathf.SmoothStep(baseFrame,frame,(frame-recovery)/(.8f*rate));
        }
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
            Engagement hit = Hit(player);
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

        public bool IsTackler(int player) => player >= 0 && (player == Lead || player == Support || player == Third);

        struct Engagement
        {
            public int Player, First, Last;
            public float Score;
            public bool Joins;

            public static Engagement Empty => new() { Player = -1, First = -1, Last = -1 };
        }

        public ReplayContact(PlayTimeline play)
        {
            timeline = play;
            blocks = new float[play.Players.Length * play.FrameCount];
            partners = new int[blocks.Length];

            FinishIndex = play.TackleIndex;
            runner = play.TackledPlayer;
            lead = assist = third = Engagement.Empty;
            if (play.Play.reviewedTackle is { } call && ReviewError(call.runner, call.defender, call.frame) == null)
            {
                Reviewed = true;
                runner = call.runner;
                FinishIndex = Mathf.Min(play.FrameCount-1, call.frame + Mathf.Max(1,Mathf.RoundToInt(.48f*play.FrameRate)));
                lead = new Engagement { Player=call.defender, First=call.frame, Last=FinishIndex };
            }
            else if (runner >= 0)
            {
                for (int p = 0; p < play.Players.Length; p++)
                {
                    if (!Opponents(runner, p)) continue;
                    Engagement candidate = MeasureTackle(p, runner);
                    if (candidate.Score > lead.Score) { assist = lead; lead = candidate; }
                    else if (candidate.Score > assist.Score) assist = candidate;
                }
            }
            else if (play.TackleIndex < 0 && TryFilmFinish(out int carrier,out int finish, out Engagement defender, out Engagement support))
            {
                runner = carrier;
                FinishIndex = finish;
                lead = defender;
                assist = support;
                Pile = support.Player >= 0;
            }

            if (Lead >= 0 && runner >= 0)
            {
                // Require a second sustained approach into the SAME stop. A
                // nearby blocker or somebody jogging in after the whistle
                // must not inherit a takedown.
                Engagement second = Engagement.Empty, next = Engagement.Empty;
                for (int p=0; p<play.Players.Length; p++)
                {
                    if (p == Lead || !Opponents(runner,p)) continue;
                    var join = MeasureJoin(p);
                    if (join.Score > second.Score) { next=second; second=join; }
                    else if (join.Score > next.Score) next=join;
                }
                if (Pile) { assist.Joins=true; third=second.Player==Support ? next : second; }
                else if (second.Player>=0) { assist=second; third=next; }
                Kind = SelectFinish();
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

        // A review is a replay direction, not a possession correction. A
        // missing ball is allowed, a conflicting known carrier is not.
        public string ReviewError(int ballCarrier,int defender,int at)
        {
            var t=timeline;
            if (!t.Play.IsFilm || t.Play.simulated || t.Play.suggested || t.Play.reviewOnly ||
                t.TackleIndex>=0 || at<t.SnapIndex || at>=t.FrameCount-1 ||
                ballCarrier<0 || defender<0 || ballCarrier>=t.Players.Length || defender>=t.Players.Length)
                return "Pick contact in live film";
            if (!Opponents(ballCarrier,defender)) return "Pick an opposing tackler";
            if (!SeenOnFilm(ballCarrier,at) || !SeenOnFilm(defender,at)) return "Both must be tracked here";
            if (Distance(ballCarrier,defender,at)>1.95f) return "Move closer to contact";
            if (t.Throw.IsValid && at<t.Throw.End || t.IsLoose(at) || t.IsBallDead(at))
                return "Select after possession";
            for (int i=t.SnapIndex;i<t.FrameCount;i++)
            {
                if (ThrowArc.HasAny(t.Play.frames[i],OtherEndings)) return "Conflicting play ending";
                if (i < at || i > at+.48f*t.FrameRate) continue;
                var owner=t.Play.frames[i].ball?.carrierNflId ?? 0;
                if (t.IsLoose(i) || owner!=0 && owner!=t.Players[ballCarrier].nflId)
                    return "Check ball carrier";
            }
            return null;
        }

        Engagement MeasureJoin(int p)
        {
            float rate=timeline.FrameRate;
            int min=Mathf.Max(2,Mathf.CeilToInt(.16f*rate));
            int first=Mathf.Max(timeline.SnapIndex,FinishIndex-Mathf.RoundToInt(.55f*rate));
            int last=FinishIndex;
            while(last>=first && (!Measured(p,last) || !Measured(runner,last) ||
                Distance(p,runner,last)>1.31f)) last--;
            if (last<first || last<FinishIndex-.2f*rate) return Engagement.Empty;
            int start=last;
            while(start>first && Measured(p,start-1) && Measured(runner,start-1) &&
                  Distance(p,runner,start-1)<1.46f) start--;
            if(last-start+1<min) return Engagement.Empty;
            int prior=Mathf.Max(timeline.SnapIndex,start-Mathf.RoundToInt(.43f*rate));
            if (!Measured(p,prior) || !Measured(runner,prior)) return Engagement.Empty;
            float gap=Distance(p,runner,last);
            float closure=Distance(p,runner,prior)-gap;
            Vector2 toward=timeline.PlayerPosition(runner,last)-timeline.PlayerPosition(p,prior);
            if(closure<.48f || toward.magnitude-gap<.27f || gap>1.18f) return Engagement.Empty;
            return new Engagement { Player=p,First=start,Last=last,Joins=true,
                Score=(last-start+1)/rate + 1.3f-gap + .12f*Mathf.Min(closure,3) };
        }

        FinishKind SelectFinish()
        {
            if (Joins(Support)) return FinishKind.Group;
            int at=lead.First;
            int earlier=Mathf.Max(timeline.SnapIndex,at-Mathf.Max(1,Mathf.RoundToInt(.36f*timeline.FrameRate)));
            Vector2 route=timeline.PlayerPosition(runner,at)-timeline.PlayerPosition(runner,earlier);
            if(route.magnitude<.4f)
            {
                float yaw=timeline.PoseFacing(runner,at)*Mathf.Deg2Rad;
                route=new Vector2(Mathf.Sin(yaw),Mathf.Cos(yaw));
            }
            Vector2 incoming=timeline.PlayerPosition(Lead,earlier)-timeline.PlayerPosition(runner,earlier);
            float front=Vector2.Dot(route.normalized,incoming.normalized);
            return front<-.43f ? FinishKind.Chase : front>.52f ? FinishKind.Drive : FinishKind.SideWrap;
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
        bool TryFilmFinish(out int receiver,out int finish, out Engagement defender, out Engagement support)
        {
            finish = -1;
            defender = support = Engagement.Empty;
            var play = timeline.Play;
            receiver = timeline.Receiver;
            if (!play.IsFilm || play.simulated || play.suggested || play.reviewOnly || play.passResult == "IN" ||
                !string.IsNullOrWhiteSpace(play.scenario?.kind) || timeline.FrameCount==0 ||
                timeline.DeadBallIndex >= 0 || timeline.FumbleIndex >= 0)
                return false;
            int possession=timeline.Throw.End;
            if(timeline.Throw.IsValid)
            {
                if(receiver<0 || timeline.Passer<0 || timeline.Passer==receiver ||
                    timeline.Players[receiver].club!=timeline.Players[timeline.Passer].club ||
                    !SeenOnFilm(timeline.Passer,timeline.Throw.Start) || !SeenOnFilm(receiver,possession))
                    return false;
            }
            else
            {
                // On a rush require the final uninterrupted, explicitly
                // identified carry. Never promote nearest-player guesses.
                possession=timeline.FrameCount-1;
                receiver=timeline.CarrierAt(possession);
                if(receiver<0 || (play.passResult!="R" && !string.IsNullOrEmpty(play.passResult))) return false;
                while(possession>timeline.SnapIndex && timeline.CarrierAt(possession-1)==receiver) possession--;
                for(int f=timeline.SnapIndex;f<possession;f++)
                    if(ThrowArc.HasAny(play.frames[f],OtherEndings) || ThrowArc.Has(play.frames[f],"pass_forward"))
                        return false;
            }
            if(timeline.Players[receiver].side!="offense") return false;
            long id = timeline.Players[receiver].nflId;
            for (int f = possession; f < timeline.FrameCount; f++)
                if (id == 0 || play.frames[f].ball?.carrierNflId != id ||
                    timeline.CarrierAt(f) != receiver || ThrowArc.HasAny(play.frames[f], OtherEndings))
                    return false;

            int second = Mathf.RoundToInt(timeline.FrameRate);
            int before = Mathf.Max(2, Mathf.CeilToInt(.2f * second));
            int after = Mathf.Max(3, Mathf.CeilToInt(.4f * second));
            int last = timeline.FrameCount - 1;
            int first = Mathf.Max(possession + second, last - 2 * second);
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
            return TryPileFinish(receiver, possession, out finish, out defender, out support);
        }

        // A target can disappear behind the two defenders at the end of a run.
        // A stationary extrapolated position is never sufficient. Require a
        // measured run, a measured deceleration, two independent closures and
        // an opponent who remains observed at the stop through the landing.
        // The pass, possession and negative-event checks above still apply.
        bool TryPileFinish(int receiver,int possession,out int finish, out Engagement primary, out Engagement secondary)
        {
            finish = -1;
            primary = secondary = Engagement.Empty;
            int last = timeline.FrameCount - 1;
            float rate = timeline.FrameRate;
            int approach = Mathf.Max(5, Mathf.RoundToInt(rate));
            int brake = Mathf.Max(2, Mathf.RoundToInt(.2f * rate));
            int settle = Mathf.Max(4, Mathf.RoundToInt(.65f * rate));
            int first = Mathf.Max(possession + approach, last - 6 * approach);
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
                    // A short extrapolation after a measured reappearance is
                    // relative to that sighting. It cannot by itself prove
                    // either an escape or a stop. Require the lead to stay.
                    if (joined && Distance(receiver,leadCandidate.Player,i) < 2.12f)
                    {
                        bool measured = SeenOnFilm(receiver,i);
                        bool tail = i > rejoined && !measured && i-rejoined <= .7f*rate &&
                            SeenOnFilm(leadCandidate.Player,i) &&
                            Vector2.Distance(point,timeline.PlayerPosition(receiver,rejoined)) < 1.2f;
                        float speed = Vector2.Distance(point,timeline.PlayerPosition(receiver,i-1))*rate;
                        if ((tail || Vector2.Distance(spot,point) < 3.2f) &&
                            speed < (i < rejoined && !measured ? 6f : 4.8f)) continue;
                    }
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
            Engagement hit = Hit(p);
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
        /// The lead drives the wrap. Joining defenders brace at different heights.</summary>
        public float Tackle(int player, float frame, float leadSeconds,
                            out float yaw, out float duration, out float wrap)
        {
            float timing = Kind switch {
                FinishKind.Chase => 1.16f, FinishKind.SideWrap => .94f, FinishKind.Drive => .85f, _ => 1f
            };
            duration = Mathf.Max(.32f, leadSeconds*timing);
            wrap = 0f;
            yaw = timeline.PoseFacing(player, frame);
            if (runner < 0 || (player != runner && !IsTackler(player))) return -1f;

            float rate = timeline.FrameRate;
            float start = FinishIndex - duration * rate;
            if (Lead >= 0) start = Mathf.Max(start, lead.First);
            // Can't fall before taking possession, including a recovery in the pile.
            if (runner == timeline.Receiver) start = Mathf.Max(start, timeline.Throw.End);
            if (timeline.RecoveryIndex >= 0 && timeline.RecoveryIndex <= FinishIndex)
                start = Mathf.Max(start, timeline.RecoveryIndex);
            float down = FinishIndex;
            if (player != runner)
            {
                Engagement hit = Hit(player);
                float engage = Mathf.SmoothStep(0f, 1f, 1f + (frame - hit.First) / (.25f * rate));
                float gap = Distance(player, runner, frame);
                float near = Pile ? Pressure(gap) : Mathf.InverseLerp(1.75f, 1f, gap);
                wrap = Measured(player,frame) && Measured(runner,frame)
                    ? engage * near * ContactWindow(player,runner,frame) : 0f;
                if (player != Lead)
                {
                    wrap *= Mathf.SmoothStep(1f, 0f, (frame - hit.Last) / (.28f * rate));
                    yaw += Turn(player, hit.First, timeline.PoseFacing(player, hit.First), false) * wrap;
                    if(!hit.Joins) return -1f;
                    start=Mathf.Max(hit.First,start+(player==Support ? .09f : .17f)*rate);
                    duration=Mathf.Max(.36f,(FinishIndex-start)/rate+.16f);
                    float set=timeline.PoseFacing(player,start);
                    float angle=set+Turn(player,hit.First,set,false);
                    yaw=Mathf.LerpAngle(timeline.PoseFacing(player,Mathf.Min(frame,start)),angle,engage);
                    if(recovery>=0 && frame>=recovery)
                    {
                        float rise=Mathf.SmoothStep(0,1,(frame-recovery)/(.8f*rate));
                        yaw=Mathf.LerpAngle(yaw,timeline.PoseFacing(player,frame),rise);
                        return rise>=1 ? -1f : duration*(1-rise);
                    }
                    return (frame-start)/rate;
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
                // Pass outside the near shoulder. At a small angle the two
                // helmets meet head-on and separation drives the runner back
                // out of the wrap as soon as their feet disappear.
                float angle = Mathf.Clamp(Mathf.Atan2(.55f, Mathf.Max(.35f,line.magnitude*.62f))
                    * Mathf.Rad2Deg,24f,42f);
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
