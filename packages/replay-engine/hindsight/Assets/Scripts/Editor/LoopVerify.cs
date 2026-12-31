using System;
using System.Reflection;
using Hindsight.Data;
using Hindsight.Playback;
using UnityEngine;

namespace Hindsight.EditorTools
{
    /// <summary>Drive the normal playback clock without waiting for a real frame.</summary>
    public static class LoopVerify
    {
        public static void Run()
        {
            var root = new GameObject("Loop verification");
            try
            {
                var player = root.AddComponent<PlaybackController>();
                var template = new GameObject("Football");
                template.transform.SetParent(root.transform);
                player.Configure(null, template.AddComponent<BallView>());
                var tick = (Action<float>)Delegate.CreateDelegate(typeof(Action<float>), player,
                    typeof(PlaybackController).GetMethod("Advance", BindingFlags.NonPublic | BindingFlags.Instance));
                var play = new PlayData { frameRate = 10, snapFrameId = 1, frames = new FrameData[11] };
                for (int i = 0; i < play.frames.Length; i++)
                    play.frames[i] = new FrameData { frameId = i + 1, ball = new BallState { x = 30 + i, y = 20 } };

                player.MarkIn();
                player.MarkOut();
                Require(!player.HasLoop && player.LoopInFrame < 0f, "Empty timeline accepted a loop.");
                player.SetPlay(play);
                player.SetSpeedIndex(1);
                player.Scrub(2.25f);
                player.MarkIn();
                player.Scrub(1f);
                player.MarkOut();
                Require(!player.HasLoop && !player.IsPlaying, "Invalid loop changed transport.");

                player.Scrub(5.25f);
                player.MarkOut();
                Require(player.HasLoop && player.IsPlaying && player.Speed == .5f, "Loop did not start at half speed.");
                CheckFrame(2.25f);
                tick(.6f);
                CheckFrame(5.25f);
                tick(.1f);
                CheckFrame(5.25f); // inclusive out point
                tick(.2f);
                CheckFrame(2.75f); // fractional overshoot retained
                tick(1.6f);
                CheckFrame(2.75f); // two complete cycles
                player.Step(1);
                Require(!player.IsPlaying && player.HasLoop, "Stepping cleared the loop.");
                CheckFrame(3f);
                player.Scrub(9f);
                CheckFrame(9f);
                player.TogglePlay();
                CheckFrame(2.25f);
                player.ClearLoop();
                tick(.2f);
                CheckFrame(3.25f);
                Require(!player.HasLoop && player.LoopInFrame < 0f, "Clear left markers behind.");

                player.MarkIn();
                player.Scrub(10f);
                player.MarkOut();
                Require(player.HasLoop, "Could not mark the final frame.");
                player.SetPlay(play);
                Require(!player.HasLoop && player.LoopInFrame < 0f, "Markers survived a play switch.");
                tick(3f);
                Require(!player.IsPlaying, "Playback no longer stops at the end.");
                CheckFrame(10f);
                // The original runs at native frame rate without manufacturing a
                // tracking play. A late upload response must not reset this clock.
                player.OpenFilm(new OriginalFilm { Id = "local" });
                Require(player.Timeline == null && !player.CanPlay && player.Players.Count == 0,
                    "An unprepared recording created a tracking timeline.");
                player.FilmPrepared(60000f / 1001f, 599f);
                player.Scrub(1.8f * player.FrameRate);
                player.Step(1);
                Require(Mathf.Abs(player.CurrentFrame - 109f) < .001f, "Step repeated the nearest 59.94 fps frame.");
                player.Step(-1);
                Require(Mathf.Abs(player.CurrentFrame - 108f) < .001f, "Reverse step skipped the nearest frame.");
                player.OpenFilm(new OriginalFilm { Id = "local" });
                int restored = 0, advances = 0;
                player.FilmReady += () => restored++;
                player.LoopWrapped += () => advances++;
                player.FilmPrepared(30f, 299f);
                tick(.4f);
                Require(player.CurrentFrame == 0f, "Playback advanced before the decoder presented a frame.");
                player.WaitingForFootage = false;
                player.SetSpeedIndex(2);
                tick(.1f);
                player.Step(1);
                Require(Mathf.Abs(player.CurrentFrame - 4f) < .001f && !player.IsPlaying, "Native frame stepping failed.");
                player.Scrub(153f);
                player.MarkIn();
                player.Scrub(171f);
                player.MarkOut();
                tick(.7f);
                Require(restored == 1 && advances == 1, "Teaching playback did not advance once at the out point.");
                Require(Mathf.Abs(player.CurrentFrame - 155f) < .001f, "Source loop did not include the out frame.");
                player.Scrub(162f);
                player.Film.Id = "uploaded";
                play.snapFrameId = 4;
                play.sourceVideo = new SourceVideo { videoId = "uploaded", startSeconds = 4, snapSeconds = 1.3 };
                player.SetPlay(play);
                CheckFrame(4f); // 5.40 source seconds, tracking starts at 5.00
                Require(!player.IsPlaying && player.Film == null && player.HasLoop &&
                    Mathf.Abs(player.LoopInFrame - 1f) < .001f && Mathf.Abs(player.LoopOutFrame - 7f) < .001f,
                    "Switching to tracking changed pause state or source-aligned loop points.");
                Debug.Log("[Hindsight] Loop verification passed for native film, synced transitions and replay transport.");

                void CheckFrame(float frame)
                {
                    Require(Mathf.Abs(player.CurrentFrame - frame) < .001f &&
                            Mathf.Abs(player.Ball.transform.position.x - 30f - frame) < .001f,
                        $"Loop expected frame {frame}, got {player.CurrentFrame}.");
                }
            }
            finally { UnityEngine.Object.DestroyImmediate(root); }
        }

        static void Require(bool ok, string message)
        {
            if (!ok) throw new InvalidOperationException(message);
        }
    }
}
