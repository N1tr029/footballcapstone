using System;
using System.Collections;
using Hindsight.Playback;
using TMPro;
using UnityEngine;
using UnityEngine.Networking;
using UnityEngine.UI;

namespace Hindsight.UI
{
    /// <summary>Follow a detected person on the full recording's clock.
    /// Image tracks are local to the shot and never enter the 3D roster.</summary>
    internal sealed class FilmFollow
    {
        [Serializable] sealed class Batch { public float fps; public Track[] tracks; }
        [Serializable] sealed class Track { public Sample[] samples; }
        [Serializable] sealed class Sample { public int frame; public float[] box; }

        readonly SourcePreview preview;
        readonly PlaybackController playback;
        readonly RectTransform controls, outline;
        readonly TextMeshProUGUI caption;
        Batch batch;
        int current, generation;
        int shown = -1;
        bool onScreen;
        internal bool Active => batch != null;
        internal bool Visible => Active && outline.gameObject.activeInHierarchy;

        internal static RectTransform NewOutline(RectTransform picture,string name)
        {
            var outline = ReviewUi.Rect(picture, name, 0, 0, 0, 0);
            outline.pivot = Vector2.one * .5f;
            for (int i = 0; i < 4; i++)
            {
                var edge = ReviewUi.Rect(outline, "Edge", 0, 0, 0, 0);
                bool vertical = i < 2;
                float side = i % 2;
                edge.anchorMin = vertical ? new Vector2(side, 0) : new Vector2(0, side);
                edge.anchorMax = vertical ? new Vector2(side, 1) : new Vector2(1, side);
                edge.pivot = Vector2.one * .5f;
                edge.sizeDelta = vertical ? new Vector2(3, 0) : new Vector2(0, 3);
                var line = edge.gameObject.AddComponent<Image>();
                line.color = ReviewUi.Mint;
                line.raycastTarget = false;
            }
            return outline;
        }

        internal FilmFollow(SourcePreview owner, PlaybackController player, RectTransform picture, RectTransform panel)
        {
            preview = owner;
            playback = player;
            outline = NewOutline(picture, "Film observation");
            controls = ReviewUi.Panel(panel, "Follow on film", 12, 12, 382, 56);
            // The whiteboard occupies the upper left even in footage-only mode.
            controls.anchorMin = controls.anchorMax = controls.pivot = Vector2.one;
            controls.anchoredPosition = new Vector2(-12, -12);
            ReviewUi.Button(controls, "‹", 7, 7, 42, 42, () => Select(-1));
            ReviewUi.Button(controls, "›", 55, 7, 42, 42, () => Select(1));
            caption = ReviewUi.Text(controls, "", 110, 4, 182, 48, 16, ReviewUi.Mint);
            ReviewUi.Button(controls, "Hide", 295, 7, 80, 42, Clear);
            Clear();
        }

        internal void Clear()
        {
            generation++;
            batch = null;
            shown = -1;
            controls.gameObject.SetActive(false);
            outline.gameObject.SetActive(false);
        }

        internal IEnumerator Open(string url, int start, int stop, bool follow)
        {
            Clear();
            int request = generation;
            while (request == generation && !playback.CanPlay && !preview.Failed) yield return null;
            if (request != generation || playback.Film == null || preview.Failed) yield break;
            if (stop > start + 1)
            {
                playback.Scrub(start);
                playback.MarkIn();
                playback.Scrub(stop - 1);
                playback.MarkOut();
                preview.SyncRep();
            }
            if (!follow) yield break;
            using var get = UnityWebRequest.Get(url);
            yield return get.SendWebRequest();
            if (request != generation || get.result != UnityWebRequest.Result.Success) yield break;
            var next = JsonUtility.FromJson<Batch>(get.downloadHandler.text);
            if (next?.tracks == null || next.tracks.Length == 0 || next.fps <= 0) yield break;
            batch = next;
            current = 0;
            controls.gameObject.SetActive(true);
            Select(0);
        }

        void Select(int delta)
        {
            if (batch == null) return;
            current = (current + delta + batch.tracks.Length) % batch.tracks.Length;
            var samples = batch.tracks[current].samples;
            playback.SeekFrame(samples[0].frame * playback.FrameRate / batch.fps);
            preview.SyncRep();
        }

        internal void Draw(double presented)
        {
            if (batch == null) return;
            var points = batch.tracks[current].samples;
            double frame = presented * batch.fps;
            Sample nearest = null;
            double best = .055 * batch.fps;
            foreach (var point in points)
            {
                double diff = Math.Abs(frame - point.frame);
                if (diff <= best) { best = diff; nearest = point; }
            }
            // Only show the nearest measured box, never a stale box through a gap.
            var box = nearest?.box;
            bool visible = box != null && box.Length == 4;
            outline.gameObject.SetActive(visible);
            if (current != shown || visible != onScreen)
            {
                shown = current;
                onScreen = visible;
                caption.text = $"Film only   ·   {current+1} / {batch.tracks.Length}\n" +
                    (visible ? "Person detected" : "Outside this track");
            }
            if (!visible) return;
            outline.anchorMin = new Vector2(box[0], 1 - box[3]);
            outline.anchorMax = new Vector2(box[2], 1 - box[1]);
            outline.offsetMin = outline.offsetMax = Vector2.zero;
        }
    }
}
