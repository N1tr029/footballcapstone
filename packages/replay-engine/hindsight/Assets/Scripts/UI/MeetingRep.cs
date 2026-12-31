using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using UnityEngine;

namespace Hindsight.UI
{
    [Serializable] public sealed class MeetingDrawing
    {
        [Serializable] public sealed class Line { public Color color; public Vector2[] points; }
        public int frame;
        public List<Line> lines = new();
    }

    // The upload and analysis identifiers can change. Meeting IDs belong to
    // this recording and this play, independent of a tracking run.
    [Serializable] public sealed class MeetingRep
    {
        public string id, gameId, recordingId, label, name, source, media;
        public string tags, positionGroup, down, distance, formation, concept, player, result;
        public string ballSpot, period, clock, margin;
        public Hindsight.Data.FilmRead filmRead;
        public string notes, prompt, answer, response, responsibility, rubric, grade;
        public string angleMedia, angleName, angleId;
        public float angleOffset, endOffset, angleFps;
        public int angleLastFrame;
        public List<MeetingDrawing> drawings = new();
        public string clip, corrections;
        public List<FilmMoment> moments = new();

        // Source frames are inclusive. Retain seconds for legacy installations.
        public float start, end, fps;
        public int speed, inFrame, outFrame, lastFrame;

        public bool Assigned => !string.IsNullOrWhiteSpace(responsibility) && !string.IsNullOrWhiteSpace(rubric);
        public bool HasAngle => !string.IsNullOrEmpty(angleMedia);
        public float AngleTime(float t) => t + Mathf.Lerp(angleOffset,endOffset,Mathf.InverseLerp(start,end,t));
        public float MainTime(float t) => Mathf.Lerp(start,end,Mathf.InverseLerp(start+angleOffset,end+endOffset,t));
        public MeetingRep Clone() => JsonUtility.FromJson<MeetingRep>(JsonUtility.ToJson(this));

        public void SetFrames(float rate, int last)
        {
            if (!(rate > 0f) || float.IsInfinity(rate) || last <= 0) throw new InvalidDataException("Video frame rate unavailable.");
            fps = rate;
            lastFrame = last;
            inFrame = Mathf.Clamp(Mathf.RoundToInt(start * fps),0,last);
            outFrame = Mathf.Clamp(Mathf.RoundToInt(end * fps),0,last);
            FromFrames();
        }
        public void FromFrames()
        {
            if (!(fps > 0) || float.IsInfinity(fps) || inFrame < 0 || outFrame <= inFrame || outFrame > lastFrame)
                throw new InvalidDataException("Choose two distinct frames inside the recording.");
            start = inFrame / fps;
            end = outFrame / fps;
        }

        [Serializable] sealed class CorrectionHeader
        {
            public int version = 0;
            public string video = "", clip = "";
        }

        public void Check()
        {
            if (string.IsNullOrWhiteSpace(id) || string.IsNullOrWhiteSpace(recordingId) ||
                string.IsNullOrWhiteSpace(gameId) || string.IsNullOrEmpty(source) || string.IsNullOrWhiteSpace(label) ||
                !(start >= 0) || !(end > start) || float.IsInfinity(end) || speed < 0 || speed > 3)
                throw new InvalidDataException("Invalid play ID, label, speed or range.");
            CheckMedia(media);
            if (fps != 0) FromFrames();
            if (!string.IsNullOrWhiteSpace(grade) && !Assigned)
                throw new InvalidDataException("A grade requires the staff assignment and rubric.");
            if (HasAngle)
            {
                CheckMedia(angleMedia);
                if (string.IsNullOrWhiteSpace(angleId) || !(angleFps > 0) || float.IsInfinity(angleFps) || !(start + angleOffset >= 0) ||
                    !(end + endOffset <= (angleLastFrame + .5f) / angleFps) ||
                    !(end + endOffset - start - angleOffset >= .99f / angleFps))
                    throw new InvalidDataException("The aligned range must fit both camera angles.");
            }
            if (!string.IsNullOrEmpty(corrections))
            {
                var journal = JsonUtility.FromJson<CorrectionHeader>(corrections);
                if (journal == null || journal.version != 1 || string.IsNullOrWhiteSpace(clip) ||
                    journal.video != source || journal.clip != clip || !corrections.Contains("\"edits\""))
                    throw new InvalidDataException("The player corrections refer to a different clip.");
            }
            drawings ??= new List<MeetingDrawing>();
            moments ??= new List<FilmMoment>();
            if (drawings.Exists(d => d == null || d.lines == null || d.lines.Exists(l => l?.points == null)) ||
                moments.Exists(m => m == null || m.text == null))
                throw new InvalidDataException("A drawing or note was damaged.");
        }

        public static void CheckMedia(string value)
        {
            if (string.IsNullOrEmpty(value) || value != Path.GetFileName(value) ||
                !Guid.TryParse(Path.GetFileNameWithoutExtension(value), out _) ||
                Path.GetExtension(value).ToLowerInvariant() is not (".mp4" or ".m4v" or ".mov" or ".avi" or ".mkv" or ".webm"))
                throw new InvalidDataException("Invalid recording reference.");
        }

        public bool Matches(string query)
        {
            if (string.IsNullOrWhiteSpace(query)) return true;
            string all = string.Join(" ", new[]{id,gameId,recordingId,name,label,tags,positionGroup,down,distance,ballSpot,period,clock,margin,formation,concept,player,result,notes});
            foreach (var part in query.Split(new[]{' '},StringSplitOptions.RemoveEmptyEntries))
            {
                int colon = part.IndexOfAny(new[]{'=',':'});
                string key = colon < 1 ? "" : part.Substring(0,colon).ToLowerInvariant();
                string value = part.Substring(colon+1);
                string haystack = key switch
                {
                    "group" or "positiongroup" => positionGroup, "down" => down, "distance" => distance,
                    "spot" or "ballspot" => ballSpot, "quarter" or "period" => period, "clock" => clock, "margin" => margin,
                    "formation" => formation, "concept" => concept, "player" => player, "result" => result,
                    "tags" or "tag" => tags, "game" => gameId, "id" => id, _ => all
                };
                if (key is "down" or "distance")
                {
                    if (!string.Equals(haystack,value,StringComparison.OrdinalIgnoreCase)) return false;
                }
                else if ((haystack ?? "").IndexOf(value,StringComparison.OrdinalIgnoreCase) < 0) return false;
            }
            return true;
        }
    }

    [Serializable] public sealed class FilmMoment { public float seconds; public string text; }

    [Serializable] public sealed class MeetingReel
    {
        public int version = 2;
        public List<MeetingRep> reps = new();

        public static MeetingReel Parse(string json)
        {
            var result = JsonUtility.FromJson<MeetingReel>(json);
            if (result?.reps == null || !json.Contains("\"reps\"") || result.version > 2)
                throw new InvalidDataException("The meeting index could not be read.");
            var ids = new HashSet<string>();
            for (int i=0;i<result.reps.Count;i++)
            {
                var r = result.reps[i] ?? throw new InvalidDataException("Missing rep.");
                MeetingRep.CheckMedia(r.media);
                if (string.IsNullOrWhiteSpace(r.recordingId)) r.recordingId = Path.GetFileNameWithoutExtension(r.media);
                if (string.IsNullOrWhiteSpace(r.gameId)) r.gameId = r.recordingId;
                if (string.IsNullOrWhiteSpace(r.id)) r.id = Hash128.Compute(r.recordingId + "/" + i + "/" + r.start.ToString("R",CultureInfo.InvariantCulture)).ToString();
                r.Check();
                if (!ids.Add(r.id)) throw new InvalidDataException("Duplicate play ID.");
            }
            result.version = 2;
            return result;
        }

        public string[] Media() => reps.SelectMany(r => r.HasAngle ? new[]{r.media,r.angleMedia} : new[]{r.media}).Distinct().ToArray();
    }
}
