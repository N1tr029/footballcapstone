using System.Collections.Generic;
using UnityEngine;

namespace Hindsight.Playback
{
    /// <summary>Index missing measurements, without inferring why somebody disappeared.</summary>
    public readonly struct TrackingGap
    {
        public readonly int Player, First, Stop, LoopIn, LoopOut, Measured;
        readonly int priority;
        TrackingGap(PlayTimeline t, int player, int first, int stop)
        {
            Player = player;
            First = first;
            Stop = stop;
            int pad = Mathf.Max(2, Mathf.RoundToInt(.8f * t.FrameRate));
            LoopIn = Mathf.Max(0, first - pad);
            LoopOut = Mathf.Min(t.FrameCount-1, Mathf.Min(stop, first + 2*pad) + pad);
            Measured = 0;
            for (int f=LoopIn; f<=LoopOut; ++f) if (t.PlayerObserved(player,f)) Measured++;
            // Open a lost target in a pile first. The existing split review
            // loop gives the coach both the measured approach and the finish.
            bool pile = t.Contact.Pile && player == t.Receiver &&
                first <= t.Contact.FinishIndex && stop > t.Contact.FinishIndex;
            priority = pile ? -1 : t.Throw.IsValid &&
                ((player == t.Receiver && stop >= t.Throw.End && first <= t.Throw.End + 2*t.FrameRate) ||
                 (player == t.Passer && stop >= t.Throw.Start-pad && first <= t.Throw.Start+1)) ? 0 :
                stop < t.FrameCount ? 1 : 2;
        }

        public static List<TrackingGap> Find(PlayTimeline t)
        {
            var result = new List<TrackingGap>();
            if (!t.Play.IsFilm || t.Play.simulated || t.Play.suggested || t.Play.reviewOnly) return result;
            int minFrames = Mathf.Max(2, Mathf.CeilToInt(.18f * t.FrameRate));
            for (int p=0; p<t.Players.Length; p++)
            {
                int f=0;
                while (f<t.FrameCount && !t.PlayerObserved(p,f)) f++;
                while (f<t.FrameCount)
                {
                    if (t.PlayerObserved(p,f)) { f++; continue; }
                    int first=f;
                    while (f<t.FrameCount && !t.PlayerObserved(p,f)) f++;
                    if (f-first>=minFrames) result.Add(new TrackingGap(t,p,first,f));
                }
            }
            result.Sort((a,b) => a.priority!=b.priority ? a.priority.CompareTo(b.priority) :
                a.First!=b.First ? a.First.CompareTo(b.First) : a.Player.CompareTo(b.Player));
            return result;
        }
    }
}
