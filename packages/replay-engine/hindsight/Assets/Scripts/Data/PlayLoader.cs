using System;
using System.Collections.Generic;
using UnityEngine;

namespace Hindsight.Data
{
    /// <summary>
    /// Owns the play list and loads plays by position in it. Raises PlayLoaded when a
    /// play is ready. Plays come from the backend API by default; StreamingAssets is an
    /// offline fallback that reads the exporter's JSON directly; Video lists the clips the
    /// backend tracked from game film. SwitchSource changes between them at runtime.
    /// </summary>
    public class PlayLoader : MonoBehaviour
    {
        // Backend is 0 so scenes saved before it existed (StreamingAssets was 0) switch to it.
        public enum SourceKind { Backend, StreamingAssets, Video, ReceiverWhatIf, VideoExamples }

        /// <summary>The schemaVersion this client understands (see CLAUDE.md).</summary>
        public const int SchemaVersion = 1;

        [SerializeField] SourceKind source = SourceKind.Backend;
        [Tooltip("API root (footballcapstone/apps/api). Used when source is Backend.")]
        [SerializeField] string apiBaseUrl = "http://localhost:8000";
        [Tooltip("Game to load from the backend. 0 = the first game it lists.")]
        [SerializeField] long gameId;

        public event Action<PlayData> PlayLoaded;
        public event Action<string> LoadFailed;
        /// <summary>The play list was replaced (startup or SwitchSource).</summary>
        public event Action IndexChanged;

        public SourceKind Kind => pendingSource ?? source;
        public SourceKind CurrentKind => source;
        public string CurrentSourceLabel => source switch
        {
            SourceKind.Video => "Video uploads",
            SourceKind.VideoExamples => "Example clip",
            SourceKind.ReceiverWhatIf => "Data",
            SourceKind.StreamingAssets => "Data · offline",
            _ => "Data",
        };
        public string CurrentTitle => CurrentIndex >= 0 && CurrentIndex < Plays.Count
            ? Plays[CurrentIndex].description : CurrentPlay?.realPlayDescription ?? CurrentRecordedId ?? "Choose a video";
        public PlayIndexEntry CurrentEntry => CurrentIndex>=0&&CurrentIndex<Plays.Count?Plays[CurrentIndex]:null;
        public PlayData CurrentOriginalPlay => currentRecordedId!=null&&cache.TryGetValue(currentRecordedId,out var original)?original:CurrentPlay;
        public string CurrentCollection => source==SourceKind.Video||source==SourceKind.VideoExamples
            ? CurrentEntry?.sourceName??CurrentTitle
            : !string.IsNullOrEmpty(index?.visitorTeam)&&!string.IsNullOrEmpty(index?.homeTeam)?index.visitorTeam+" at "+index.homeTeam
            : !string.IsNullOrEmpty(CurrentOriginalPlay?.visitorTeam)&&!string.IsNullOrEmpty(CurrentOriginalPlay?.homeTeam)?CurrentOriginalPlay.visitorTeam+" at "+CurrentOriginalPlay.homeTeam:"Game "+index?.gameId;
        public string CurrentSelection => source==SourceKind.Video||source==SourceKind.VideoExamples
            ? CurrentEntry?.clipLabel??CurrentTitle : "Play "+(CurrentEntry?.playId??CurrentPlay?.playId??0);
        internal void UseLocalService(ushort port) => apiBaseUrl = $"http://127.0.0.1:{port}";
        public string ApiBaseUrl => apiBaseUrl.TrimEnd('/');
        /// <summary>The source to go back to from Video (Backend unless the scene starts offline).</summary>
        SourceKind gameSource;

        public PlayIndex Index => index;
        public PlayData CurrentPlay { get; private set; }
        public IReadOnlyList<PlayIndexEntry> Plays => index?.plays ?? Array.Empty<PlayIndexEntry>();
        public int CurrentIndex { get; private set; } = -1;
        public bool IsLoading { get; private set; }
        /// <summary>Plays the model has a suggested version of (pass plays it reviewed). Entries
        /// need not be in Plays if the API serves suggestions for another game.</summary>
        public IReadOnlyList<SuggestedEntry> Suggested => suggested;
        /// <summary>The play whose suggested version is showing, or null when showing a recording.</summary>
        public string CurrentSuggestedId { get; private set; }
        public int CurrentSuggestedIndex => CurrentSuggestedId == null ? -1 : suggested.FindIndex(s => s.playId == CurrentSuggestedId);

        IPlaySource playSource;
        PlayIndex index;
        readonly Dictionary<string, PlayData> cache = new();
        readonly List<SuggestedEntry> suggested = new();
        readonly Dictionary<string, string> originalTargetReviews = new();
        readonly Dictionary<string, SuggestedEntry> reviewOnly = new();
        int requestVersion;
        int sourceVersion;
        SourceKind? pendingSource;
        string currentRecordedId;
        public string CurrentRecordedId => currentRecordedId;
        int requestedIndex = -1;
        string requestedSuggestedId;

        public IPlaySource Source => playSource ??= CreateSource(source);

        protected virtual IPlaySource CreateSource(SourceKind kind) => kind switch
        {
            SourceKind.Backend => new ApiPlaySource(apiBaseUrl, gameId),
            SourceKind.Video => new VideoPlaySource(apiBaseUrl),
            SourceKind.VideoExamples => new VideoPlaySource(apiBaseUrl, examplesOnly: true),
            SourceKind.ReceiverWhatIf => new ReceiverWhatIfSource(apiBaseUrl, gameId),
            _ => WebPlaySource.StreamingAssets(),
        };

        void Awake() => gameSource = source == SourceKind.Video || source == SourceKind.ReceiverWhatIf
            ? SourceKind.Backend : source;

        void OnDestroy() { sourceVersion++; requestVersion++; pendingSource = null; }

        public void ToggleFilm() => _ = SwitchSourceAsync(Kind == SourceKind.Video ? gameSource : SourceKind.Video);

        public async Awaitable SwitchSourceAsync(SourceKind kind)
        {
            if (kind == source && index != null)
            {
                // Selecting the active library cancels a pending switch without
                // replacing the already-displayed play or its navigation state.
                sourceVersion++; requestVersion++;
                pendingSource = null; IsLoading = false;
                requestedIndex = CurrentIndex; requestedSuggestedId = CurrentSuggestedId;
                return;
            }
            await InitializeSourceAsync(kind);
        }

        // A library request may still be in flight when a local file is chosen.
        // Its late completion must not replace the film under review.
        public void SelectFootage()
        {
            sourceVersion++; requestVersion++;
            pendingSource = null;
            IsLoading = false;
            requestedIndex = CurrentIndex = -1;
            requestedSuggestedId = CurrentSuggestedId = currentRecordedId = null;
            CurrentPlay = null;
        }

        public async Awaitable OpenUploadedClipAsync(string clip)
        {
            if (!await InitializeSourceAsync(SourceKind.Video, clip))
                throw new Exception("The uploaded replay could not be loaded.");
        }

        public Awaitable<bool> InitializeAsync() => InitializeSourceAsync(source);

        async Awaitable<bool> InitializeSourceAsync(SourceKind kind, string selectedClip = null)
        {
            int generation = ++sourceVersion;
            int request = ++requestVersion;
            IPlaySource candidate = CreateSource(kind);
            pendingSource = kind;
            IsLoading = true;
            try
            {
                PlayIndex loaded = await candidate.LoadIndexAsync();
                if (generation != sourceVersion || request != requestVersion) return false;
                if (loaded == null || loaded.schemaVersion != SchemaVersion)
                    throw new Exception($"Play index has schemaVersion {loaded?.schemaVersion}, this client reads {SchemaVersion}.");
                DropOtherGames(loaded);
                bool emptyUploads = (loaded.plays?.Length ?? 0) == 0 && kind == SourceKind.Video && selectedClip == null;
                if ((loaded.plays?.Length ?? 0) == 0 && !emptyUploads) throw new Exception("This sample library has no plays.");

                // Keep all new data local until the complete initialization owns
                // the operation. Old sources cannot append into the shared list.
                SuggestedList alternatives = null;
                try { alternatives = await candidate.LoadSuggestedListAsync(); }
                catch (Exception e)
                {
                    if (generation == sourceVersion && request == requestVersion)
                        Debug.LogWarning($"[PlayLoader] No suggested plays: {e.Message}");
                }
                if (generation != sourceVersion || request != requestVersion) return false;
                int selected = emptyUploads ? -1 : selectedClip == null ? 0 : Array.FindIndex(loaded.plays, entry => entry.id == selectedClip);
                if (selected < 0 && !emptyUploads) throw new Exception($"Uploaded clip {selectedClip} is absent from Video uploads.");
                string selectedId = emptyUploads ? null : loaded.plays[selected].id;
                PlayData initialPlay = emptyUploads ? null : await candidate.LoadPlayAsync(selectedId);
                if (generation != sourceVersion || request != requestVersion) return false;
                if (!emptyUploads && (initialPlay == null || initialPlay.schemaVersion != SchemaVersion || initialPlay.frames == null || initialPlay.frames.Length == 0))
                    throw new Exception($"Play {selectedId} has no compatible tracking frames.");

                source = kind; playSource = candidate; index = loaded;
                cache.Clear(); suggested.Clear(); originalTargetReviews.Clear(); reviewOnly.Clear();
                if (!emptyUploads) cache[selectedId] = initialPlay;
                if (!emptyUploads && alternatives?.plays != null)
                    foreach (var entry in alternatives.plays)
                    {
                        if (entry.decision == "target_was_reasonable") originalTargetReviews[entry.playId] = entry.reason;
                        else if(entry.reviewOnly)reviewOnly[entry.playId]=entry;
                        else suggested.Add(entry);
                    }
                CurrentIndex = selected; CurrentSuggestedId = null; CurrentPlay = initialPlay;
                currentRecordedId = selectedId;
                requestedIndex = selected; requestedSuggestedId = null;
                pendingSource = null; IsLoading = false;
                IndexChanged?.Invoke();
                // An event subscriber or user may have selected something else.
                if (generation != sourceVersion || request != requestVersion) return true;
                PlayLoaded?.Invoke(initialPlay);
                return true;
            }
            catch (Exception e)
            {
                if (generation == sourceVersion && request == requestVersion)
                {
                    pendingSource = null; IsLoading = false;
                    Fail($"Could not load play index: {e.Message}");
                }
                return false;
            }
        }

        /// <summary>The API's default play folder lists video clips (game 999000001) inside this
        /// game's index; they would show up as an extra Q1 in the navigator.</summary>
        static void DropOtherGames(PlayIndex index)
        {
            var kept = Array.FindAll(index.plays ?? Array.Empty<PlayIndexEntry>(), p => p.gameId == index.gameId &&
                !(p.description ?? "").StartsWith("SIMULATED", StringComparison.OrdinalIgnoreCase));
            int dropped = (index.plays?.Length ?? 0) - kept.Length;
            if (dropped > 0) Debug.LogWarning($"[PlayLoader] Ignoring {dropped} index entries from other games.");
            index.plays = kept;
        }

        public bool HasSuggested(string playId) => suggested.Exists(s => s.playId == playId);
        public bool OriginalTargetSupported(string playId) => playId != null && originalTargetReviews.ContainsKey(playId);
        public SuggestedEntry ReviewWithoutReplay(string playId) => playId!=null&&reviewOnly.TryGetValue(playId,out var review)?review:null;

        /// <summary>Compare only the selected recording. Unavailable reviews leave its
        /// source, index and identity untouched; example libraries require explicit navigation.</summary>
        public bool TryToggleCurrentWhatIf()
        {
            if (IsLoading || CurrentPlay == null) return false;
            if (CurrentSuggestedId == null && !HasSuggested(currentRecordedId)) return false;
            ToggleSuggested();
            return true;
        }

        public string NoSuggestedMessage => source == SourceKind.Video
            ? "These clips do not contain enough pass evidence for a model review. Choose a supported passing clip or upload another video."
            : "The API has no suggested plays (see SUGGESTED_PATH in its README).";

        public void Next() => _ = LoadAtAsync(requestedIndex < 0 ? 0 : Wrap(requestedIndex + 1));
        public void Previous() => _ = LoadAtAsync(requestedIndex < 0 ? Plays.Count - 1 : Wrap(requestedIndex - 1));

        /// <summary>Switch between the current recorded play and the model's suggested version.
        /// From a suggested play this always returns to the recorded play at CurrentIndex.</summary>
        public void ToggleSuggested()
        {
            if (CurrentSuggestedId != null)
            {
                string recordedId = CurrentSuggestedId;
                _ = LoadAsync(recordedId, $"play {recordedId}", () => Source.LoadPlayAsync(recordedId), IndexOf(recordedId), null);
                return;
            }
            string id = currentRecordedId;
            if (id != null && HasSuggested(id))
                _ = LoadSuggestedAsync(id);
            else
                Fail(suggested.Count == 0
                    ? NoSuggestedMessage
                    : $"No suggested version of {id} (the model only reviews pass plays). G browses the {suggested.Count} that exist.");
        }

        /// <summary>Step through the suggested plays, whether or not they are in the play index.</summary>
        public void NextSuggested(int direction)
        {
            if (suggested.Count == 0)
            {
                Fail(NoSuggestedMessage);
                return;
            }
            int at = requestedSuggestedId == null ? -1 : suggested.FindIndex(s => s.playId == requestedSuggestedId);
            int next = at < 0
                ? (direction > 0 ? 0 : suggested.Count - 1)
                : ((at + direction) % suggested.Count + suggested.Count) % suggested.Count;
            _ = LoadSuggestedAsync(suggested[next].playId);
        }

        public async Awaitable LoadAtAsync(int i)
        {
            if (Plays.Count == 0) return;
            i = Wrap(i);
            string id = Plays[i].id;
            await LoadAsync(id, $"play {id}", () => Source.LoadPlayAsync(id), i, null);
        }

        public async Awaitable LoadSuggestedAsync(string playId)
        {
            int i = IndexOf(playId);
            string label = source == SourceKind.Video ? $"the model's review of {playId}" : $"suggested play {playId}";
            await LoadAsync($"suggested:{playId}", label, () => Source.LoadSuggestedAsync(playId), i, playId);
        }

        public async Awaitable LoadUserScenarioAsync(string kind,long playerId=0,string direction="middle")
        {
            string id=currentRecordedId,route=WhatIfClient.Route(this),clip=CurrentOriginalPlay?.clipName;
            if (CurrentOriginalPlay?.IsFilm == true && CurrentOriginalPlay.provenance?.mirrored == true)
                direction=direction=="left"?"right":direction=="right"?"left":direction;
            await LoadAsync($"user:{id}:{kind}:{playerId}:{direction}","your what-if",
                ()=>WhatIfClient.Create(route,kind,playerId,direction,clip),IndexOf(id),id);
        }

        async Awaitable LoadAsync(string cacheKey, string label, Func<Awaitable<PlayData>> fetch,
            int selectedIndex, string suggestedId)
        {
            if (pendingSource != null)
            {
                // Selecting in the current library cancels its pending replacement.
                sourceVersion++; pendingSource = null;
            }
            int generation = sourceVersion;
            int version = ++requestVersion;
            IPlaySource owner = Source;
            requestedIndex = selectedIndex; requestedSuggestedId = suggestedId;
            IsLoading = true;
            try
            {
                if (!cache.TryGetValue(cacheKey, out var play)) play = await fetch();
                if (version != requestVersion || generation != sourceVersion || owner != playSource) return;
                if (play == null || play.schemaVersion != SchemaVersion)
                    throw new Exception($"{label} has schemaVersion {play?.schemaVersion}, this client reads {SchemaVersion}.");
                if (play.frames == null || play.frames.Length == 0) throw new Exception($"{label} has no frames.");

                if(suggestedId!=null && play.scenario?.author!="user" && play.recommendation?.decision=="target_was_reasonable"
                    && cache.TryGetValue(suggestedId,out var original))
                {
                    originalTargetReviews[suggestedId]=play.recommendation.reason;
                    suggested.RemoveAll(entry=>entry.playId==suggestedId);
                    cacheKey=suggestedId;suggestedId=null;play=original;
                }

                // Custom scenarios share the recorded clip's wardrobe, even when
                // the model response only includes revised positions.
                if (suggestedId != null && cache.TryGetValue(suggestedId, out var film) && film.IsFilm)
                {
                    if (play.filmKits == null || play.filmKits.Length == 0) play.filmKits = film.filmKits;
                    foreach (var player in play.players)
                    {
                        if (player.padScale > 0 || string.IsNullOrEmpty(player.trackId)) continue;
                        var recorded = Array.Find(film.players, p => p.trackId == player.trackId);
                        if (recorded != null) player.padScale = recorded.padScale;
                    }
                }

                // Ownership is checked before cache insertion and before any UI
                // selection changes. A failed suggestion leaves its recording selected.
                cache[cacheKey] = play;
                CurrentIndex = selectedIndex;
                CurrentSuggestedId = suggestedId;
                currentRecordedId = suggestedId ?? cacheKey;
                requestedIndex = selectedIndex; requestedSuggestedId = suggestedId;
                CurrentPlay = play;
                IsLoading = false;
                PlayLoaded?.Invoke(play);
            }
            catch (Exception e)
            {
                if (version == requestVersion && generation == sourceVersion)
                {
                    IsLoading = false;
                    requestedIndex = CurrentIndex; requestedSuggestedId = CurrentSuggestedId;
                    Fail($"Could not load {label}: {e.Message}");
                }
            }
        }

        int IndexOf(string playId)
        {
            for (int i = 0; i < Plays.Count; i++)
                if (Plays[i].id == playId) return i;
            return -1;
        }

        int Wrap(int i) => Plays.Count == 0 ? 0 : ((i % Plays.Count) + Plays.Count) % Plays.Count;

        void Fail(string message)
        {
            Debug.LogError($"[PlayLoader] {message}");
            LoadFailed?.Invoke(message);
        }
    }
}
