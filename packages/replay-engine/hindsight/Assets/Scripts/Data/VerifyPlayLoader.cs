#if UNITY_EDITOR
using System.Collections.Generic;
using Hindsight.Data;
using UnityEngine;
using System;

namespace Hindsight.EditorTools
{
    public class VerifyPlayLoader : PlayLoader
    {
        public readonly Dictionary<SourceKind, ControlledPlaySource> Sources = new();
        protected override IPlaySource CreateSource(SourceKind kind) => Sources[kind];
    }

    public class ControlledPlaySource : IPlaySource
    {
        public string Name;
        public string ReviewableId = "same";
        public bool EmptyIndex;
        public bool IncludeSupportedReview;
        public AwaitableCompletionSource<PlayIndex> PendingIndex;
        public AwaitableCompletionSource<SuggestedList> PendingList;
        public AwaitableCompletionSource<PlayData> PendingAlternative;
        public int AlternativeRequests;
        public readonly Dictionary<string, AwaitableCompletionSource<PlayData>> PendingPlays = new();
        public PlayIndex Index => new() { schemaVersion = 1, plays = EmptyIndex ? Array.Empty<PlayIndexEntry>() : new[] {
            new PlayIndexEntry { id = "same",sourceName="Practice.mp4",sourceId="video",clipLabel="Clip 1" }, new PlayIndexEntry { id = "second" }, new PlayIndexEntry { id = "third" } } };
        public SuggestedList Suggestions => new() { plays = new[] {
            new SuggestedEntry { playId = ReviewableId, reason = Name },
            new SuggestedEntry { playId = "outside", reason = Name },
            new SuggestedEntry { playId = IncludeSupportedReview ? "third" : "supported-outside", decision = "target_was_reasonable", reason = "No clear improvement" },
            new SuggestedEntry { playId = "written", decision = "suggest_pass_next_time",reason = Name,reviewOnly=true } } };
        public PlayData Play(string id, bool alternative = false) => new() {
            schemaVersion = 1, homeTeam=alternative?null:"LA",visitorTeam=alternative?null:"BUF", description = Name + ":" + id + (alternative ? ":alternative" : ""),
            frameRate = 10, players = Array.Empty<PlayerInfo>(), frames = new[] { new FrameData { frameId = 1, players = Array.Empty<PlayerState>() } } };
        public Awaitable<PlayIndex> LoadIndexAsync() => PendingIndex?.Awaitable ?? Done(Index);
        public Awaitable<SuggestedList> LoadSuggestedListAsync() => PendingList?.Awaitable ?? Done(Suggestions);
        public Awaitable<PlayData> LoadPlayAsync(string id) => PendingPlays.TryGetValue(id, out var pending) ? pending.Awaitable : Done(Play(id));
        public Awaitable<PlayData> LoadSuggestedAsync(string id)
        {
            AlternativeRequests++;
            return PendingAlternative?.Awaitable ?? Done(Play(id, true));
        }
        static Awaitable<T> Done<T>(T value)
        {
            var completion = new AwaitableCompletionSource<T>(); completion.SetResult(value); return completion.Awaitable;
        }
    }

}
#endif
