using System;
using System.IO;
using Hindsight.Data;
using Hindsight.Playback;
using UnityEngine;

namespace Hindsight.EditorTools
{
    /// <summary>Batch entry point: -executeMethod Hindsight.EditorTools.ReplayContactVerify.Run.</summary>
    public static class ReplayContactVerify
    {
        public static void Run()
        {
            string directory = Path.Combine(Application.streamingAssetsPath, "plays");
            int count = 0, tackles = 0, catches = 0, pairs = 0;
            foreach (string file in Directory.GetFiles(directory, "2022090800_*.json"))
            {
                var play = JsonUtility.FromJson<PlayData>(File.ReadAllText(file));
                if (play.simulated) continue;
                count++;
                var t = new PlayTimeline(play);
                Require(!t.Contact.Inferred && t.Contact.FinishIndex == t.TackleIndex,
                    play, "Inferred a finish on recorded data");
                for (int p = 0; p < t.Players.Length; p++)
                    for (float frame = t.SnapIndex; frame <= t.LastFrame; frame += .5f)
                    {
                        float pressure = t.Contact.Block(p, frame);
                        if (pressure <= 0f) continue;
                        int q = t.Contact.BlockPartner(p, frame);
                        Require(q >= 0 && t.Contact.BlockPartner(q, frame) == p &&
                            t.Players[p].club != t.Players[q].club && p != t.CarrierAt(frame) &&
                            t.PlayerObserved(p, frame) && t.PlayerObserved(q, frame) &&
                            Mathf.Abs(pressure - t.Contact.Block(q, frame)) < .001f,
                            play, "One-sided, missing or friendly blocking partner");
                        if (p > q || frame != Mathf.Floor(frame)) continue;
                        var first = t.Contact.ImpactAt(p, frame);
                        var other = t.Contact.ImpactAt(q, frame);
                        Vector2 target = t.PlayerPosition(q, frame);
                        Require(first.Blocking && other.Blocking && first.OutsideHands != other.OutsideHands &&
                            Mathf.Abs(first.Opponent.x - target.x) < .001f &&
                            Mathf.Abs(first.Opponent.z - target.y) < .001f,
                            play, "Both sets of hands missed the opposing pads");
                        pairs++;
                    }
                if (t.Throw.IsValid)
                {
                    Require(t.Passer >= 0, play, "Missing release");
                    for (float f = t.Throw.Start + .25f; f < t.Throw.End; f += .25f)
                        Require(t.BallHolderAt(f, 3f, out _) < 0, play, "Ball attached during flight");
                    if (play.passResult == "I")
                        Require(t.Receiver == -1 && t.IsBallDead(t.Throw.End), play, "Incomplete pass was caught");
                    else
                    {
                        catches++;
                        Require(t.Receiver >= 0 &&
                            t.BallHolderAt(t.Throw.End, 3f, out float grip) == t.Receiver && grip == 1f,
                            play, "Catch did not connect at arrival");
                    }
                }
                if (t.TackleIndex >= 0)
                {
                    tackles++;
                    int runner = t.TackledPlayer, lead = t.Contact.Lead;
                    Require(lead >= 0 && runner >= 0 && t.Players[runner].club != t.Players[lead].club,
                        play, "Unresolved tackle or friendly contact");
                    Require(t.CarrierAt(t.TackleIndex) == runner, play, "Carrier changed in the pile");
                    CheckFall(t, runner);
                    CheckFall(t, lead);
                    Require(t.Contact.Runner==runner && t.Contact.ContactFrame<=t.TackleIndex &&
                        t.Contact.Kind!=ReplayContact.FinishKind.None,play,"Missing paired finish");
                    foreach(int p in new[]{t.Contact.Support,t.Contact.Third})
                    {
                        if(!t.Contact.Joins(p)) continue;
                        float early=t.Contact.Tackle(p,t.SnapIndex,.5f,out _,out _,out _);
                        float late=t.Contact.Tackle(p,t.TackleIndex+t.FrameRate,.5f,out _,out float duration,out _);
                        Require(p!=runner && p!=lead && t.Players[p].club!=t.Players[runner].club &&
                            early<0 && late>=duration,play,"Invalid or unanimated pile participant");
                    }
                }
                if (t.FumbleIndex >= 0)
                {
                    for (int f = t.FumbleIndex; f < t.RecoveryIndex; f++)
                        Require(t.CarrierAt(f) < 0 && t.BallHolderAt(f, 3f, out _) < 0, play, "Fumble stuck to carrier");
                    Require(t.RecoveryIndex >= 0 && t.CarrierAt(t.RecoveryIndex) >= 0, play, "Lost recorded recovery");
                }
                switch (play.playId)
                {
                    case 56:
                        Require(t.Players[t.Contact.Lead].name == "Jalen Ramsey", play, "Unexpected tackler");
                        bool block = false;
                        for (int p = 0; p < t.Players.Length; p++)
                            for (int f = t.SnapIndex; f < t.Throw.Start; f++)
                                block |= t.Contact.Block(p, f) > .4f;
                        Require(block, play, "Line never engaged");
                        break;
                    case 896:
                    case 3304:
                        Require(t.Players[t.TackledPlayer].side == "defense", play, "Recovery assigned to offense");
                        break;
                    case 933:
                        Require(t.Players[t.TackledPlayer].name == "Cam Akers", play, "Runner lost in pile");
                        break;
                    case 2043:
                        Require(t.Players[t.TackledPlayer].name == "Devin Singletary" &&
                            t.Players[t.Contact.Lead].name == "Troy Hill", play, "Crossing blocker or late arrival selected");
                        break;
                    case 2688:
                        Require(t.Contact.JumpHeight(t.Receiver, t.Throw.End) > .2f &&
                            t.Contact.JumpHeight(t.Receiver, t.Throw.End + t.FrameRate) == 0f, play, "Invalid jump");
                        float groundTime = Mathf.Sqrt(2f*t.Contact.JumpHeight(t.Receiver,t.Throw.End)/10.73f);
                        Require(t.Contact.JumpCompression(t.Receiver, t.Throw.End) == 0f &&
                                t.Contact.JumpCompression(t.Receiver, t.Throw.End-(groundTime+.11f)*t.FrameRate) > .95f &&
                                t.Contact.JumpCompression(t.Receiver, t.Throw.End+(groundTime+.08f)*t.FrameRate) > .95f,
                                play,"Aerial catch has no load or landing");
                        break;
                    case 3214:
                        Require(t.Throw.Tip > t.Throw.Start && t.Throw.End > t.Throw.Tip &&
                            t.Players[t.Receiver].name == "Carlos Basham", play, "Deflection ended flight");
                        break;
                }
            }
            if (count != 115 || tackles != 90 || catches != 55)
                throw new Exception($"Unexpected 2022090800 coverage ({count} plays, {tackles} tackles, {catches} receptions)");
            if (pairs < 100) throw new Exception("Expected sustained reciprocal line contact");
            VerifySpacing();
            VerifyFootwork();
            VerifySnapAndOcclusion();
            VerifyBlocks();
            VerifySparseContact();
            VerifyFilmContact();
            VerifyPile();
            VerifyReviewedContact();
            VerifyFollow();
            Debug.Log($"[Hindsight] Replay contact checks passed on {count} plays, {tackles} tackles, {catches} receptions and {pairs} paired block samples.");
        }

        static void CheckFall(PlayTimeline t, int player)
        {
            float seconds = t.Contact.Tackle(player, t.TackleIndex, .5f, out float yaw, out float duration, out _);
            float before = t.Contact.Tackle(player, t.SnapIndex, .5f, out _, out _, out _);
            float seek = t.Contact.Tackle(player, t.TackleIndex, .5f, out float repeated, out _, out _);
            Require(before < 0f && seconds >= 0f && duration > 0f && seek == seconds && yaw == repeated,
                t.Play, "Fall timing changed after reverse seek");
            // Isolate the added turn from the measured body orientation. In a
            // crossing, the bearing to the runner can reverse in one sample.
            if (player != t.Contact.Lead) return;
            float start = t.TackleIndex - seconds * t.FrameRate;
            float previous = 0f;
            for (float f = t.TackleIndex - 2f * t.FrameRate; f <= t.LastFrame; f += .25f)
            {
                t.Contact.Tackle(player, f, .5f, out yaw, out _, out _);
                float correction = Mathf.DeltaAngle(t.PlayerOrientation(player, Mathf.Min(start, f)), yaw);
                Require(Mathf.Abs(correction - previous) < 14f, t.Play, "Defender snapped around mid-wrap");
                previous = correction;
            }
        }

        static void VerifyReviewedContact()
        {
            var film=FilmPass();
            film.frames[1].events=film.frames[4].events=null;
            var rush=new PlayTimeline(film);
            Require(rush.Contact.Inferred && rush.Contact.Runner==1 && rush.Contact.Lead==2 &&
                rush.Contact.FinishIndex==18,film,"Missed an uninterrupted observed run");
            film.frames[12].ball.carrierNflId=0;
            var before=new PlayTimeline(film);
            Require(before.Contact.Kind==ReplayContact.FinishKind.None &&
                before.Contact.ReviewError(1,0,16)!=null && before.Contact.ReviewError(1,2,16)==null,
                film,"Contact review admitted friendly contact or lost an observed opponent");
            film.reviewedTackle=(1,2,16);
            var t=new PlayTimeline(film);
            var c=t.Contact;
            Require(c.Reviewed && !c.Inferred && c.Runner==1 && c.Lead==2 &&
                c.ContactFrame==16 && c.FinishIndex==21 && t.TackledPlayer<0 &&
                c.Tackle(1,15,.5f,out _,out _,out _)<0 &&
                c.Tackle(1,22,.5f,out _,out float duration,out _)>=duration,film,"Bad tackle timeline");
            for(int i=0;i<t.FrameCount;i++)
                Require(t.CarrierAt(i)==before.CarrierAt(i) && t.EventAt(i)==before.EventAt(i) &&
                    t.PlayerPosition(1,i)==before.PlayerPosition(1,i),film,"Review rewrote evidence");
            film.frames[16].players[2].observed=false;
            Require(!new PlayTimeline(film).Contact.Reviewed,film,"Review followed a missing defender");
        }

        static void VerifyFilmContact()
        {
            // A pass, then a four-yard run and a stop alongside a closing defender.
            // Only the down pose may be inferred. Keep the source events intact.
            var play = FilmPass();
            var t = new PlayTimeline(play);
            Require(t.Contact.Inferred && t.Contact.FinishIndex == 18 && t.Contact.Lead == 2 &&
                t.TackleIndex == -1 && t.TackledPlayer == -1 && t.EventAt(t.LastFrame) == "pass_arrived" &&
                t.BallHolderAt(t.LastFrame, 3f, out _) == 1, play, "Inferred finish changed the film evidence");
            float down = t.Contact.Tackle(1, t.LastFrame, .5f, out _, out float duration, out _);
            float lead = t.Contact.Tackle(2, t.LastFrame, .5f, out _, out float follow, out float wrap);
            Require(down >= duration + .24f && lead >= follow + .24f && wrap > .9f &&
                t.Contact.Tackle(1, t.Throw.End, .5f, out _, out _, out _) < 0f,
                play, "Inferred contact did not settle within the film");
            play.provenance = new PlayProvenance { mirrored = true };
            play.RestoreSourceOrientation();
            var mirrored = new PlayTimeline(play);
            Require(mirrored.Contact.FinishIndex == t.Contact.FinishIndex && mirrored.Contact.Lead == t.Contact.Lead,
                play, "Flipping the field changed contact");

            void Reject(Action<PlayData> change, string reason)
            {
                var sample = FilmPass();
                change(sample);
                var contact = new PlayTimeline(sample).Contact;
                Require(!contact.Inferred && contact.FinishIndex < 0 && contact.Lead < 0 &&
                    contact.Tackle(1, sample.frames.Length - 1, .5f, out _, out _, out _) < 0f,
                    sample, "False inferred contact on " + reason);
            }
            Reject(p => p.simulated = true, "model forecast");
            Reject(p => p.frames[21].events = new[] { "motion", "out_of_bounds" }, "out of bounds");
            Reject(p => p.frames[17].events = new[] { "touchdown" }, "score");
            Reject(p => p.frames[15].ball.carrierNflId = 0, "lost carrier");
            Reject(p => p.players[2].club = "A", "teammate");
            Reject(p => p.players[2].club = "?", "unknown team");
            Reject(p => p.frames[4].players[1].observed = false, "unseen arrival");
            Reject(p => { p.frames[1].players[0].trackingStatus = null; p.frames[1].players[0].observed = false; },
                "unverified release");
            Reject(p => p.frames[19].players[2].observed = false, "occluded defender");
            Reject(p => p.frames[21].players[1].observed = false, "lost receiver");
            Reject(p => p.frames[24].players[1].x += 3f, "runner broke free");
            Reject(p => { foreach (var frame in p.frames) frame.players[1].x = 51f; }, "standing pile");
            var interrupted = FilmPass();
            for (int f=0;f<3;f++) interrupted.frames[f].players[2].observed=false;
            for (int f=21;f<25;f++) interrupted.frames[f].players[1].observed=false;
            for (int f=7;f<9;f++) interrupted.frames[f].players[2].observed=false;
            var gaps=TrackingGap.Find(new PlayTimeline(interrupted));
            Require(gaps.Count==2 && gaps[0].Player==1 && gaps[0].First==21 && gaps[0].LoopOut==24 &&
                gaps[0].Measured==8 && gaps[1].First==7 && gaps[1].Stop==9, interrupted, "Gap review lost the target or counted a late entrance");
            interrupted.simulated=true;
            Require(TrackingGap.Find(new PlayTimeline(interrupted)).Count==0, interrupted, "Forecast shown as a tracking gap");
        }

        static PlayData PilePass()
        {
            var play = FilmPass();
            Array.Resize(ref play.players,4);
            play.players[3] = new PlayerInfo { nflId = 4, club = "B", side = "defense" };
            for (int f = 0; f < play.frames.Length; f++)
            {
                var frame = play.frames[f];
                Array.Resize(ref frame.players, 4);
                int approach = Mathf.Max(0,14-f);
                var target = frame.players[1];
                target.x = 51f - approach * .4f;
                frame.players[2].x = 52.62f + approach * .23f;
                frame.players[3] = new PlayerState { nflId = 4, x = 50.1f, y = 21.52f + approach * .28f,
                    observed = true, trackingStatus = "tracked" };
                if (f > 16 && f < 22)
                {
                    frame.players[3].observed = false;
                    frame.players[3].trackingStatus = "interpolated";
                }
                if (f >= 4) frame.ball.x = target.x;
                if (f == 9 || f == 10 || f > 16)
                {
                    target.observed = false;
                    target.trackingStatus = f < 16 ? "interpolated" : f < 21 ? "predicted" : "last_known";
                }
            }
            return play;
        }

        static void VerifyPile()
        {
            var play = PilePass();
            var t = new PlayTimeline(play);
            var c = t.Contact;
            Require(c.Pile && c.Inferred && c.Lead == 2 && c.Support == 3 && c.FinishIndex >= 17 &&
                t.TackleIndex < 0 && t.TackledPlayer < 0 && t.EventAt(22) == "pass_arrived",
                play, "A two-defender stop failed or invented a measured event");
            var gaps = TrackingGap.Find(t);
            Require(gaps.Count == 3 && gaps[0].Player == 1 && gaps[0].First == 17 && gaps[0].LoopIn < 14 && gaps[0].LoopOut > c.FinishIndex,
                play, "Gap review did not include the pile and the approach");
            Require(c.ImpactAt(1, 16).Weight > .25f && c.ImpactAt(2, 16).Weight > .25f &&
                c.ImpactAt(1, 17).Weight == 0 && c.ImpactAt(2, 17).Weight == 0 &&
                !t.PlayerObserved(1, 18) && t.CarrierAt(18) == 1, play, "Unseen arms or an invented observation in the pile");
            Require(c.PoseImpact(2,16).Weight==0 && c.PoseImpact(2,15.99f).Weight<.001f &&
                c.PoseImpact(2,16.01f).Weight==0, play, "A wrap popped off the last measured frame.");
            float lead = c.Tackle(2,22,.5f,out float yaw,out float duration,out float wrap);
            float runner = c.Tackle(1,22,.5f,out float runnerYaw,out float fall,out _);
            Require(lead >= duration && runner >= fall && wrap == 0 &&
                Mathf.Abs(Mathf.DeltaAngle(yaw,runnerYaw)) > 125f, play, "The pair failed to meet or settle");
            c.Tackle(2,14,.5f,out _,out _,out _);
            c.Tackle(2,22,.5f,out float repeated,out _,out _);
            Require(Mathf.Abs(Mathf.DeltaAngle(yaw, repeated)) < .001f, play, "Pile changed on a reverse seek");

            void Reject(Action<PlayData> change, string reason)
            {
                var sample = PilePass();
                change(sample);
                var contact = new PlayTimeline(sample).Contact;
                Require(!contact.Inferred && contact.Lead < 0 && contact.Support < 0,
                    sample, "False pile from " + reason);
            }
            Reject(p => p.players[3].club = "A", "one opponent");
            Reject(p => p.frames[19].ball.carrierNflId = 0, "a lost carrier");
            Reject(p => p.frames[22].players[1].x += 2, "a broken tackle");
            Reject(p => p.frames[20].players[2].observed = false, "a disappearing primary defender");
            Reject(p => p.frames[21].events = new[] { "out_of_bounds" }, "a sideline exit");
            Reject(p => { foreach (var f in p.frames) f.players[3].x = 55f; }, "a near miss");
            Reject(p => { foreach (var f in p.frames) f.players[2].x = 52.62f; }, "a stationary defender");
            Reject(p => { foreach (var f in p.frames) f.players[3].y = 20f; }, "a non-closing defender");

            // Interpolation across a merged silhouette can move faster
            // than either measured endpoint. Both defenders must still be
            // there when the runner is visible again.
            var merged = PilePass();
            for (int i=17; i<=24; i++)
            {
                var frame = merged.frames[i];
                var receiver = frame.players[1];
                receiver.x = 51f + (i-16)*.44f;
                if (i==19) receiver.x+=.1f;
                receiver.observed = i==22;
                receiver.trackingStatus = i<22 ? "interpolated" : i==22 ? "tracked" : "predicted";
                frame.ball.x = receiver.x;
                if (i>=22) frame.players[3].x = 52.8f;
            }
            Require(new PlayTimeline(merged).Contact.Pile, merged, "Lost a measured reunion to predicted drift");
            merged.frames[24].players[1].observed = true;
            merged.frames[24].players[1].trackingStatus = "tracked";
            Require(!new PlayTimeline(merged).Contact.Inferred, merged, "Ignored a measured escape");
            merged.frames[24].players[1].observed = false;
            merged.frames[24].players[1].trackingStatus = "predicted";
            merged.frames[24].players[2].observed = false;
            Require(!new PlayTimeline(merged).Contact.Inferred, merged, "Extended the finish without a defender");
        }

        static void VerifyFollow()
        {
            var play = FilmPass();
            void Omit(int f)
            {
                var frame = play.frames[f];
                frame.players = new[] { frame.players[0], frame.players[2] };
            }
            Omit(0); Omit(10); Omit(11);
            for (int f = 15; f < 24; f++) Omit(f);
            var t = new PlayTimeline(play);
            Require(t.FollowAt(1,0,out _,out _) == PlayTimeline.FollowEvidence.Waiting,
                play,"Camera assigned an unseen identity");
            var quality = t.FollowAt(1,10.5f,out var anchor,out _);
            var midpoint = (t.PlayerPosition(1,9) + t.PlayerPosition(1,12)) * .5f;
            Require(quality == PlayTimeline.FollowEvidence.Estimated && Vector2.Distance(anchor,midpoint) < .001f &&
                !t.PlayerVisible(1,10) && !t.PlayerObserved(1,10) && t.CarrierAt(10) < 0,
                play,"Short camera gap changed a position or possession");
            Require(t.FollowAt(1,20,out var hold,out _) == PlayTimeline.FollowEvidence.LastSeen &&
                hold == t.PlayerPosition(1,14) && t.FollowAt(1,24,out _,out _) == PlayTimeline.FollowEvidence.Tracked,
                play,"Long camera gap jumped to a new player or failed to rejoin");
            play.frames[12].players[1].x += 20;
            Require(new PlayTimeline(play).FollowAt(1,11,out _,out _) == PlayTimeline.FollowEvidence.LastSeen,
                play,"Camera crossed the field for an implausible reacquisition");
            var pile = new PlayTimeline(PilePass());
            Require(pile.FollowAt(1,17,out _,out _) == PlayTimeline.FollowEvidence.Estimated &&
                pile.FollowAt(1,22,out _,out _) == PlayTimeline.FollowEvidence.LastSeen,
                play,"Camera silently promoted an estimated player to a sighting");
        }

        static void VerifySpacing()
        {
            foreach(int rate in new[] { 10, 25, 60 })
            foreach(bool estimate in new[] { false, true })
            {
                var play=new PlayData {
                    clipName="crossing",frameRate=rate,snapFrameId=1,
                    players=new[] {
                        new PlayerInfo { nflId=11, club="A", side="offense" },
                        new PlayerInfo { nflId=22, club="A", side="offense" },
                        new PlayerInfo { nflId=33, club="B", side="defense" }
                    },
                    frames=new FrameData[rate+1]
                };
                for(int k=0;k<=rate;k++)
                {
                    float x=4*(k/(float)rate-.5f);
                    play.frames[k]=new FrameData { frameId=k+1, players=new[] {
                        new PlayerState { nflId=11,x=51+x,y=20,o=90,observed=true },
                        new PlayerState { nflId=22,x=51-x,y=20,o=270,observed=!estimate,
                            trackingStatus=estimate ? "estimated":"tracked" },
                        new PlayerState { nflId=33,x=51,y=28,o=270,observed=true }
                    }};
                }
                var t=new PlayTimeline(play);
                var mid=t.BodyOffset(1,rate*.5f);
                for(int k=0;k<=120;k++)
                {
                    float f=k*rate/120f;
                    var a=t.BodyOffset(0,f);
                    var b=t.BodyOffset(1,f);
                    var delta=t.PlayerPosition(0,f)-t.PlayerPosition(1,f);
                    Require((delta+new Vector2(a.X-b.X,a.Y-b.Y)).magnitude>.53f,play,
                        "Two free runners walked through one another");
                    Require(!estimate || a.LengthSquared()==0,play,"Estimate pushed a measured player");
                    Require(a.Length()<=.381f && b.Length()<=(estimate ? .981f : .381f),play,
                        "Contact correction left its allowed radius");
                    Require(t.BodyOffset(2,f).LengthSquared()==0 && t.Contact.Block(0,f)==0,play,
                        "Distant opponent or crossing teammate created pressure");
                }
                Require(t.BodyOffset(1,rate*.5f)==mid &&
                    (t.PlayerPosition(0,rate*.5f)-t.PlayerPosition(1,rate*.5f)).magnitude<.001f,
                    play,"Seeking changed the crossing or overwrote raw positions");
            }
        }

        static PlayData FilmPass()
        {
            var play = new PlayData
            {
                clipName = "contact", snapFrameId = 1, frameRate = 10,
                players = new[]
                {
                    new PlayerInfo { nflId = 1, club = "A", side = "offense" },
                    new PlayerInfo { nflId = 2, club = "A", side = "offense" },
                    new PlayerInfo { nflId = 3, club = "B", side = "defense" }
                },
                frames = new FrameData[25]
            };
            for (int i = 0; i < play.frames.Length; i++)
            {
                float x = 51f - .35f * Mathf.Max(0, 16 - i);
                play.frames[i] = new FrameData
                {
                    frameId = i + 1,
                    ball = new BallState { x = i < 4 ? 40f : x, y = 20, carrierNflId = i < 4 ? 1 : 2 },
                    players = new[]
                    {
                        new PlayerState { nflId = 1, x = 40f, y = 20f, trackingStatus = "tracked", observed = true },
                        new PlayerState { nflId = 2, x = x, y = 20f, trackingStatus = "tracked", observed = true },
                        new PlayerState { nflId = 3, x = 51.75f + .1f * Mathf.Max(0, 14 - i),
                            y = 20.05f, trackingStatus = "tracked", observed = true }
                    }
                };
            }
            play.frames[1].events = new[] { "pass_forward" };
            play.frames[4].events = new[] { "pass_arrived" };
            return play;
        }

        static void VerifySnapAndOcclusion()
        {
            var play=FilmPass();
            play.lineOfScrimmage=40;
            play.firstDownLine=50;
            for(int i=0;i<play.frames.Length;i++)
            {
                var frame=play.frames[i];
                frame.events=i==0 ? new[]{"ball_snap"} : null;
                frame.players[1].x=35;
                var end=frame.players[2];
                end.x=42;
                end.y=i<4 ? 24 : 25;
                end.observed=i<=4 || i>=20;
                end.trackingStatus=end.observed ? "tracked" : "estimated";
                end.observation=new SourceSample {nflId=3,x=42,y=i==4 ? 27.2f : end.y};
                long owner=i==0 ? 1 : 2;
                frame.ball=new BallState {x=i==0 ? 40 : 35,y=20,carrierNflId=owner,dataOrigin="carrier",
                    observation=new SourceSample {x=40-Mathf.Min(i,4)*1.25f,y=20,
                        carrierNflId=i>0 && i<4 ? 0 : owner,dataOrigin=i>0 && i<4 ? "interpolated" : "carrier"}};
            }
            var t=new PlayTimeline(play);
            Require(t.FilmSnapReceived==4 && t.BallPosition(2).x==37.5f &&
                t.CarrierAt(2)==-1 && t.BallHolderAt(1,3,out _)==-1 &&
                t.BallHolderAt(4,3,out float grip)==1 && grip==1,
                play,"The outer prediction swallowed the snap.");
            Require(!t.PlayerObserved(2,4) && t.PlayerObserved(2,3) && t.PlayerObserved(2,20) &&
                t.PlayerPosition(2,4).y<24.1f && play.frames[4].players[2].observed &&
                play.frames[4].players[2].observation.y==27.2f && play.frames[2].ball.x==35,
                play,"Occlusion correction changed source evidence or kept a teleport.");
            play.frames[2].ball.observation.dataOrigin="detected";
            play.frames[4].players[2].observation.y=24.9f;
            t=new PlayTimeline(play);
            Require(t.FilmSnapReceived==-1 && t.PlayerObserved(2,4) && t.PlayerPosition(2,4).y==25,
                play,"Motion cleanup overrode a plausible step or an optical ball.");
        }

        static void VerifyFootwork()
        {
            var play = FilmPass();
            var path = new[] { 43f, 43.4f, 44.2f, 44.6f, 44.3f, 44.2f };
            for (int f = 0; f < path.Length; ++f) play.frames[f].players[1].x = path[f];
            var t = new PlayTimeline(play);
            for (int f = 0; f < path.Length-1; ++f)
            {
                Require(t.PlayerPosition(1, f).x == path[f], play, "Measured root changed");
                for (int k = 1; k < 20; ++k)
                {
                    float x = t.PlayerPosition(1, f+k*.05f).x;
                    Require(x >= Mathf.Min(path[f], path[f+1])-.0001f &&
                            x <= Mathf.Max(path[f], path[f+1])+.0001f, play, "Root overshot cut");
                }
            }
            Require(Mathf.Abs(t.PlayerPosition(1, 3.01f).x-path[3]) < .0003f &&
                    Mathf.Abs(t.PlayerPosition(1, 2.99f).x-path[3]) < .0003f, play, "No braking at reversal");
            play.frames[3].players[1].trackingStatus = "last_known";
            play.frames[3].players[1].observed = false;
            t = new PlayTimeline(play);
            Require(Mathf.Abs(t.PlayerPosition(1,2.5f).x-44.4f) < .0001f,play,"Smoothed through missing evidence");
        }

        static void VerifyBlocks()
        {
            var play = FilmPass();
            foreach (var frame in play.frames)
            {
                frame.events = null;
                frame.ball = new BallState { x = 40f, y = 20f, carrierNflId = 1 };
                frame.players[1].x = 50f;
                frame.players[1].o = 90f;
                frame.players[2].x = 50.8f;
                frame.players[2].o = 270f;
            }
            var contact = new PlayTimeline(play).Contact;
            Require(contact.Block(1, 8.5f) > .75f && contact.BlockPartner(2, 8.5f) == 1,
                play, "A measured double brace never set");
            play.frames[8].players[2].trackingStatus = "predicted";
            play.frames[8].players[2].observed = false;
            contact = new PlayTimeline(play).Contact;
            Require(contact.Block(1, 8) == 0f && !contact.ImpactAt(2,8).Blocking &&
                contact.Block(1, 15) > .75f, play, "A missing row sustained a block or prevented re-engagement");
            for (int f = 0; f < play.frames.Length; f++)
                play.frames[f].players[2].x = 50.5f + (12 - f) * .8f;
            contact = new PlayTimeline(play).Contact;
            for (int f = 0; f < play.frames.Length; f++)
                Require(contact.Block(1,f) == 0f, play, "A crossing became a block");
        }

        static void VerifySparseContact()
        {
            var play = new PlayData
            {
                clipName = "sparse", snapFrameId = 1,
                players = new[] { new PlayerInfo { nflId = 1, club = "A" }, new PlayerInfo { nflId = 2, club = "B" } },
                frames = new[] { new FrameData
                {
                    frameId = 1, @event = "first_contact", events = new[] { "first_contact", "tackle" },
                    ball = new BallState { x = 50, y = 20, carrierNflId = 1 },
                    players = new[] { new PlayerState { nflId = 1, x = 50, y = 20 },
                        new PlayerState { nflId = 2, x = 50.2f, y = 20, trackingStatus = "estimated" } }
                } }
            };
            var t = new PlayTimeline(play);
            Require(t.TackledPlayer == 0 && t.Contact.Lead == -1, play, "Estimated defender invented contact");
            play.frames[0].ball = new BallState();
            play.provenance = new PlayProvenance { mirrored = true };
            play.RestoreSourceOrientation();
            t = new PlayTimeline(play);
            Require(t.TackledPlayer < 0 && !t.BallVisible(0), play, "Mirrored empty ball invented contact");

            // Explicit video IDs can persist over a pass. Events supersede stale IDs,
            // including when the release or outcome is not first in the events list.
            play.frames = new FrameData[5];
            for (int i = 0; i < play.frames.Length; i++)
                play.frames[i] = new FrameData
                {
                    frameId = i + 1, ball = new BallState { x = 50 + i, y = 20, carrierNflId = 1 },
                    players = new[] { new PlayerState { nflId = 1, x = 50, y = 20 } }
                };
            play.frames[1].events = new[] { "motion", "pass_forward" };
            play.frames[3].events = new[] { "pass_arrived", "pass_outcome_incomplete" };
            t = new PlayTimeline(play);
            Require(t.Throw.IsValid && t.CarrierAt(1.5f) == -1 && t.IsBallDead(3f) &&
                t.BallHolderAt(4, 3, out _) == -1, play, "Stale video ID captured a thrown ball");
        }

        static void Require(bool valid, PlayData play, string message)
        {
            if (!valid) throw new Exception($"Play {play.playId}: {message}");
        }
    }
}
