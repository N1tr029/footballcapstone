using System;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.Networking;

namespace Hindsight.Data
{
    /// <summary>Recorded plays paired with the receiver model's exported alternative throws.</summary>
    public class ReceiverWhatIfSource : IPlaySource
    {
        readonly string baseUrl;
        readonly ApiPlaySource recorded;
        SuggestedEntry[] suggestions = Array.Empty<SuggestedEntry>();

        public ReceiverWhatIfSource(string url, long gameId = 0)
        {
            baseUrl = url.TrimEnd('/');
            recorded = new ApiPlaySource(baseUrl, gameId);
        }

        public async Awaitable<PlayIndex> LoadIndexAsync()
        {
            PlayIndex index = await recorded.LoadIndexAsync();
            var list = await Get<Listing>("/receiver-whatif?flagged=true");
            var available = new HashSet<string>();
            var labels = new Dictionary<string,string>();
            foreach (var entry in list.plays ?? Array.Empty<Entry>())
                if (entry.hasSimulated){available.Add(entry.playId);labels[entry.playId]=$"{entry.chosen} → {entry.alternative}";}
            index.plays = Array.FindAll(index.plays, p => available.Contains(p.id));
            var paired = new List<SuggestedEntry>();
            foreach (var entry in index.plays)
            {
                entry.whatIfLabel=labels[entry.id];
                paired.Add(new SuggestedEntry { playId = entry.id, reason = "Receiver what-if (model estimate)" });
            }
            suggestions = paired.ToArray();
            if (suggestions.Length == 0) throw new Exception("No exported receiver what-if replays exist for this game.");
            return index;
        }

        public async Awaitable<PlayData> LoadPlayAsync(string id)
        {
            PlayData play = await recorded.LoadPlayAsync(id);
            play.receiverWhatIf = await Get<ReceiverReview>("/plays/" + Escape(id) + "/receiver-whatif");
            return play;
        }

        public Awaitable<SuggestedList> LoadSuggestedListAsync()
        {
            var done = new AwaitableCompletionSource<SuggestedList>();
            done.SetResult(new SuggestedList { plays = suggestions });
            return done.Awaitable;
        }

        public async Awaitable<PlayData> LoadSuggestedAsync(string id)
        {
            PlayData play = await Get<PlayData>("/plays/" + Escape(id) + "/receiver-whatif/simulated");
            ReceiverReview review = play.receiverWhatIf;
            play.suggested = true;
            play.simulated = true;
            play.realPlayDescription = id;
            long.TryParse(review?.alternative?.player_id, out long alternative);
            long.TryParse(review?.chosen?.player_id, out long chosen);
            play.recommendation = new Recommendation
            {
                targetNflId = alternative, targetedNflId = chosen, decision = "consider_alternative",
                reason = review?.Summary,
                caveat = "Only the ball is simulated. Players retain recorded paths; a different throw could change their reactions.",
            };
            return play;
        }

        async Awaitable<T> Get<T>(string path)
        {
            using var request = UnityWebRequest.Get(baseUrl + path);
            await request.SendWebRequest();
            if (request.result != UnityWebRequest.Result.Success)
                throw new Exception(request.error + ": " + request.downloadHandler?.text);
            return JsonUtility.FromJson<T>(request.downloadHandler.text);
        }

        static string Escape(string value) => UnityWebRequest.EscapeURL(value);
        [Serializable] class Listing { public Entry[] plays; }
        [Serializable] class Entry { public string playId,chosen,alternative; public bool hasSimulated; }
    }

    [Serializable] public class ReceiverReview
    {
        public ReceiverOption chosen;
        public ReceiverOption alternative;
        public ValueRange epa_gap;
        public ValueRange win_prob_gap;
        public bool winProbabilityAvailable;
        public string[] assumptions;
        public bool HasEstimate => !string.IsNullOrEmpty(chosen?.player_id) && !string.IsNullOrEmpty(alternative?.player_id);
        public string Summary => alternative == null ? "No alternative receiver estimate."
            : $"MODEL ESTIMATE: {chosen.name} → {alternative.name}; completion {chosen.p_complete:P0} → {alternative.p_complete:P0}. " +
              $"Expected points gain {epa_gap.expected:+0.00;-0.00;0.00} (range {epa_gap.low:0.00} to {epa_gap.high:0.00}); " +
              (winProbabilityAvailable ? $"win probability gain {100 * win_prob_gap.expected:+0.0;-0.0;0.0} percentage points. " : "Win-probability estimate unavailable. ") +
              "The play call and QB progression are unknown.";
    }

    [Serializable] public class ReceiverOption
    {
        public string player_id;
        public string name;
        public float p_complete;
    }

    [Serializable] public class ValueRange
    {
        public float expected;
        public float low;
        public float high;
    }
}
