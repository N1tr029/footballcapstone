using Hindsight.Data;
using UnityEngine;

namespace Hindsight.Playback
{
    /// <summary>Only the vertical component of a tracked pass needs to be reconstructed.</summary>
    public static class ThrowArc
    {
        static readonly string[] ReleaseEvents = { "pass_forward", "pass_shovel" };
        static readonly string[] ArrivalEvents =
        {
            "pass_arrived", "pass_outcome_caught", "pass_outcome_incomplete",
            "pass_outcome_interception", "pass_outcome_touchdown"
        };

        public readonly struct Window
        {
            public readonly int Start;
            public readonly int End;
            public readonly float Peak;
            public readonly int Tip;

            public Window(int start, int end, float peak, int tip = -1)
            {
                Start = start;
                End = end;
                Peak = peak;
                Tip = tip;
            }

            public bool IsValid => End > Start;
        }

        // Video can put several events on one frame. @event is only the first one.
        internal static bool Has(FrameData frame, string name) =>
            frame.@event == name || (frame.events != null && System.Array.IndexOf(frame.events, name) >= 0);

        internal static bool HasAny(FrameData frame, string[] names)
        {
            foreach (string name in names)
                if (Has(frame, name)) return true;
            return false;
        }

        public static Window FindWindow(FrameData[] frames, Vector2[] ballPositions, float frameRate = 10f)
        {
            int start = -1, tip = -1;
            for (int f = 0; f < frames.Length; f++)
            {
                if (start < 0)
                {
                    if (HasAny(frames[f], ReleaseEvents)) start = f;
                    continue;
                }
                if (Has(frames[f], "pass_tipped")) tip = f;
                if (HasAny(frames[f], ArrivalEvents))
                    return Flight(start, f, frameRate, tip);
            }
            return default;
        }

        internal static Window Flight(int start, int end, float rate, int tip)
        {
            // The apex above the straight release-to-catch line is g * flightTime² / 8.
            // A tipped throw starts a second, independent flight at the deflection.
            float seconds = (end - (tip > start && tip < end ? tip : start)) / rate;
            return new Window(start, end, Mathf.Clamp(10.73f * seconds * seconds / 8f, .18f, 12f), tip);
        }

        public static float HeightAt(in Window window, float frame)
        {
            if (!window.IsValid || frame <= window.Start || frame >= window.End) return 0f;
            if (window.Tip > window.Start && window.Tip < window.End)
            {
                if (frame <= window.Tip)
                    return .75f * Mathf.InverseLerp(window.Start, window.Tip, frame);
                float after = Mathf.InverseLerp(window.Tip, window.End, frame);
                return (.75f + 4f * window.Peak * after) * (1f - after);
            }
            float t = (frame - window.Start) / (window.End - window.Start);
            return 4f * window.Peak * t * (1f - t);
        }
    }
}
