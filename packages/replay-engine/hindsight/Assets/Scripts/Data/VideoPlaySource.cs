using System;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.Networking;

namespace Hindsight.Data
{
    /// <summary>
    /// Plays tracked from game film by the backend's video pipeline (footballcapstone
    /// apps/api/api/video.py, Hassan's carrier-ball branch):
    ///   GET  {baseUrl}/video/clips                   -> clips; those with hasTrack are listed
    ///   GET  {baseUrl}/video/examples                -> checked examples, work on a fresh checkout
    ///   GET  {baseUrl}/video/clips/{name}/tracking   -> PlayData (same schema as /plays/{id})
    ///   GET  {baseUrl}/video/examples/{name}/tracking
    ///   POST {baseUrl}/video/clips/{name}/review     -> the model's review; its forecast is the
    ///                                                  suggested play
    /// Clips have no quarter, drive or down, so the index puts them all in quarter 0, drive 0,
    /// which the navigator shows as "Film". The play id is the clip name, or "example:{name}".
    /// The review runs the model. It uses pass-flight review when supported and a separately
    /// validated short-movement spatial review when ball-flight evidence is missing. The API
    /// still gates both on trustworthy field coordinates, team sides and a stable decision point.
    /// A spatial review can be written-only; that never fabricates an alternate replay.
    /// </summary>
    public class VideoPlaySource : IPlaySource
    {
        const string ExamplePrefix = "example:";

        readonly string baseUrl;
        readonly bool examplesOnly;
        readonly Dictionary<string, string> titles = new();
        readonly HashSet<string> reviewable = new();

        /// <param name="baseUrl">API root, e.g. http://localhost:8000.</param>
        public VideoPlaySource(string baseUrl, bool examplesOnly = false)
        {
            this.baseUrl = baseUrl.TrimEnd('/');
            this.examplesOnly = examplesOnly;
        }

        public async Awaitable<PlayIndex> LoadIndexAsync()
        {
            var entries = new List<PlayIndexEntry>();
            titles.Clear(); reviewable.Clear();

            // Clips first: they are what someone uploaded. A backend on main has no /video at all.
            ClipList clips = null;
            try
            {
                if (!examplesOnly) clips = JsonUtility.FromJson<ClipList>(await GetTextAsync($"{baseUrl}/video/clips"));
            }
            catch (Exception e) when (e.Message.Contains("404"))
            {
                throw new Exception($"{baseUrl} has no video API. It is on footballcapstone's carrier-ball branch; run the backend from that.");
            }
            foreach (Clip c in clips?.clips ?? Array.Empty<Clip>())
                if (c.hasTrack)
                {
                    var entry=Entry(c.clip, !string.IsNullOrEmpty(c.displayTitle) ? c.displayTitle : string.IsNullOrEmpty(c.title) ? c.clip : c.title);
                    entry.sourceName=string.IsNullOrEmpty(c.sourceFilename)?UploadName(string.IsNullOrEmpty(c.sourceVideoId)?c.clip:c.sourceVideoId):c.sourceFilename;
                    entry.sourceId=string.IsNullOrEmpty(c.sourceVideoId)?c.clip:c.sourceVideoId;
                    entry.clipLabel=string.IsNullOrEmpty(c.title)?"Clip "+(entries.Count+1):c.title.Replace("Uploaded play", "Clip");
                    entries.Add(entry);
                    if (c.analysisReady) reviewable.Add(c.clip);
                }

            var examples = examplesOnly ? JsonUtility.FromJson<ExampleList>(await GetTextAsync($"{baseUrl}/video/examples")) : null;
            foreach (Example x in examples?.examples ?? Array.Empty<Example>())
                if (!entries.Exists(e => e.id == x.name)) // a clip that was run beats its checked copy
                {
                    string id = ExamplePrefix + x.name;
                    var entry=Entry(id, DemoTitle(x.name));entry.sourceName=DemoTitle(x.name);entry.sourceId=x.name;entry.clipLabel="Example clip";entries.Add(entry);
                    if (x.analysisReady) reviewable.Add(id);
                }

            int preferred=entries.FindIndex(e=>e.id=="example:nfl_sf_sea_auto");
            if(examplesOnly&&preferred>0){var demo=entries[preferred];entries.RemoveAt(preferred);entries.Insert(0,demo);}
            return new PlayIndex { schemaVersion = PlayLoader.SchemaVersion, plays = entries.ToArray() };
        }

        public static string DemoTitle(string name) => name switch
        {
            "nfl_sf_sea_auto" => "49ers vs Seahawks · automatic tracking",
            "nfl_sf_sea" => "49ers vs Seahawks · reviewed example",
            "nw_michigan_auto" => "Michigan tracking demo",
            "oregon_wsu_auto" => "Oregon tracking demo",
            _ => name.Replace('_', ' '),
        };

        public static string UploadName(string clip)
        {
            var match=System.Text.RegularExpressions.Regex.Match(clip??"",@"^(?:upload_)?([a-f0-9]{6})[a-f0-9]*(?:_|$)");
            return match.Success?"Uploaded video "+match.Groups[1].Value.ToUpperInvariant():"Uploaded video · "+clip;
        }

        PlayIndexEntry Entry(string id, string title)
        {
            titles[id] = title;
            return new PlayIndexEntry { id = id, description = title, playType = "film" };
        }

        public async Awaitable<PlayData> LoadPlayAsync(string playId)
        {
            string url = playId.StartsWith(ExamplePrefix)
                ? $"{baseUrl}/video/examples/{Escape(playId.Substring(ExamplePrefix.Length))}/tracking"
                : $"{baseUrl}/video/clips/{Escape(playId)}/tracking";
            PlayData play = JsonUtility.FromJson<PlayData>(await GetTextAsync(url));
            return Prepare(play, playId);
        }

        // Every run clip may have a review; whether it is ready is only known by asking.
        public Awaitable<SuggestedList> LoadSuggestedListAsync()
        {
            var plays = new List<SuggestedEntry>();
            foreach (var pair in titles)
                if (reviewable.Contains(pair.Key))
                    plays.Add(new SuggestedEntry { playId = pair.Key, reason = pair.Value });
            var done = new AwaitableCompletionSource<SuggestedList>();
            done.SetResult(new SuggestedList { plays = plays.ToArray() });
            return done.Awaitable;
        }

        public async Awaitable<PlayData> LoadSuggestedAsync(string playId)
        {
            string route = playId.StartsWith(ExamplePrefix)
                ? $"{baseUrl}/video/examples/{Escape(playId.Substring(ExamplePrefix.Length))}/review"
                : $"{baseUrl}/video/clips/{Escape(playId)}/review";
            string json = await SendAsync(UnityWebRequest.PostWwwForm(route, ""));
            VideoReview review = JsonUtility.FromJson<VideoReview>(json);
            PlayData play = review?.forecast;
            if (play == null || play.frames == null || play.frames.Length == 0)
                throw new Exception("the review came back without a forecast.");

            play.reviewOnly = review.reviewOnly;
            play.suggested = !review.reviewOnly;
            play.trackingQuality = review.trackingQuality;
            play.reviewNotes = review.notes;
            play.recommendation = ToRecommendation(review.recommendation);
            play.realPlayDescription = Title(playId);
            play.description = play.recommendation?.reason;
            return Prepare(play, playId);
        }

        /// <summary>Fill in what the play JSON leaves out for video.</summary>
        PlayData Prepare(PlayData play, string playId)
        {
            if (play == null) return null;
            play.RestoreSourceOrientation();
            play.clipName = playId;
            if (string.IsNullOrEmpty(play.description)) play.description = Title(playId);
            // Video has no home team. Put the defense in its colors and the offense in white, so
            // the teams never both come out white (TeamColors dresses the away side in white).
            if (string.IsNullOrEmpty(play.homeTeam))
            {
                play.homeTeam = play.defensiveTeam;
                play.visitorTeam = play.possessionTeam;
            }
            return play;
        }

        string Title(string playId) => titles.TryGetValue(playId, out string t) ? t : playId;

        /// <summary>The review speaks the counterfactual package's Recommendation (call, confidence,
        /// evidence); the HUD speaks the decision engine's (target, reason). Map one to the other.</summary>
        static Recommendation ToRecommendation(ReviewRecommendation r)
        {
            if (r == null || r.evidence == null) return null;
            Evidence e = r.evidence;
            if (r.method == "short_motion_spatial_review")
                return new Recommendation
                {
                    decision = r.decision,
                    targetNflId = r.targetNflId,
                    targetedNflId = r.targetedNflId,
                    reason = r.reason,
                    caveat = r.caveat,
                    method = r.method
                };
            bool alternative = r.call?.type == "pass" && e.best_alternative_receiver_id != 0 && e.best_alternative_receiver_id != e.targeted_receiver_id;
            string reason = alternative
                ? $"Another receiver was predicted {e.best_alternative_predicted_separation_yards:0.0} yd from the nearest defender " +
                  $"at the catch, against {e.targeted_receiver_predicted_separation_yards:0.0} yd for the receiver targeted."
                : $"The targeted receiver was the most open the model could see " +
                  $"({e.targeted_receiver_predicted_separation_yards:0.0} yd from the nearest defender).";
            if (!e.roster_complete)
                reason += $" Only {e.tracked_player_count} players were on camera, so a hidden defender could change this.";
            return new Recommendation
            {
                decision = r.call?.type=="run"?"suggest_run_play":r.call?.type=="punt"?"suggest_punt":alternative ? "consider_alternative" : "target_was_reasonable",
                targetNflId = alternative ? e.best_alternative_receiver_id : e.targeted_receiver_id,
                targetedNflId = e.targeted_receiver_id,
                separationAdvantageYards = alternative ? e.alternative_separation_advantage_yards : 0f,
                reason = r.call?.type=="run"?"The model found no open receiver window and suggests considering a run.":reason,
                caveat = string.IsNullOrEmpty(r.confidence) ? null : $"{r.confidence} confidence, estimated from video",
                method = r.method,
            };
        }

        static string Escape(string s) => UnityWebRequest.EscapeURL(s);

        Awaitable<string> GetTextAsync(string url) => SendAsync(UnityWebRequest.Get(url));

        static async Awaitable<string> SendAsync(UnityWebRequest request)
        {
            using (request)
            {
                string url = request.url;
                await request.SendWebRequest();
                switch (request.result)
                {
                    case UnityWebRequest.Result.Success:
                        return request.downloadHandler.text;
                    case UnityWebRequest.Result.ConnectionError:
                        throw new Exception($"{request.method} {url} failed: {request.error}. Is the API running? (cd apps/api && uvicorn api.main:app)");
                    default:
                        throw new Exception($"{request.method} {url} failed: {request.error}{Detail(request.downloadHandler?.text)}");
                }
            }
        }

        /// <summary>FastAPI's {"detail": ...}: a string, or for /review's 422 the blockers.</summary>
        static string Detail(string body)
        {
            if (string.IsNullOrEmpty(body)) return "";
            try
            {
                var blocked = JsonUtility.FromJson<BlockedError>(body);
                if (blocked?.detail?.analysisBlockers is { Length: > 0 } blockers)
                    return $" (not ready for the model: {string.Join("; ", blockers)})";
            }
            catch (ArgumentException) { }
            try
            {
                string detail = JsonUtility.FromJson<TextError>(body)?.detail;
                if (!string.IsNullOrEmpty(detail)) return $" ({detail})";
            }
            catch (ArgumentException) { }
            return "";
        }

        // ---------- Response shapes (field names match the JSON) ----------

        [Serializable] class ClipList { public Clip[] clips; }
        [Serializable] class Clip { public string clip; public string title; public string displayTitle; public string sourceFilename; public string sourceVideoId; public bool registered; public bool hasTrack; public bool analysisReady; }
        [Serializable] class ExampleList { public Example[] examples; }
        [Serializable] class Example { public string name; public bool analysisReady; }
        [Serializable] class TextError { public string detail; }
        [Serializable] class BlockedError { public Blockers detail; }
        [Serializable] class Blockers { public bool analysisReady; public string[] analysisBlockers; }

        [Serializable]
        class VideoReview
        {
            public ReviewRecommendation recommendation;
            public string[] notes;
            public TrackingQuality trackingQuality;
            public PlayData forecast;
            public bool reviewOnly;
        }

        [Serializable]
        class ReviewRecommendation
        {
            public ReviewCall call;
            public string confidence;
            public Evidence evidence;
            public string decision,reason,caveat,method;
            public long targetNflId,targetedNflId;
        }
        [Serializable] class ReviewCall {public string type;}

#pragma warning disable 0649 // assigned by JsonUtility
        [Serializable]
        class Evidence
        {
            public long targeted_receiver_id;
            public long best_alternative_receiver_id;
            public float targeted_receiver_predicted_separation_yards;
            public float best_alternative_predicted_separation_yards;
            public float alternative_separation_advantage_yards;
            public int tracked_player_count;
            public bool roster_complete;
        }
#pragma warning restore 0649
    }
}
