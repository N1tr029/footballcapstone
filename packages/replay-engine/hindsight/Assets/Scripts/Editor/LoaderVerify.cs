using System;
using System.Collections.Generic;
using System.Reflection;
using Hindsight.Data;
using UnityEngine;

namespace Hindsight.EditorTools
{
    // Controlled real Unity Awaitables: deliberately complete network-shaped
    // operations out of order instead of testing source text or token counters.
    public static class LoaderVerify
    {
        public static async Awaitable Run()
        {
            var go = new GameObject("Loader ownership verification");
            try
            {
                var loader = go.AddComponent<VerifyPlayLoader>();
                var backend = new ControlledPlaySource { Name = "backend", IncludeSupportedReview = true };
                var video = new ControlledPlaySource { Name = "video" };
                var receiver = new ControlledPlaySource { Name = "receiver" };
                loader.Sources[PlayLoader.SourceKind.Backend] = backend;
                loader.Sources[PlayLoader.SourceKind.Video] = video;
                loader.Sources[PlayLoader.SourceKind.ReceiverWhatIf] = receiver;
                loader.Sources[PlayLoader.SourceKind.VideoExamples] = new ControlledPlaySource { Name = "demo" };
                Require(await loader.InitializeAsync(), "Initial source failed.");
                Require(loader.OriginalTargetSupported("third") && !loader.HasSuggested("third") && loader.Suggested.Count == 2,
                    "An unchanged-target review was advertised as an alternative.");
                Require(loader.ReviewWithoutReplay("written")?.reason=="backend"&&!loader.HasSuggested("written"),
                    "A real model verdict without animation was hidden or advertised as an animated replay.");

                backend.PendingPlays["second"] = new AwaitableCompletionSource<PlayData>();
                backend.PendingPlays["third"] = new AwaitableCompletionSource<PlayData>();
                loader.Next(); loader.Next();
                backend.PendingPlays["third"].SetResult(backend.Play("third"));
                backend.PendingPlays["second"].SetResult(backend.Play("second"));
                Require(loader.CurrentIndex == 2 && loader.CurrentPlay.description == "backend:third",
                    "Rapid navigation failed to advance from the pending selection.");
                backend.PendingPlays.Clear();

                video.PendingIndex = new AwaitableCompletionSource<PlayIndex>();
                var oldSwitch = loader.SwitchSourceAsync(PlayLoader.SourceKind.Video);
                Require(loader.CurrentKind == PlayLoader.SourceKind.Backend && loader.CurrentSourceLabel == "Data",
                    "A pending library switch mislabeled the still-displayed source.");
                await loader.SwitchSourceAsync(PlayLoader.SourceKind.ReceiverWhatIf);
                video.PendingIndex.SetResult(video.Index);
                await oldSwitch;
                Require(loader.Kind == PlayLoader.SourceKind.ReceiverWhatIf && loader.CurrentPlay.description == "receiver:same",
                    "An old source switch replaced the current source.");
                Require(loader.ReviewWithoutReplay("written")?.reason=="receiver", "A written recommendation leaked across sources.");
                Require(!loader.OriginalTargetSupported("third"), "An old source's supported-target status leaked into another library.");
                video.PendingIndex = null;

                video.PendingList = new AwaitableCompletionSource<SuggestedList>();
                var oldInitialization = loader.SwitchSourceAsync(PlayLoader.SourceKind.Video);
                await loader.SwitchSourceAsync(PlayLoader.SourceKind.Backend);
                await loader.LoadAtAsync(1);
                video.PendingList.SetResult(video.Suggestions);
                await oldInitialization;
                Require(loader.CurrentPlay.description == "backend:second" && loader.Suggested[0].reason == "backend",
                    "Stale suggestion initialization replaced a newer selection/list.");
                video.PendingList = null;

                backend.PendingAlternative = new AwaitableCompletionSource<PlayData>();
                var oldAlternative = loader.LoadSuggestedAsync("same");
                await loader.SwitchSourceAsync(PlayLoader.SourceKind.ReceiverWhatIf);
                await loader.LoadSuggestedAsync("same");
                backend.PendingAlternative.SetResult(backend.Play("same", true));
                await oldAlternative;
                await loader.LoadSuggestedAsync("same");
                Require(loader.CurrentPlay.description == "receiver:same:alternative", "A stale result poisoned another source's cache.");
                backend.PendingAlternative = null;

                await loader.SwitchSourceAsync(PlayLoader.SourceKind.Backend);
                backend.PendingAlternative = new AwaitableCompletionSource<PlayData>();
                PlayData recording = loader.CurrentPlay;
                var failedAlternative = loader.LoadSuggestedAsync("same");
                backend.PendingAlternative.SetException(new Exception("expected verification failure"));
                await failedAlternative;
                Require(loader.CurrentPlay == recording && loader.CurrentSuggestedId == null,
                    "A failed alternative changed the displayed selection.");
                backend.PendingAlternative = null;
                await loader.LoadSuggestedAsync("same");
                Require(loader.CurrentSuggestedId == "same", "Failed alternative could not be retried.");

                await loader.LoadSuggestedAsync("outside");
                loader.ToggleSuggested();
                Require(loader.CurrentPlay.description == "backend:outside" && loader.CurrentSuggestedId == null,
                    "An alternative outside the current index returned to an unrelated recording.");
                loader.ToggleSuggested();
                Require(loader.CurrentPlay.description == "backend:outside:alternative",
                    "An out-of-index recording could not return to its own alternative.");

                Action chooseSecond = () => { _ = loader.LoadAtAsync(1); };
                loader.IndexChanged += chooseSecond;
                await loader.SwitchSourceAsync(PlayLoader.SourceKind.Video);
                loader.IndexChanged -= chooseSecond;
                Require(loader.CurrentIndex == 1 && loader.CurrentPlay.description == "video:second",
                    "Initialization overwrote a selection made after index publication.");

                // An upload opens by clip ID, not the library's default first entry.
                video.ReviewableId = "second";
                await loader.OpenUploadedClipAsync("second");
                Require(loader.TryToggleCurrentWhatIf(), "The uploaded clip's review was not opened.");
                Require(loader.Kind == PlayLoader.SourceKind.Video && loader.CurrentIndex == 1 &&
                    loader.CurrentRecordedId == "second" && loader.CurrentSuggestedId == "second" &&
                    loader.CurrentPlay.description == "video:second:alternative",
                    "What-if switched away from the selected uploaded clip.");
                Require(loader.TryToggleCurrentWhatIf() && loader.CurrentSuggestedId == null &&
                    loader.CurrentRecordedId == "second" && loader.CurrentPlay.description == "video:second" &&
                    loader.Kind == PlayLoader.SourceKind.Video && loader.CurrentIndex == 1,
                    "Returning to actual changed the uploaded clip.");

                await loader.OpenUploadedClipAsync("second");
                video.PendingAlternative=new AwaitableCompletionSource<PlayData>();
                var matched=loader.LoadSuggestedAsync("second");
                var sameTarget=video.Play("second",true);
                sameTarget.recommendation=new Recommendation {decision="target_was_reasonable",reason="No clear improvement"};
                video.PendingAlternative.SetResult(sameTarget);await matched;video.PendingAlternative=null;
                Require(loader.OriginalTargetSupported("second")&&!loader.HasSuggested("second")&&
                    loader.CurrentSuggestedId==null&&loader.CurrentRecordedId=="second"&&!loader.CurrentPlay.simulated,
                    "An unchanged video review must return to the same original and mark its suggestion as matching.");

                await loader.OpenUploadedClipAsync("third");
                PlayData unsupported = loader.CurrentPlay;
                int reviews = video.AlternativeRequests;
                Require(!loader.TryToggleCurrentWhatIf() && loader.CurrentPlay == unsupported &&
                    loader.CurrentRecordedId == "third" && loader.CurrentSuggestedId == null &&
                    loader.CurrentIndex == 2 && loader.Kind == PlayLoader.SourceKind.Video &&
                    video.AlternativeRequests == reviews,
                    "An unavailable upload review changed clips or requested an unrelated alternative.");

                // Simulate serialized startup in the examples library, then explicit navigation back.
                typeof(PlayLoader).GetField("source", BindingFlags.Instance | BindingFlags.NonPublic)
                    .SetValue(loader, PlayLoader.SourceKind.ReceiverWhatIf);
                typeof(PlayLoader).GetMethod("Awake", BindingFlags.Instance | BindingFlags.NonPublic).Invoke(loader, null);
                await loader.InitializeAsync();
                await loader.SwitchSourceAsync(PlayLoader.SourceKind.Backend);
                Require(loader.Kind == PlayLoader.SourceKind.Backend, "Examples startup could not return to the game library.");
                Require(loader.CurrentCollection=="BUF at LA", "Data game identity must come from the recorded play when the index omits team names.");
                await loader.SwitchSourceAsync(PlayLoader.SourceKind.VideoExamples);
                Require(loader.CurrentSourceLabel == "Example clip" && loader.CurrentPlay.description == "demo:same",
                    "Demo videos were not distinguishable from uploaded clips.");
                Require(loader.CurrentCollection=="Practice.mp4"&&loader.CurrentSelection=="Clip 1", "Clip context lost its parent video or clip label.");
                Require(VideoPlaySource.UploadName("fcfd54f37fc2")=="Uploaded video FCFD54", "Legacy uploads need an identifiable video label.");
                video.EmptyIndex = true;
                bool cleared = false;
                Action<PlayData> onEmpty = play => cleared = play == null;
                loader.PlayLoaded += onEmpty;
                await loader.SwitchSourceAsync(PlayLoader.SourceKind.Video);
                loader.PlayLoaded -= onEmpty;
                Require(cleared && loader.CurrentPlay == null && loader.CurrentIndex == -1 && loader.Plays.Count == 0 &&
                    loader.Suggested.Count == 0 && loader.CurrentSourceLabel == "Video uploads",
                    "Empty My videos retained a sample replay or fell back into demo data.");
                Require(loader.ReviewWithoutReplay("written")==null,"Empty uploads retained an old written recommendation.");
                Debug.Log("[Hindsight] Async loader verification passed: stale switches, initialization, cache, selection, retry and same-clip what-if.");
            }
            finally { UnityEngine.Object.DestroyImmediate(go); }
        }

        static void Require(bool condition, string message)
        {
            if (!condition) throw new Exception(message);
        }
    }
}
