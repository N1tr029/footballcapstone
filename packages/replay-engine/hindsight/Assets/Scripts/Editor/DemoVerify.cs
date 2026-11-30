using System;
using System.IO;
using Hindsight.Data;
using Hindsight.Playback;
using UnityEngine;

namespace Hindsight.EditorTools
{
    /// <summary>Runs the actual Unity JSON parser and timeline against recorded and video fixtures.</summary>
    public static class DemoVerify
    {
        public static void Run()
        {
            string repo = Path.GetFullPath(Path.Combine(Application.dataPath, "../../../.."));
            string legacy = Path.Combine(Application.streamingAssetsPath, "plays/2022090800_56.json");
            PlayData recorded = JsonUtility.FromJson<PlayData>(File.ReadAllText(legacy));
            var original = new PlayTimeline(recorded);
            Require(original.VisiblePlayers(0) == 22, "Legacy NGS data must retain its 22 measured players.");
            Require(recorded.receiverWhatIf?.HasEstimate != true, "An absent receiver review must not override recorded context.");

            string[] clips = { "nfl_sf_sea_auto", "nw_michigan_auto", "oregon_wsu_auto" };
            foreach (string clip in clips)
            {
                PlayData video = JsonUtility.FromJson<PlayData>(File.ReadAllText(Path.Combine(repo, "docs/examples", clip + ".play.json")));
                var timeline = new PlayTimeline(video);
                int estimated = 0;
                for (int f = 0; f < timeline.FrameCount; f++)
                for (int p = 0; p < timeline.Players.Length; p++)
                {
                    Require(timeline.PlayerVisible(p, f), $"{clip}: recovered roster member disappeared at {f}.");
                    if (!timeline.PlayerObserved(p, f)) estimated++;
                }
                Require(estimated > 0, clip + ": estimated samples must remain distinguishable from observations.");
                Require(timeline.VisiblePlayers(0) <= timeline.Players.Length, "Invalid observation count.");
            }
            PlayData alternative = JsonUtility.FromJson<PlayData>(File.ReadAllText(Path.Combine(repo,
                "packages/counterfactual/reports/receiver_whatif_plays/2022090800_1030.json")));
            Require(alternative.simulated && alternative.simulationStartFrameId > 0, "Alternative throw lost its simulation label.");
            Require(alternative.receiverWhatIf?.alternative?.name == "Stefon Diggs", "Receiver review was not deserialized.");
            Require(alternative.receiverWhatIf.Summary.Contains("MODEL ESTIMATE"), "Receiver values lack their estimate label.");
            Debug.Log("[Hindsight] Unity data/timeline verification passed: legacy tracking, 3 video clips and receiver alternative.");
        }

        static void Require(bool condition, string message)
        {
            if (!condition) throw new Exception(message);
        }
    }
}
