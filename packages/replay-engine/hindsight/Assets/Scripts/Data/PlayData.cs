using System;

namespace Hindsight.Data
{
    // Data transfer objects for the play JSON format (schemaVersion 1).
    // Field names match the JSON exactly so JsonUtility can deserialize them.
    // The schema is documented in CLAUDE.md; keep both in sync.

    /// <summary>One play: metadata, roster, and the full frame-by-frame tracking.</summary>
    [Serializable]
    public class PlayData
    {
        // Only on the private replay copy rebuilt from the coach's journal.
        // The frame marks the start of contact. It is not a tracking event.
        [NonSerialized] public (int runner, int defender, int frame)? reviewedTackle;

        public int schemaVersion;
        public long gameId;
        public int playId;
        public string homeTeam;
        public string visitorTeam;
        public string description;
        public int quarter;
        public string gameClock;
        /// <summary>1-based drive within the game (derived from possession changes).</summary>
        public int driveNumber;
        public int down;
        /// <summary>A float because the video pipeline writes 10.0; it's only ever displayed.</summary>
        public float yardsToGo;
        public string possessionTeam;
        public string defensiveTeam;
        /// <summary>Normalized field x of the line of scrimmage (offense moves toward +x).</summary>
        public float lineOfScrimmage;
        /// <summary>Normalized field x of the line to gain, capped at the goal line (110).</summary>
        public float firstDownLine;
        /// <summary>C, I, IN, S, or R from plays.csv.</summary>
        public string passResult;
        /// <summary>Tracking samples per second (10 for NGS data).</summary>
        public int frameRate;
        public int snapFrameId;
        /// <summary>True when this play did not happen: the positions are a model's
        /// forecast, not an observation. Written by the Python side
        /// (gridiron_tracking.hindsight); absent from files this project's own
        /// exporter wrote, where JsonUtility leaves it false — which is correct,
        /// since those are measured tracking.</summary>
        public bool simulated;
        public PlayerInfo[] players;
        public FrameData[] frames;

        // Only on the model's suggested plays (GET /plays/{id}/suggested); absent, so
        // false/0/empty, on recorded plays.
        /// <summary>True when this is the model's suggested version of a play, not a recording.</summary>
        public bool suggested;
        /// <summary>True when the model returned written review without an alternate replay.</summary>
        public bool reviewOnly;
        /// <summary>First frameId that is the model's prediction; earlier frames are recorded.</summary>
        public int simulationStartFrameId;
        /// <summary>The recorded play's description (description holds the model's reason).</summary>
        public string realPlayDescription;
        public Recommendation recommendation;
        public ReceiverReview receiverWhatIf;
        public ScenarioInfo scenario;

        // Only on plays tracked from video (GET /video/clips/{name}/tracking). JsonUtility fills
        // a missing object with defaults, so check IsFilm rather than trackingQuality != null.
        /// <summary>The clip's name in the video API; set by VideoPlaySource.</summary>
        public string clipName;
        /// <summary>True when a pass or gated spatial review is available for this clip.</summary>
        public bool analysisReady;
        /// <summary>pass or spatial: which automatic review is available for this clip.</summary>
        public string analysisMode;
        /// <summary>Why the model can't review this clip yet, in plain English.</summary>
        public string[] analysisBlockers;
        public TrackingQuality trackingQuality;
        public SourceVideo sourceVideo;
        public FilmRead filmRead;
        public FilmKit[] filmKits;
        /// <summary>The model's caveats on a film review (POST /video/clips/{name}/review).</summary>
        public string[] reviewNotes;
        /// <summary>Coordinate provenance written by the tracking exporter. Video tracks marked
        /// mirrored are normalized for the model; the replay restores their source direction.</summary>
        public PlayProvenance provenance;

        [NonSerialized] bool sourceOrientationRestored;

        // Analytic coordinates point right until RestoreSourceOrientation
        // rotates the actual replay. Provenance alone cannot distinguish them.
        public float DisplayAttackSign => lineOfScrimmage>0 && firstDownLine>0 && firstDownLine!=lineOfScrimmage
            ? (firstDownLine>lineOfScrimmage ? 1f : -1f) : (sourceOrientationRestored ? -1f : 1f);

        /// <summary>True for a play estimated from video rather than recorded by NGS. Players and
        /// the ball can be missing from frames (off camera); the timeline hides them there.</summary>
        public bool IsFilm => !string.IsNullOrEmpty(clipName) || (trackingQuality != null && trackingQuality.rosterSize > 0);

        /// <summary>Restore a left-bound video clip for viewing. Analysis and API requests keep
        /// using normalized coordinates; this is only the presentation transform.</summary>
        public void RestoreSourceOrientation()
        {
            if (sourceOrientationRestored || provenance == null || !provenance.mirrored) return;
            const float fieldLength = 120f;
            const float fieldWidth = 160f / 3f;
            foreach (FrameData frame in frames ?? Array.Empty<FrameData>())
            {
                foreach (PlayerState player in frame.players ?? Array.Empty<PlayerState>())
                {
                    player.x = fieldLength - player.x;
                    player.y = fieldWidth - player.y;
                    player.o = Rotate180(player.o);
                    player.dir = Rotate180(player.dir);
                    if(player.observation!=null)
                    {
                        player.observation.x=fieldLength-player.observation.x;
                        player.observation.y=fieldWidth-player.observation.y;
                    }
                }
                if (frame.ball != null)
                {
                    frame.ball.x = fieldLength - frame.ball.x;
                    frame.ball.y = fieldWidth - frame.ball.y;
                    if(frame.ball.observation!=null)
                    {
                        frame.ball.observation.x=fieldLength-frame.ball.observation.x;
                        frame.ball.observation.y=fieldWidth-frame.ball.observation.y;
                    }
                }
            }
            if (lineOfScrimmage > 0f) lineOfScrimmage = fieldLength - lineOfScrimmage;
            if (firstDownLine > 0f) firstDownLine = fieldLength - firstDownLine;
            sourceOrientationRestored = true;
        }

        static float Rotate180(float angle)
        {
            float rotated = (angle + 180f) % 360f;
            return rotated < 0f ? rotated + 360f : rotated;
        }
    }

    [Serializable] public sealed class Scoreboard
    {
        public int down, margin, clockFrame, offenseScore, defenseScore;
        public bool hasMargin, hasScores;
        public bool ScoresConfirmed => Confirmed && hasMargin && hasScores &&
            offenseScore>=0 && offenseScore<=99 && defenseScore>=0 && defenseScore<=99 &&
            offenseScore-defenseScore==margin;
        public int[] frames;
        public string distance, clock, period;
        public bool Confirmed => down>=1 && down<=4 && !string.IsNullOrEmpty(distance) && frames?.Length>=2;
    }

    [Serializable] public sealed class FilmMark
    {
        public int frame;
        public float[] box;
    }

    [Serializable] public sealed class FilmRead
    {
        public Scoreboard scoreboard;
        public FilmMark[] marks;
        public bool scanned;
        public string kind, lane, defender, lineSource, reason, sideSource;
        public float line, startDepth, endDepth, lateral, seconds, fps;
        public int tracked, front, rushers, snapSourceFrame, readSourceFrame;
        public bool Movement => tracked>=4 && seconds>0 && readSourceFrame>snapSourceFrame &&
            (kind=="penetration" || kind=="bail" || kind=="shift");
    }

    [Serializable] public class FilmKit
    {
        public string club, jersey, pants, helmet, trim;
        public int sampledPlayers;
    }

    [Serializable] public class SourceVideo
    {
        public string url, videoId;
        public double snapSeconds, startSeconds;

        // The native preview starts at the clip window. Notes and the full
        // upload clock start at the beginning of the original recording.
        public float Origin(int snap, float fps) => (float)(startSeconds + snapSeconds) - snap / fps;
    }

    /// <summary>Untracked footage is a video, never an empty tracking play.</summary>
    public sealed class OriginalFilm
    {
        public string Id, Name, LocalPath, Url;
        public float FrameRate, LastFrame;
        public bool AngleSwitch;
    }
    [Serializable] public class PlayProvenance { public bool mirrored; public string sourcePlayDirection; }
    [Serializable] public class ScenarioInfo
    {
        public string author,kind,title,direction;
        public long playerNflId;
        public string[] assumptions;
    }
    [Serializable] public class ScenarioOptions
    {
        public bool available,passAvailable,runAvailable;
        public string reason;
        public PlayerInfo carrier;
        public PlayerInfo[] receivers;
    }

    /// <summary>How much of a video-tracked play was actually seen.</summary>
    [Serializable]
    public class TrackingQuality
    {
        public int rosterSize;
        public float meanObservedPlayers;
        public int ballFrames;
        public int analysisBallFrames;
        public int totalFrames;
        public int jerseyNumbersFound;
        public string[] cameraWarnings;
        /// <summary>True when the throw and catch were reviewed from film by a person.</summary>
        public bool assisted;
        public string identity;
        public string[] notes;
        public string[] missingAtThrow;
        public string[] missingAtArrival;
    }

    /// <summary>The model's verdict on a suggested play.</summary>
    [Serializable]
    public class Recommendation
    {
        /// <summary>e.g. "consider_alternative".</summary>
        public string decision;
        /// <summary>The receiver the model recommends throwing to.</summary>
        public long targetNflId;
        /// <summary>The receiver the ball actually went to.</summary>
        public long targetedNflId;
        /// <summary>The model's explanation in plain English.</summary>
        public string reason;
        /// <summary>How much more open the recommended receiver was predicted to be, in yards.</summary>
        public float separationAdvantageYards;
        public string caveat;
        public string method;
    }

    /// <summary>Plays the model has a suggested version of (GET /suggested).</summary>
    [Serializable]
    public class SuggestedList
    {
        public SuggestedEntry[] plays;
    }

    [Serializable]
    public class SuggestedEntry
    {
        /// <summary>"{gameId}_{playId}", used to fetch the suggested play.</summary>
        public string playId;
        public string decision;
        public long targetNflId;
        public string reason;
        public string caveat;
        public bool reviewOnly;
    }

    [Serializable]
    public class PlayerInfo
    {
        public long nflId;
        public string name;
        public int jerseyNumber;
        public string club;
        public string position;
        // A visual pad-width hint from repeated player silhouettes. No identity or position inference.
        public float padScale;
        /// <summary>"offense" or "defense".</summary>
        public string side;
        /// <summary>Video plays only: the tracker's ID (p00..p21), as Hassan's review files use.</summary>
        public string trackId;
        // A local coach label belongs to one track. Preserve the raw number and
        // the number recognition report even when the label is corrected.
        public int? CoachNumber { get; internal set; }
        public int DisplayNumber => CoachNumber ?? (jerseyNumber > 0 ? jerseyNumber : -1);

        /// <summary>"#17", else the position (suggested plays), else the name (video plays have
        /// neither numbers nor positions; their name is the tracker ID).</summary>
        public string NumberLabel => DisplayNumber >= 0 ? $"#{DisplayNumber}" : !string.IsNullOrEmpty(position) ? position : name;

        /// <summary>The text floating over the player: the bare number, or NumberLabel without one.</summary>
        public string OverheadLabel => DisplayNumber >= 0 ? DisplayNumber.ToString() : NumberLabel;
    }

    [Serializable]
    public class FrameData
    {
        public int frameId;
        /// <summary>BEFORE_SNAP, SNAP, or AFTER_SNAP.</summary>
        public string frameType;
        /// <summary>Tracking event tagged on this frame (e.g. ball_snap, pass_forward), or null.</summary>
        public string @event;
        /// <summary>Every event on this frame (video plays can have two, e.g. pass_arrived and
        /// pass_outcome_caught); @event is the first.</summary>
        public string[] events;
        public BallState ball;
        public PlayerState[] players;
    }

    // Optional source sample accompanying a smoothed video state. A legacy
    // empty object has neither an ID nor an origin, and supplies no evidence.
    [Serializable]
    public sealed class SourceSample
    {
        public long nflId, carrierNflId;
        public float x,y;
        public string dataOrigin;
    }

    [Serializable]
    public class PlayerState
    {
        public SourceSample observation;
        public long nflId;
        public float x;
        public float y;
        /// <summary>Orientation in degrees: 0 = +y, clockwise (90 = +x).</summary>
        public float o;
        /// <summary>Direction of motion in degrees, same convention as o.</summary>
        public float dir;
        /// <summary>Speed in yards/second.</summary>
        public float s;
        /// <summary>How this player's orientation was arrived at: measured, from_dir,
        /// from_velocity, assumed, or authored. Empty on files written before the
        /// field existed, which are all measured tracking.
        ///
        /// It matters because good animation implies good data to a viewer. A body
        /// angle inferred from a forecast velocity draws exactly as smoothly as one
        /// the league's tracking system measured, and only this says which it is.</summary>
        public string oSource;
        // Optional on legacy NGS files; a status distinguishes an estimate from a sighting.
        public bool observed;
        public string trackingStatus;
        public float positionAgeSeconds;
        public bool PositionObserved => string.IsNullOrEmpty(trackingStatus) || observed;

        public bool OrientationMeasured =>
            string.IsNullOrEmpty(oSource) || oSource == "measured";
    }

    [Serializable]
    public class BallState
    {
        public SourceSample observation;
        public float x;
        public float y;
        public float s;
        /// <summary>Video plays only: detected, carrier, coasted or interpolated. Empty on NGS data.</summary>
        public string dataOrigin;
        /// <summary>Video plays only: who has the ball on this frame, when known; 0 otherwise.</summary>
        public long carrierNflId;
    }

    /// <summary>A game's plays in order (index.json / GET /plays).</summary>
    [Serializable]
    public class PlayIndex
    {
        public int schemaVersion;
        public long gameId;
        public string homeTeam;
        public string visitorTeam;
        /// <summary>Ordered by playId (chronological).</summary>
        public PlayIndexEntry[] plays;
    }

    /// <summary>Games the backend has loaded (GET /games).</summary>
    [Serializable]
    public class GameList
    {
        public int schemaVersion;
        public GameSummary[] games;
    }

    [Serializable]
    public class GameSummary
    {
        public long gameId;
        public string homeTeam;
        public string visitorTeam;
        public int playCount;
    }

    [Serializable]
    public class PlayIndexEntry
    {
        /// <summary>"{gameId}_{playId}", used to fetch the play.</summary>
        public string id;
        public long gameId;
        public int playId;
        public int quarter;
        public string gameClock;
        public int driveNumber;
        public string possessionTeam;
        public int down;
        public int yardsToGo;
        /// <summary>pass | run | sack | scramble | kneel | spike.</summary>
        public string playType;
        public string passResult;
        public int yardsGained;
        public bool touchdown;
        public string description;
        public string whatIfLabel;
        public string sourceName;
        public string sourceId;
        public string clipLabel;
    }
}
