using System;
using System.Collections.Generic;
using Hindsight.Cameras;
using Hindsight.Data;
using Hindsight.Playback;
using TMPro;
using UnityEngine;
using UnityEngine.EventSystems;
using UnityEngine.UI;

namespace Hindsight.UI
{
    /// <summary>
    /// Clickable versions of the keyboard controls, in one rounded bar above the play navigator:
    /// transport, speed, event jumps, a scrubber, loop points and the shortcuts list.
    /// </summary>
    public class ControlBar : MonoBehaviour
    {
        const float IconButtonWidth = 48f;
        const float IconSize = 36f;

        /// <summary>One button. Colors are recomputed every frame from its state, so a key press
        /// and a click always leave the bar showing the same thing.</summary>
        class Control
        {
            public Image Background;
            public Graphic Foreground;
            public Color ActiveColor = UiStyle.Text;
            public Func<bool> IsActive;
            public Func<bool> IsEnabled;
            public Func<string> Hint;
            public bool Hovered;
        }

        PlaybackController playback;
        PlayLoader loader;
        CameraRig cameras;
        Action<string> hoverChanged;
        Action showShortcuts;
        float fontSize;

        readonly List<Control> controls = new();
        Image playPauseIcon;
        TMP_Text tackleLabel, speedLabel;
        Control loopOut, loopClear;
        Slider scrubber;
        RectTransform predictionMarker, inMarker, outMarker, loopBand;
        float shownIn = -1f, shownOut = -1f;
        PlayTimeline shownTimeline;
        bool updatingScrubber;
        readonly List<GameObject> eventButtons = new();

        public void Init(PlaybackController playbackController, PlayLoader playLoader, CameraRig cameraRig,
            Action<string> onHoverChanged, Action onShowShortcuts, float textSize)
        {
            playback = playbackController;
            loader = playLoader;
            cameras = cameraRig;
            hoverChanged = onHoverChanged;
            showShortcuts = onShowShortcuts;
            fontSize = textSize;
            Build();
        }

        void Update()
        {
            if(eventButtons.Count>0)eventButtons[eventButtons.Count-1].SetActive(playback.Film==null);
            foreach (Control c in controls)
            {
                bool enabled = c.IsEnabled == null || c.IsEnabled();
                // A set loop point stays lit when the playhead is too close to
                // the other point to accept a replacement.
                bool active = c.IsActive != null && c.IsActive();
                bool hovered = c.Hovered && enabled;
                c.Background.color = active ? UiStyle.ActiveFill : (hovered ? UiStyle.HoverFill : Color.clear);
                c.Foreground.color = active ? c.ActiveColor
                    : !enabled ? UiStyle.TextDisabled
                    : hovered ? UiStyle.Text
                    : UiStyle.TextMuted;
            }
            foreach (var c in controls)
            {
                if(eventButtons.Contains(c.Background.gameObject))
                    c.Background.gameObject.SetActive(playback.Film==null && c.IsEnabled());
            }
            loopOut.Background.gameObject.SetActive(playback.LoopInFrame>=0);
            loopClear.Background.gameObject.SetActive(playback.LoopInFrame>=0);
            speedLabel.text = $"{PlaybackController.Speeds[playback.SpeedIndex]:0.##}x";
            playPauseIcon.color=ReviewUi.Mint;
            if (tackleLabel != null)
                tackleLabel.text = playback.Timeline?.Contact.Inferred == true ? "Finish*" : "Tackle";
            playPauseIcon.sprite = UiStyle.Icon(playback.IsPlaying ? UiStyle.Glyph.Pause : UiStyle.Glyph.Play);
            UpdateScrubber();
        }

        // ---------- Scrubber ----------

        void UpdateScrubber()
        {
            PlayTimeline t = playback.Timeline;
            scrubber.interactable = playback.CanPlay;
            if (t != shownTimeline || scrubber.maxValue != Mathf.Max(playback.LastFrame, .01f))
            {
                shownTimeline = t;
                updatingScrubber = true;
                scrubber.maxValue = Mathf.Max(playback.LastFrame, 0.01f);
                updatingScrubber = false;
                if (t == null) predictionMarker.gameObject.SetActive(false);
                else PlacePredictionMarker(t);
                shownIn = shownOut = float.NaN;
            }
            if (shownIn != playback.LoopInFrame || shownOut != playback.LoopOutFrame)
                PlaceLoopMarkers();
            updatingScrubber = true;
            scrubber.SetValueWithoutNotify(playback.CurrentFrame);
            updatingScrubber = false;

            // A selected slider also takes the arrow keys, which already step frames.
            if (EventSystem.current != null && EventSystem.current.currentSelectedGameObject == scrubber.gameObject &&
                UnityEngine.InputSystem.Mouse.current?.leftButton.isPressed != true)
                EventSystem.current.SetSelectedGameObject(null);
        }

        void PlaceLoopMarkers()
        {
            shownIn = playback.LoopInFrame;
            shownOut = playback.LoopOutFrame;
            inMarker.gameObject.SetActive(shownIn >= 0f);
            outMarker.gameObject.SetActive(playback.HasLoop);
            loopBand.gameObject.SetActive(playback.HasLoop);
            if (shownIn < 0f) return;
            inMarker.anchorMin = inMarker.anchorMax = new Vector2(shownIn / scrubber.maxValue, .5f);
            if (!playback.HasLoop) return;
            outMarker.anchorMin = outMarker.anchorMax = new Vector2(shownOut / scrubber.maxValue, .5f);
            loopBand.anchorMin = inMarker.anchorMin;
            loopBand.anchorMax = outMarker.anchorMax;
        }

        /// <summary>On a suggested play, a gold tick where recorded frames end and the model's prediction begins.</summary>
        void PlacePredictionMarker(PlayTimeline t)
        {
            int start = -1;
            if ((t.Play.suggested || t.Play.scenario!=null) && t.Play.simulationStartFrameId > 0)
                start = Array.FindIndex(t.Play.frames, f => f.frameId >= t.Play.simulationStartFrameId);
            predictionMarker.gameObject.SetActive(start > 0 && t.LastFrame > 0);
            if (start <= 0 || t.LastFrame <= 0) return;
            float x = start / t.LastFrame;
            predictionMarker.anchorMin = new Vector2(x, 0.5f);
            predictionMarker.anchorMax = new Vector2(x, 0.5f);
        }

        void OnScrub(float frame)
        {
            if (!updatingScrubber) playback.Scrub(frame);
        }

        // ---------- Build ----------

        void Build()
        {
            var bar = gameObject.AddComponent<Image>();
            bar.sprite = UiStyle.Rounded(12);
            bar.type = Image.Type.Sliced;
            bar.color = UiStyle.Bar;

            var row = gameObject.AddComponent<HorizontalLayoutGroup>();
            row.padding = new RectOffset(8, 8, 5, 5);
            row.spacing = 2f;
            row.childAlignment = TextAnchor.MiddleLeft;
            row.childControlWidth = row.childControlHeight = true;
            row.childForceExpandWidth = false;
            row.childForceExpandHeight = true;


            AddIconButton(UiStyle.Glyph.Restart, playback.Restart, () => playback.HasLoop ? "Restart loop (R)" : "Restart (R)");
            AddIconButton(UiStyle.Glyph.StepBack, () => playback.Step(-1), () => "Back one frame (Left)");
            playPauseIcon = (Image)AddIconButton(UiStyle.Glyph.Play, playback.TogglePlay, () => "Play / pause (Space)").Foreground;
            AddIconButton(UiStyle.Glyph.StepForward, () => playback.Step(+1), () => "Forward one frame (Right)");


            AddDivider();
            speedLabel=(TMP_Text)AddTextButton("1x",76f,
                () => playback.SetSpeedIndex((playback.SpeedIndex+1)%PlaybackController.Speeds.Length),
                hint: () => "Cycle playback speed (1–4)").Foreground;

            AddDivider();
            int firstMoment = transform.childCount;
            AddMoment("Snap", t => t.HasSnap ? t.SnapIndex : -1);
            AddMoment("Throw", t => t.Throw.IsValid ? t.Throw.Start : -1);
            AddMoment("Arrival", t => t.Throw.IsValid ? t.Throw.End : -1);
            AddMoment("Fumble", t => t.FumbleIndex);
            tackleLabel = AddMoment("Tackle", t => t.Contact.FinishIndex).Foreground as TMP_Text;
            AddDivider();
            for (int i = firstMoment; i < transform.childCount; i++) eventButtons.Add(transform.GetChild(i).gameObject);
            BuildScrubber();

            AddDivider();
            AddTextButton("Loop in", 94f, playback.MarkIn,
                active: () => playback.LoopInFrame >= 0f, enabled: () => playback.CanMarkIn,
                hint: () => "Set the start of a new loop (I)").ActiveColor = ReviewUi.Mint;
            loopOut=AddTextButton("Loop out", 102f, playback.MarkOut,
                active: () => playback.HasLoop, enabled: () => playback.CanMarkOut,
                hint: () => playback.LoopInFrame < 0f ? "Set Loop in first (I)"
                    : "Choose a later frame and loop back to the start (O)");
            loopOut.ActiveColor=ReviewUi.Mint;
            loopClear=AddTextButton("Clear", 70f, playback.ClearLoop, enabled: () => playback.LoopInFrame >= 0f,
                hint: () => "Clear loop points and keep the current frame (X)");
            AddDivider();
            AddTextButton("Shortcuts", 108f, showShortcuts, hint: () => "Keyboard shortcuts (?)");
        }

        Control AddMoment(string label, Func<PlayTimeline, int> frame)
        {
            int Target() => playback.Timeline == null ? -1 : frame(playback.Timeline);
            return AddTextButton(label, 84f, () => playback.Scrub(Target()),
                active: () => Mathf.Abs(playback.CurrentFrame - Target()) < .5f,
                enabled: () => Target() >= 0,
                hint: () => Target() < 0 ? $"No {label.ToLowerInvariant()} on this play" :
                    label == "Tackle" && playback.Timeline.Contact.Inferred ?
                        "Pause at the estimated finish and check the original footage" :
                    $"Pause at {label.ToLowerInvariant()}   ·   {Target() / playback.Timeline.FrameRate:0.00}s");
        }

        Control AddIconButton(UiStyle.Glyph glyph, Action onClick, Func<string> hint,
            Func<bool> enabled = null, float width = IconButtonWidth)
        {
            GameObject go = CreateButtonRoot(glyph.ToString(), width);
            var iconGo = new GameObject("Icon", typeof(RectTransform));
            iconGo.transform.SetParent(go.transform, false);
            var iconRect = (RectTransform)iconGo.transform;
            iconRect.anchorMin = iconRect.anchorMax = new Vector2(0.5f, 0.5f);
            iconRect.sizeDelta = new Vector2(IconSize, IconSize);
            var icon = iconGo.AddComponent<Image>();
            icon.sprite = UiStyle.Icon(glyph);
            icon.raycastTarget = false;
            return Register(go, icon, onClick, null, enabled, hint);
        }

        Control AddTextButton(string label, float width, Action onClick,
            Func<bool> active = null, Func<bool> enabled = null, Func<string> hint = null)
        {
            GameObject go = CreateButtonRoot(label, width);
            var textGo = new GameObject("Label", typeof(RectTransform));
            textGo.transform.SetParent(go.transform, false);
            var textRect = (RectTransform)textGo.transform;
            textRect.anchorMin = Vector2.zero;
            textRect.anchorMax = Vector2.one;
            textRect.offsetMin = textRect.offsetMax = Vector2.zero;
            var text = textGo.AddComponent<TextMeshProUGUI>();
            text.text = label;
            text.fontSize = Mathf.Max(18,fontSize * .72f);
            text.alignment = TextAlignmentOptions.Center;
            text.textWrappingMode = TextWrappingModes.NoWrap;
            text.raycastTarget = false;
            return Register(go, text, onClick, active, enabled, hint);
        }

        GameObject CreateButtonRoot(string objectName, float width)
        {
            var go = new GameObject(objectName, typeof(RectTransform));
            go.transform.SetParent(transform, false);
            go.AddComponent<LayoutElement>().preferredWidth = width;
            var background = go.AddComponent<Image>();
            background.sprite = UiStyle.Rounded(8);
            background.type = Image.Type.Sliced;
            background.color = Color.clear; // still receives clicks
            return go;
        }

        Control Register(GameObject go, Graphic foreground, Action onClick,
            Func<bool> active, Func<bool> enabled, Func<string> hint)
        {
            var control = new Control
            {
                Background = go.GetComponent<Image>(),
                Foreground = foreground,
                IsActive = active,
                IsEnabled = enabled,
                Hint = hint,
            };
            var cell = go.AddComponent<NavCell>();
            cell.Clicked = () =>
            {
                if (control.IsEnabled == null || control.IsEnabled()) onClick();
            };
            cell.Hovered = on =>
            {
                control.Hovered = on;
                hoverChanged?.Invoke(on ? control.Hint?.Invoke() : null);
            };
            controls.Add(control);
            return control;
        }

        void AddDivider()
        {
            var go = new GameObject("Divider", typeof(RectTransform));
            go.transform.SetParent(transform, false);
            go.AddComponent<LayoutElement>().preferredWidth = 13f;
            var line = new GameObject("Line", typeof(RectTransform)).GetComponent<RectTransform>();
            line.SetParent(go.transform, false);
            line.anchorMin = new Vector2(0.5f, 0.25f);
            line.anchorMax = new Vector2(0.5f, 0.75f);
            line.sizeDelta = new Vector2(1f, 0f);
            var image = line.gameObject.AddComponent<Image>();
            image.color = UiStyle.Divider;
            image.raycastTarget = false;
        }

        void BuildScrubber()
        {
            GameObject root = DefaultControls.CreateSlider(new DefaultControls.Resources());
            root.name = "Scrubber";
            root.transform.SetParent(transform, false);
            var layout = root.AddComponent<LayoutElement>();
            layout.minWidth = 160f;
            layout.flexibleWidth = 1f;

            scrubber = root.GetComponent<Slider>();
            scrubber.navigation = new Navigation { mode = Navigation.Mode.None };
            scrubber.transition = Selectable.Transition.None;
            scrubber.minValue = 0f;
            scrubber.wholeNumbers = false;
            scrubber.onValueChanged.AddListener(OnScrub);

            // The whole height of the bar takes clicks, not just the 4 px track. Slider already jumps
            // to a click away from the thumb (and keeps dragging from there); it just needs a hit area.
            var hitArea = root.AddComponent<Image>();
            hitArea.color = Color.clear;

            // A thin rounded track with a filled part and a small round handle.
            var background = (RectTransform)root.transform.Find("Background");
            StyleBar(background, UiStyle.Track);
            var fillArea = (RectTransform)root.transform.Find("Fill Area");
            fillArea.anchorMin = new Vector2(0f, 0.5f);
            fillArea.anchorMax = new Vector2(1f, 0.5f);
            fillArea.sizeDelta = new Vector2(fillArea.sizeDelta.x, 4f);
            var fill = (RectTransform)fillArea.Find("Fill");
            fill.GetComponent<Image>().sprite = UiStyle.Rounded(2);
            fill.GetComponent<Image>().type = Image.Type.Sliced;
            fill.GetComponent<Image>().color = UiStyle.TrackFill;

            // Track, fill and thumb share the same inset, so the fill ends at the thumb's center and the
            // thumb never pokes past the bar at either end.
            const float inset = ThumbSize / 2f + 2f;
            var slideArea = (RectTransform)root.transform.Find("Handle Slide Area");
            slideArea.offsetMin = new Vector2(inset, 0f);
            slideArea.offsetMax = new Vector2(-inset, 0f);
            fillArea.offsetMin = new Vector2(inset, fillArea.offsetMin.y);
            fillArea.offsetMax = new Vector2(-inset, fillArea.offsetMax.y);
            fill.sizeDelta = new Vector2(0f, fill.sizeDelta.y);

            // Slider stretches its handle to the full height of the slide area (it rewrites the y
            // anchors every update), which turned a round sprite into a blurry, clipped oval. So the
            // handle is an invisible grab area, and the visible thumb is a fixed-size child circle.
            var handle = (RectTransform)slideArea.Find("Handle");
            handle.sizeDelta = new Vector2(ThumbSize + 8f, 0f);
            var handleImage = handle.GetComponent<Image>();
            handleImage.sprite = null;
            handleImage.color = Color.clear;
            AddThumbLayer(handle, "ThumbShadow", ThumbSize + 4f, new Color(0f, 0f, 0f, 0.35f));
            AddThumbLayer(handle, "Thumb", ThumbSize, Color.white);

            // Behind the thumb and the gold prediction tick. The band and both
            // mint end stops use the same inset as the actual slider position.
            inMarker = LoopGraphic(slideArea, "LoopIn", new Vector2(3f, 22f), ReviewUi.Mint);
            outMarker = LoopGraphic(slideArea, "LoopOut", new Vector2(3f, 22f), ReviewUi.Mint);
            loopBand = LoopGraphic(slideArea, "LoopRange", new Vector2(0f, 9f), new Color32(91, 228, 181, 130));

            // Shares the handle's slide area, so its x matches the handle's at the same frame.
            predictionMarker = new GameObject("PredictionStart", typeof(RectTransform)).GetComponent<RectTransform>();
            predictionMarker.SetParent(slideArea, false);
            predictionMarker.SetSiblingIndex(handle.GetSiblingIndex());
            predictionMarker.sizeDelta = new Vector2(3f, 12f);
            var markerImage = predictionMarker.gameObject.AddComponent<Image>();
            markerImage.sprite = UiStyle.Rounded(1);
            markerImage.type = Image.Type.Sliced;
            markerImage.color = UiStyle.Accent;
            markerImage.raycastTarget = false;
            predictionMarker.gameObject.SetActive(false);

            var cell = root.AddComponent<NavCell>();
            cell.Hovered = on => hoverChanged?.Invoke(on
                ? "Click or drag to scrub. On a suggested play, the gold tick is where the model's prediction starts."
                : null);
        }

        const float ThumbSize = 14f;

        static RectTransform LoopGraphic(RectTransform parent, string name, Vector2 size, Color color)
        {
            var rect = new GameObject(name, typeof(RectTransform)).GetComponent<RectTransform>();
            rect.SetParent(parent, false);
            rect.SetAsFirstSibling();
            rect.sizeDelta = size;
            var image = rect.gameObject.AddComponent<Image>();
            image.color = color;
            image.raycastTarget = false;
            rect.gameObject.SetActive(false);
            return rect;
        }

        static void AddThumbLayer(RectTransform handle, string name, float size, Color color)
        {
            var rect = new GameObject(name, typeof(RectTransform)).GetComponent<RectTransform>();
            rect.SetParent(handle, false);
            rect.anchorMin = rect.anchorMax = rect.pivot = new Vector2(0.5f, 0.5f);
            rect.sizeDelta = new Vector2(size, size);
            var image = rect.gameObject.AddComponent<Image>();
            image.sprite = UiStyle.Circle();
            image.color = color;
            image.raycastTarget = false;
        }

        static void StyleBar(RectTransform rect, Color color)
        {
            rect.anchorMin = new Vector2(0f, 0.5f);
            rect.anchorMax = new Vector2(1f, 0.5f);
            rect.sizeDelta = new Vector2(0f, 4f);
            var image = rect.GetComponent<Image>();
            image.sprite = UiStyle.Rounded(2);
            image.type = Image.Type.Sliced;
            image.color = color;
        }
    }
}
