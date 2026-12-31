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
            AssignmentVerify.Run();
            MeetingVerify.Run();
            LoopVerify.Run();
            ReplayContactVerify.Run();
            PlayerRigVerify.Run();
            CheckAthlete.Run();
            VarsityVerify.Run();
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
                if(clip=="nw_michigan_auto")
                {
                    var colors=new System.Collections.Generic.Dictionary<string,Color>();
                    foreach(var player in video.players)colors[player.club]=TeamColors.ForPlayer(player,video).Jersey;
                    Require(colors["teamA"]!=colors["teamB"],"Unknown possession must not paint both teams the same color.");
                    for(int p=0;p<timeline.Players.Length;p++)
                        Require(timeline.PlayerTravel(p,0)==0 && timeline.PlayerTravel(p,timeline.FrameCount-1)>=0,"Invalid distance-based animation phase.");
                }
                Require(estimated > 0, clip + ": estimated samples must remain distinguishable from observations.");
                Require(timeline.VisiblePlayers(0) <= timeline.Players.Length, "Invalid observation count.");
            }
            PlayData alternative = JsonUtility.FromJson<PlayData>(File.ReadAllText(Path.Combine(repo,
                "packages/counterfactual/reports/receiver_whatif_plays/2022090800_1030.json")));
            Require(alternative.simulated && alternative.simulationStartFrameId > 0, "Alternative throw lost its simulation label.");
            Require(alternative.receiverWhatIf?.alternative?.name == "Stefon Diggs", "Receiver review was not deserialized.");
            Require(alternative.receiverWhatIf.Summary.Contains("MODEL ESTIMATE"), "Receiver values lack their estimate label.");
            var comparison = new PlayTimeline(alternative);
            int firstPrediction = Array.FindIndex(alternative.frames, f => f.frameId >= alternative.simulationStartFrameId);
            Require(comparison.ComparisonStartIndex == Math.Max(0, firstPrediction - 1) && comparison.ComparisonStartIndex > 0,
                "A suggested comparison must start at its changed throw rather than replaying the whole original prefix.");
            var ownership = LoaderVerify.Run().GetAwaiter();
            Require(ownership.IsCompleted, "Controlled loader verification unexpectedly needs an external response.");
            ownership.GetResult();
            var custom=new PlayData{players=new[]{new PlayerInfo{club="Team Red"},new PlayerInfo{club="Unknown"},new PlayerInfo{club="Team Blue"}}};
            Require(TeamColors.ForPlayer(custom.players[0],custom).Jersey!=TeamColors.ForPlayer(custom.players[2],custom).Jersey,"Custom team names collapsed to one kit.");
            VerifyMultipart();
            VerifyEstimatedLabel();
            recorded.passResult = "I";
            foreach (var frame in recorded.frames)
                if (frame.ball != null) frame.ball.carrierNflId = recorded.players[0].nflId;
            var incomplete = new PlayTimeline(recorded);
            Require(incomplete.DeadBallIndex >= 0, "Incomplete-pass fixture has no arrival.");
            Require(incomplete.BallHolderAt(incomplete.DeadBallIndex + 1, 2, out float weight) == -1 && weight == 0,
                "An incomplete pass's dead ball attached to a player.");
            Debug.Log("[Hindsight] Unity data/timeline verification passed: legacy tracking, 3 video clips and receiver alternative.");
        }

        static void VerifyMultipart()
        {
            string directory = Path.Combine(Path.GetTempPath(), "hindsight-upload-" + Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(directory);
            try
            {
                string source = Path.Combine(directory, "video.mp4");
                using (var stream = File.Create(source)) stream.SetLength(32 * 1024 * 1024);
                long before = GC.GetTotalMemory(true);
                using (var body = MultipartVideoUpload.CreateAsync(source, directory, default).GetAwaiter().GetResult())
                {
                    Require(GC.GetTotalMemory(true) - before < 4 * 1024 * 1024, "Multipart upload retained the video in managed memory.");
                    long length = new FileInfo(body.Path).Length;
                    Require(length > new FileInfo(source).Length && length < new FileInfo(source).Length + 1024,
                        "Multipart body length differs from video plus headers.");
                    using var stream = File.OpenRead(body.Path);
                    var header = new byte[300]; stream.Read(header, 0, header.Length);
                    string text = System.Text.Encoding.UTF8.GetString(header);
                    Require(text.Contains("name=\"file\"") && text.Contains("name=\"autoAnalyze\"") && text.Contains("true"),
                        "File-backed multipart lost its API fields.");
                }
                Require(Directory.GetFiles(directory, "*.multipart").Length == 0, "Multipart body was not cleaned up.");
            }
            finally { Directory.Delete(directory, true); }
        }

        static void VerifyEstimatedLabel()
        {
            var go = new GameObject("Reused player label verification");
            try
            {
                var view = go.AddComponent<PlayerView>();
                var label = go.AddComponent<TMPro.TextMeshPro>();
                typeof(PlayerView).GetField("numberLabel", System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic).SetValue(view, label);
                var info = new PlayerInfo { nflId = 1, name = "p00" };
                var kit = TeamColors.For(null, true);
                view.Setup(info, kit); view.SetEstimated(true);
                view.Setup(info, kit); view.SetEstimated(true);
                Require(label.text.EndsWith(" ~"), "Reused estimated player lost its provenance label.");
            }
            finally { UnityEngine.Object.DestroyImmediate(go); }
        }

        static void Require(bool condition, string message)
        {
            if (!condition) throw new Exception(message);
        }
    }
}
