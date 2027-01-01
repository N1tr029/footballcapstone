using System;
using System.Collections.Generic;
using System.IO;
using Hindsight.Data;
using UnityEngine;

namespace Hindsight.Playback
{
    /// <summary>
    /// Local corrections for one original video clip. Track IDs can be recycled
    /// when tracking runs again, so save a few sightings in source-video time.
    /// Replay the journal on a private copy, never on PlayLoader's evidence.
    /// </summary>
    public sealed class CoachAssignments
    {
        [Serializable] sealed class Journal
        {
            public int version;
            public string video, clip;
            public List<Edit> edits = new();
            public List<Decision> decisions = new();
        }
        [Serializable] sealed class Decision
        {
            public int index, count;
            public bool skipped;
            public Edit previous;
        }
        [Serializable] sealed class Edit
        {
            public string action;
            public Subject player, partner;
            public int number;
            public float seconds;
            public bool timed;
        }
        [Serializable] sealed class Subject
        {
            public string track, club, confirmed;
            public List<Sighting> points = new();
        }
        [Serializable] sealed class Evidence
        {
            public PlayerInfo[] players;
            public FrameData[] frames;
            public float origin, rate;
        }
        [Serializable] struct Sighting { public float seconds, x, y; }

        readonly PlayData original;
        readonly string file;
        readonly float origin, rate;
        Journal journal;
        string saved, evidence;
        // A coach can explicitly choose between near-identical paths. That
        // choice is valid only on the exact tracked roster and samples they
        // inspected. Another run must pass the usual independent path match.
        string EvidenceId => evidence ??= Hash128.Compute(JsonUtility.ToJson(
            new Evidence { players = original.players, frames = original.frames, origin = origin, rate = rate })).ToString();
        bool locked;
        public PlayData View { get; private set; }
        public string Error { get; private set; }
        public string Conflict { get; private set; }
        public int Count => journal.edits.Count;
        int held = -1;
        Decision Latest => journal.decisions.Count > 0 ? journal.decisions[^1] : null;
        public bool CanUndo => !locked && (Count > 0 || Latest != null);
        public bool Reviewable => !locked && held >= 0;
        public bool RelinkingTackle => Reviewable && journal.edits[held].action == "tackle";
        public bool NeedsPair => Reviewable && journal.edits[held].action is "swap" or "tackle";
        public int HeldCount => Reviewable ? Count - held : 0;
        public string HeldLabel
        {
            get
            {
                if (!Reviewable) return "";
                Edit edit = journal.edits[held];
                string action = RelinkingTackle ? "Tackled by" : NeedsPair ? "Swap" : edit.number < 0 ? "Reset" : $"#{edit.number}";
                return $"{action} · {edit.player.club} {edit.player.track}" + (NeedsPair ? $" + {edit.partner.track}" : "");
            }
        }
        public int ReviewFrame
        {
            get
            {
                if (!Reviewable) return -1;
                Edit edit = journal.edits[held];
                var points = edit.player.points;
                // Legacy jersey edits only recorded path sightings.
                float time = NeedsPair || edit.timed ? edit.seconds :
                    points.Count == 0 ? origin : points[points.Count / 2].seconds;
                return Mathf.Clamp(Index(time), 0, original.frames.Length - 1);
            }
        }
        public string UndoLabel
        {
            get
            {
                if (!CanUndo) return "Undo";
                if (Latest?.count == Count) return "Undo review";
                var last = journal.edits[Count - 1];
                return last.action == "tackle" ? "Undo tackle" : last.action == "swap" ? "Undo swap" : last.number < 0 ? "Undo reset" : $"Undo #{last.number}";
            }
        }
        public string Hint => locked ? Conflict : Reviewable ? "Local edits held · choose Review edit" :
            Count > 0 ? "Coach edits · local replay only" : "";

        public static bool Eligible(PlayData play) => play != null && play.IsFilm && !play.simulated &&
            !play.suggested && !play.reviewOnly && string.IsNullOrEmpty(play.scenario?.kind) &&
            !string.IsNullOrWhiteSpace(play.clipName) && play.frames?.Length > 0 &&
            play.players?.Length > 0 && (!string.IsNullOrWhiteSpace(play.sourceVideo?.videoId) ||
                play.clipName.StartsWith("example:", StringComparison.Ordinal));

        public CoachAssignments(PlayData source, string directory = null)
        {
            if (!Eligible(source)) throw new ArgumentException("Choose an original tracked video.");
            original = View = source;
            string video = string.IsNullOrEmpty(source.sourceVideo?.videoId) ? source.clipName : source.sourceVideo.videoId;
            journal = new Journal { version = 1, video = video, clip = source.clipName };
            rate = source.frameRate > 0 ? source.frameRate : 10f;
            int snap = Mathf.Max(0, Array.FindIndex(source.frames, f => f.frameId == source.snapFrameId));
            origin = source.sourceVideo?.Origin(snap, rate) ?? 0;
            directory ??= Path.Combine(Application.persistentDataPath, "PlayerAssignments");
            file = Path.Combine(directory, Hash128.Compute(video + "/" + source.clipName) + ".json");
            try
            {
                if (!File.Exists(file)) return;
                saved = File.ReadAllText(file);
                var parsed = JsonUtility.FromJson<Journal>(saved);
                if (parsed == null || parsed.version != 1 || parsed.video != video ||
                    parsed.clip != source.clipName || parsed.edits == null) throw new InvalidDataException();
                foreach (var edit in parsed.edits)
                    if (edit?.player?.points == null || edit.action is not ("number" or "swap" or "tackle") ||
                        (edit.action != "number" && edit.partner?.points == null))
                        throw new InvalidDataException();
                parsed.decisions ??= new();
                int available = parsed.edits.Count;
                for (int i = parsed.decisions.Count - 1; i >= 0; i--)
                {
                    var d = parsed.decisions[i];
                    if (d?.previous?.player?.points == null || d.index < 0 || d.count > available ||
                        d.index > d.count || (!d.skipped && d.index == d.count)) throw new InvalidDataException();
                    available = d.count + (d.skipped ? 1 : 0);
                }
                View = Rebuild(parsed.edits, out string conflict, out held);
                Conflict = conflict;
                journal = parsed;
            }
            catch (Exception e)
            {
                locked = true;
                Conflict = "Unreadable edits · file preserved";
                Debug.LogWarning("Could not read local player edits. " + e.Message);
            }
        }

        static PlayerState Row(PlayData play, int index, int frame)
        {
            long id = play.players[index].nflId;
            var rows = play.frames[frame].players;
            if (rows != null)
                foreach (var row in rows) if (row.nflId == id) return row;
            return null;
        }

        int Index(float seconds) => Mathf.RoundToInt((seconds - origin) * rate);
        bool InRange(int frame) => frame >= 0 && frame < original.frames.Length;
        bool Valid(int player) => player >= 0 && player < original.players.Length &&
            !string.IsNullOrWhiteSpace(original.players[player].trackId);

        Subject Capture(int index, bool reviewed = false)
        {
            PlayerInfo p = original.players[index];
            var result = new Subject { track = p.trackId, club = p.club, confirmed = reviewed ? EvidenceId : null };
            var sightings = new List<Sighting>();
            for (int f = 0; f < original.frames.Length; f++)
            {
                var row = Row(original, index, f);
                if (row?.PositionObserved != true) continue;
                sightings.Add(new Sighting { seconds = origin + f / rate, x = row.x, y = row.y });
            }
            int samples = Mathf.Min(9, sightings.Count);
            for (int i = 0; i < samples; i++)
                result.points.Add(sightings[i * (sightings.Count - 1) / Mathf.Max(1, samples - 1)]);
            return result;
        }

        // Match an entire path, not the single point where players overlap.
        // Withhold uncertain matches, even when the old pXX tag is still present.
        int Resolve(Subject subject)
        {
            if (subject?.points == null || subject.points.Count == 0) return -1;
            int best = -1;
            if (!string.IsNullOrEmpty(subject.confirmed) && subject.confirmed == EvidenceId)
            {
                for (int i = 0; i < original.players.Length; i++)
                    if (Valid(i) && original.players[i].club == subject.club && original.players[i].trackId == subject.track)
                    {
                        if (best >= 0) return -1;
                        best = i;
                    }
                return best;
            }
            float first = float.PositiveInfinity, second = float.PositiveInfinity;
            for (int p = 0; p < original.players.Length; p++)
            {
                if (!Valid(p) || original.players[p].club != subject.club) continue;
                int matches = 0;
                float total = 0f;
                foreach (var point in subject.points)
                {
                    int f = Index(point.seconds);
                    if (!InRange(f)) continue;
                    var row = Row(original, p, f);
                    if (row?.PositionObserved != true) continue;
                    float dx = row.x - point.x, dy = row.y - point.y;
                    float distance = Mathf.Sqrt(dx*dx + dy*dy);
                    if (!(distance <= 1.5f)) { matches = 0; break; }
                    matches++;
                    total += distance;
                }
                if (matches * 5 < subject.points.Count * 4) continue;
                if (matches < 3 && (subject.track != original.players[p].trackId || total > .01f)) continue;
                float score = total / matches;
                if (score < first) { second = first; first = score; best = p; }
                else second = Mathf.Min(second, score);
            }
            return first <= .8f && second - first > .25f ? best : -1;
        }

        public bool Number(int player, int? number, int frame = -1)
        {
            if (!Valid(player) || number is < 0 or > 99) return Reject("Use a jersey from 0 to 99");
            if (View.players[player].CoachNumber == number) return Reject("No jersey change");
            return Commit(new Edit { action = "number", player = Capture(player), number = number ?? -1,
                timed = InRange(frame), seconds = origin + frame / rate });
        }

        public bool HasNumberEdit(int player)
        {
            foreach (var edit in journal.edits)
                if (edit.action == "number" && Resolve(edit.player) == player) return true;
            return false;
        }

        public bool Swap(int player, int partner, int frame)
        {
            if (!Valid(player) || !Valid(partner) || partner == player || !InRange(frame))
                return Reject("Choose two different players");
            return Commit(new Edit { action = "swap", player = Capture(player), partner = Capture(partner),
                seconds = origin + frame / rate });
        }

        public bool Tackle(int runner, int defender, int frame)
        {
            if (!Valid(runner) || !Valid(defender) || runner == defender || !InRange(frame))
                return Reject("Pick the runner and an opponent");
            return Commit(new Edit { action = "tackle", player = Capture(runner, true),
                partner = Capture(defender, true), timed = true, seconds = origin + frame / rate });
        }

        public bool Relink(int player, int partner, int frame)
        {
            if (!Reviewable || !InRange(frame) || !Valid(player) ||
                Row(View, player, frame)?.PositionObserved != true) return Reject("Pick a tracked player");
            Edit old = journal.edits[held];
            if (original.players[player].club != old.player.club) return Reject("Choose the original team");
            if (NeedsPair && (!Valid(partner) || player == partner)) return Reject("Pick a tracked teammate");
            return Commit(new Edit { action = old.action, number = old.number, timed = true,
                seconds = origin + frame / rate, player = Capture(player, true),
                partner = NeedsPair ? Capture(partner, true) : null }, true);
        }

        public bool Skip() => Reviewable && Commit(null, true);
        public bool Undo() => CanUndo && Commit(null);
        bool Reject(string message) { Error = message; return false; }

        bool Commit(Edit next, bool review = false)
        {
            if (locked) return Reject(Conflict);
            if (!review && next != null && Conflict != null) return Reject(Conflict);
            var edits = new List<Edit>(journal.edits);
            var decisions = new List<Decision>(journal.decisions);
            if (review)
            {
                // Preserve the held suffix. Undo restores this exact edit, even
                // after reopening or making additional corrections.
                Edit before = edits[held];
                if (next == null) edits.RemoveAt(held);
                else edits[held] = next;
                decisions.Add(new Decision { index = held, previous = before, skipped = next == null, count = edits.Count });
            }
            else if (next == null && Latest?.count == Count)
            {
                if (Latest.skipped) edits.Insert(Latest.index, Latest.previous);
                else edits[Latest.index] = Latest.previous;
                decisions.RemoveAt(decisions.Count - 1);
            }
            else if (next == null) edits.RemoveAt(edits.Count - 1);
            else edits.Add(next);
            string pending = file + "." + Guid.NewGuid().ToString("N") + ".tmp";
            try
            {
                var view = Rebuild(edits, out string conflict, out int failed);
                if (conflict != null && next != null && (!review || failed <= held)) return Reject(conflict);
                var update = new Journal { version = 1, video = journal.video, clip = journal.clip, edits = edits, decisions = decisions };
                string json = JsonUtility.ToJson(update);
                Directory.CreateDirectory(Path.GetDirectoryName(file));
                if ((File.Exists(file) ? File.ReadAllText(file) : null) != saved)
                    return Reject("Edits changed · reopen clip");
                File.WriteAllText(pending, json);
                if (saved != null) File.Replace(pending, file, null);
                else File.Move(pending, file);
                journal = update;
                held = failed;
                saved = json;
                View = view;
                Error = null;
                Conflict = conflict;
                return true;
            }
            catch (Exception e)
            {
                Debug.LogWarning("Could not save player edits. " + e.Message);
                return Reject("Could not save this edit");
            }
            finally
            {
                try { if (File.Exists(pending)) File.Delete(pending); }
                catch (Exception e) when (e is IOException || e is UnauthorizedAccessException)
                { Debug.LogWarning("Could not remove temporary player edit. " + e.Message); }
            }
        }

        PlayData Rebuild(List<Edit> edits, out string conflict, out int failed)
        {
            failed = -1;
            conflict = null;
            if (edits.Count == 0) return original;
            var view = JsonUtility.FromJson<PlayData>(JsonUtility.ToJson(original));
            for (int i = 0; i < edits.Count; i++)
            {
                conflict = Apply(view, edits[i]);
                // A later edit may refer to an earlier swap. Hold the suffix
                // together until the coach resolves the conflicting change.
                if (conflict != null) { failed = i; break; }
            }
            return view;
        }

        string Apply(PlayData view, Edit edit)
        {
            int a = Resolve(edit.player);
            if (a < 0) return "Track changed after reanalysis";
            var player = view.players[a];
            if (edit.action == "number")
            {
                if (edit.number is < -1 or > 99) throw new InvalidDataException();
                int shown = edit.number < 0 ? player.jerseyNumber : edit.number;
                if (edit.number >= 0 || shown > 0)
                    foreach (var other in view.players)
                        if (player != other && other.club == player.club && other.DisplayNumber == shown)
                            return $"#{shown} already on {other.trackId}";
                player.CoachNumber = edit.number < 0 ? null : edit.number;
                return null;
            }
            if (edit.action is not ("swap" or "tackle")) throw new InvalidDataException();
            int b = Resolve(edit.partner);
            if (b < 0 || a == b) return "Track changed after reanalysis";
            if (edit.action == "tackle")
            {
                int at = Index(edit.seconds);
                var check = new PlayTimeline(view);
                string reason = check.Contact.ReviewError(a, b, at);
                if (reason != null) return reason;
                view.reviewedTackle = (a, b, at);
                return null;
            }
            if (string.IsNullOrWhiteSpace(player.club) || player.club == "?" || player.club == "unknown" ||
                player.club != view.players[b].club) return "Choose a teammate";
            int first = Index(edit.seconds);
            if (view.reviewedTackle is { } hit && first <= hit.frame &&
                (a == hit.runner || a == hit.defender || b == hit.runner || b == hit.defender))
                return "Undo the tackle before swapping";
            if (!InRange(first) || Row(view,a,first)?.PositionObserved != true ||
                Row(view,b,first)?.PositionObserved != true) return "Both must be tracked here";

            // Keep each sample, its uncertainty and the ball at the same spot.
            // Change only which identity owns that sample from this frame on.
            long left = player.nflId, right = view.players[b].nflId;
            for (int i = first; i < view.frames.Length; i++)
            {
                var frame = view.frames[i];
                if (frame.players != null)
                    foreach (var row in frame.players)
                    {
                        if (row.nflId == left) row.nflId = right;
                        else if (row.nflId == right) row.nflId = left;
                    }
                if (frame.ball?.carrierNflId == left) frame.ball.carrierNflId = right;
                else if (frame.ball?.carrierNflId == right) frame.ball.carrierNflId = left;
            }
            return null;
        }
    }
}
