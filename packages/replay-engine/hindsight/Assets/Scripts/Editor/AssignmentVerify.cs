using System;
using System.IO;
using Hindsight.Data;
using Hindsight.Playback;
using UnityEngine;

namespace Hindsight.EditorTools
{
    /// <summary>Batch entry point: -executeMethod Hindsight.EditorTools.AssignmentVerify.Run.</summary>
    public static class AssignmentVerify
    {
        public static void Run()
        {
            string root = Path.Combine(Path.GetTempPath(), "hindsight-assignments-" + Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(root);
            try
            {
                var original = Clip();
                var edits = new CoachAssignments(original, root);
                var otherWindow = new CoachAssignments(original, root);
                Check(!edits.CanUndo && !edits.Undo(), "Empty undo");
                Check(edits.Number(0, 22), "Jersey matching an opponent is valid");
                Check(!otherWindow.Number(0, 41), "Stale editor overwrote newer edits");
                Check(!edits.Number(1, 22) && !edits.Number(1, 100), "Invalid jersey accepted");
                Check(edits.Number(0, 0) && edits.View.players[0].DisplayNumber == 0, "Jersey zero");
                Check(edits.Number(0, null) && edits.View.players[0].DisplayNumber == -1, "Number reset");
                Check(edits.Undo() && edits.View.players[0].DisplayNumber == 0 && edits.Undo(),
                    "Reset and update should both be undoable");
                Check(!edits.Swap(0, 2, 15) && !edits.Swap(0, 0, 15), "Invalid pair");
                Check(!edits.Swap(0, 1, 20) && !edits.Swap(0, 1, -1), "Missing or estimated crossing");
                Check(edits.Swap(0, 1, 15) && edits.Count == 2, "Swap failed");
                Check(original.players[0].DisplayNumber == -1 && original.frames[15].players[0].nflId == 100 &&
                    original.frames[15].ball.carrierNflId == 100, "Changed the original evidence");

                var replay = new PlayTimeline(edits.View);
                Check(replay.CarrierAt(14) == 0 && replay.CarrierAt(15) == 1 && replay.CarrierAt(14) == 0,
                    "Possession or reverse seek lost the crossing boundary");
                Check(replay.PlayerPosition(0, 22).x == original.frames[22].players[1].x &&
                    replay.PlayerPosition(0, 14).x == original.frames[14].players[0].x &&
                    !replay.PlayerObserved(0,20) && replay.PlayerObserved(1,20),
                    "Track, crossing time or uncertainty was changed");
                Check(new CoachAssignments(Clip("another-video"), root).Count == 0, "Leaked across uploads");
                var otherClip = Clip();
                otherClip.clipName = "another-clip";
                Check(new CoachAssignments(otherClip, root).Count == 0, "Leaked across clips");

                // Fresh detector IDs and a window that starts one sample later.
                var updated = Clip(offset: 1);
                Array.Reverse(updated.players);
                updated.players[2].trackId = "p01";
                updated.players[1].trackId = "p00";
                var remapped = new CoachAssignments(updated, root);
                Check(remapped.Conflict == null && remapped.View.players[2].DisplayNumber == 22 &&
                    remapped.View.frames[13].ball.carrierNflId == 200 && remapped.View.frames[14].ball.carrierNflId == 201,
                    "Did not reconnect source time and player sightings after reanalysis");

                var ambiguous = Clip();
                foreach (var frame in ambiguous.frames)
                {
                    frame.players[1].x = frame.players[0].x;
                    frame.players[1].y = frame.players[0].y;
                }
                var held = new CoachAssignments(ambiguous, root);
                Check(held.Conflict != null && held.View.players[0].DisplayNumber == -1 &&
                    held.View.frames[15].ball.carrierNflId == 100 && !held.Number(0, 44),
                    "Ambiguous changes were applied to the wrong identity");
                Check(held.Relink(1, -1, held.ReviewFrame) && held.View.players[1].DisplayNumber == 22 &&
                    held.NeedsPair, "Could not manually choose between overlapping tracks");
                held = new CoachAssignments(ambiguous, root);
                Check(held.View.players[1].DisplayNumber == 22, "Manual choice was not restored");
                ambiguous.frames[15].players[0].x += .03f;
                held = new CoachAssignments(ambiguous, root);
                Check(held.Reviewable && !held.NeedsPair && held.View.players[1].DisplayNumber == -1,
                    "A manual choice followed a recycled ID onto changed evidence");
                Check(held.Undo(), "Could not undo the explicit choice");
                var duplicate = Clip();
                duplicate.players[1].jerseyNumber = 22;
                Check(new CoachAssignments(duplicate, root).Conflict != null, "Missed a new jersey conflict");

                var reopened = new CoachAssignments(Clip(), root);
                Check(reopened.Count == 2 && reopened.View.frames[15].ball.carrierNflId == 101, "Lost saved changes");
                Check(reopened.Undo() && reopened.View.frames[15].ball.carrierNflId == 100 &&
                    reopened.View.players[0].DisplayNumber == 22, "Undo changed an unrelated assignment");
                Check(reopened.Undo() && new CoachAssignments(Clip(), root).Count == 0, "Undo did not persist");
                // A changed path holds a jersey and a later swap. Reconnect
                // each at source time without losing the independent last edit.
                string review = Path.Combine(root, "review");
                var pending = new CoachAssignments(Clip(), review);
                Check(pending.Number(0, 31, 12) && pending.Swap(0, 1, 15) &&
                    pending.Number(2, 82, 21), "Could not stage review");
                var changed = Clip(offset: 1);
                foreach (var f in changed.frames) f.players[0].y += 3;
                pending = new CoachAssignments(changed, review);
                Check(pending.Reviewable && !pending.NeedsPair && pending.ReviewFrame == 11 &&
                    pending.View.players[2].DisplayNumber == 22, "Wrong held edit or time");
                Check(!pending.Relink(2, -1, 11) && !pending.Relink(1, -1, 19) &&
                    pending.Relink(0, -1, 11) && pending.View.players[0].DisplayNumber == 31,
                    "Relink must respect team and observation");
                Check(pending.NeedsPair && pending.ReviewFrame == 14 && !pending.Relink(0, 1, 19) &&
                    pending.Relink(0, 1, 14) && !pending.Reviewable && pending.View.players[2].DisplayNumber == 82 &&
                    pending.View.frames[14].ball.carrierNflId == 201, "Swap review lost the held suffix");
                pending = new CoachAssignments(changed, review);
                Check(pending.Undo() && pending.NeedsPair && pending.Skip() && pending.Count == 2 &&
                    !pending.Reviewable && pending.View.players[2].DisplayNumber == 82 &&
                    pending.View.frames[14].ball.carrierNflId == 200, "Skip removed unrelated edits");
                pending = new CoachAssignments(changed, review);
                Check(pending.Undo() && pending.NeedsPair && pending.Undo() && pending.ReviewFrame == 11 &&
                    pending.Count == 3 && pending.View.players[0].DisplayNumber == -1,
                    "Review undo did not restore exact edits");
                original.simulated = true;
                Check(!CoachAssignments.Eligible(original), "Editable simulation");
                original.simulated = false;
                original.sourceVideo.videoId = "";
                Check(!CoachAssignments.Eligible(original), "Unidentified upload accepted edits");
                VerifyTackle(root);
                Debug.Log("[Hindsight] Player assignment checks passed.");
            }
            finally { Directory.Delete(root, true); }
        }

        static void VerifyTackle(string root)
        {
            var film=Clip("tackle-review");
            foreach(var frame in film.frames) frame.players[2].x=37.2f;
            var original=JsonUtility.ToJson(film);
            var edits=new CoachAssignments(film,root);
            Check(!edits.Tackle(0,2,6) && !edits.Tackle(0,1,14) && !edits.Tackle(2,0,23),
                "Remote, friendly or reversed tackle accepted");
            Check(edits.Tackle(0,2,21) && edits.UndoLabel=="Undo tackle", "Tackle was not saved");
            var loaded=new CoachAssignments(film,root);
            var replay=new PlayTimeline(loaded.View);
            Check(replay.Contact.Reviewed && !replay.Contact.Inferred && replay.Contact.Runner==0 &&
                replay.Contact.Lead==2 && replay.Contact.ContactFrame==21 && replay.TackleIndex<0 &&
                JsonUtility.ToJson(film)==original && !film.reviewedTackle.HasValue,
                "Tackle review changed an observation or lost the pair on reopening");
            Check(!loaded.Swap(0,1,15) && loaded.Undo() &&
                new PlayTimeline(new CoachAssignments(film,root).View).Contact.FinishIndex<0,
                "Swap silently moved contact to the wrong player or undo left a takedown");
            film.frames[24].events=new[]{"out_of_bounds"};
            Check(!loaded.Tackle(0,2,21),"Tackle overwrote a sideline exit");
        }

        static PlayData Clip(string video = "original-video", int offset = 0)
        {
            var play = new PlayData
            {
                clipName = "same-clip", frameRate = 10, snapFrameId = 6,
                sourceVideo = new SourceVideo { videoId = video, startSeconds = 42 + offset / 10.0, snapSeconds = .5 },
                frames = new FrameData[31], players = new PlayerInfo[3]
            };
            int id = offset == 0 ? 100 : 200;
            for (int i = 0; i < 3; i++) play.players[i] = new PlayerInfo
            {
                nflId = id + i, club = i < 2 ? "A" : "B", trackId = "p0" + i,
                side = i < 2 ? "offense" : "defense", jerseyNumber = i == 2 ? 22 : 0
            };
            for (int i = 0; i < play.frames.Length; i++)
            {
                int t = i + offset;
                float x = 31f + .26f * t;
                play.frames[i] = new FrameData
                {
                    frameId = i + 1, @event = i == 5 ? "ball_snap" : "",
                    ball = new BallState { x = x, y = 20f, carrierNflId = id },
                    players = new[]
                    {
                        new PlayerState { nflId = id, x = x, y = 20f, trackingStatus = "tracked", observed = true },
                        new PlayerState { nflId = id+1, x = 39f - .26f*t, y = 20.3f,
                            trackingStatus = t == 20 ? "interpolated" : "tracked", observed = t != 20 },
                        new PlayerState { nflId = id+2, x = 45f, y = 20f, trackingStatus = "tracked", observed = true }
                    }
                };
            }
            return play;
        }

        static void Check(bool valid, string message)
        {
            if (!valid) throw new Exception("Player assignments: " + message);
        }
    }
}
