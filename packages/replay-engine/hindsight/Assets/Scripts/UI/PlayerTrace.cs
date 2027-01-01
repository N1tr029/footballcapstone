using System;
using System.Collections.Generic;
using Hindsight.Cameras;
using Hindsight.Data;
using Hindsight.Playback;
using TMPro;
using UnityEngine;
using UnityEngine.EventSystems;
using UnityEngine.InputSystem;
using UnityEngine.Rendering;
using UnityEngine.UI;

namespace Hindsight.UI
{
    /// <summary>Click a player in the reconstruction to inspect the last two seconds
    /// of their path. Sample the same timeline as the rig, including on reverse seeks.</summary>
    public sealed class PlayerTrace : MonoBehaviour
    {
        public int SelectedIndex { get; private set; } = -1;

        static readonly Color Recorded = new Color32(106, 252, 215, 255);
        static readonly Color Alternate = new Color32(255, 197, 80, 255);
        readonly List<RaycastResult> hits = new();
        PlaybackController playback;
        CameraRig cameras;
        Func<bool> canPick;
        GameObject field;
        Material paint, border;
        LineRenderer ring, outline, trail;
        RectTransform card;
        RectTransform jerseyTools, conflictBar;
        Button review, applyReview, skipReview, closeReview;
        TextMeshProUGUI reviewText, reviewPrompt, skipText;
        bool reviewing, confirmSkip;
        int reviewFrame = -1;
        TMP_InputField jersey;
        Button saveNumber, resetNumber, swap, undo, tackle;
        bool choosingTackle;
        TextMeshProUGUI tackleText;
        TextMeshProUGUI title, detail, swapText, undoText, local;
        int swapFrame = -1, partner = -1;
        Vector3[] path = Array.Empty<Vector3>();
        int lastSample = -1;
        bool alternate, priorNumber;

        public void Init(PlaybackController playback, CameraRig cameras, Func<bool> canPick)
        {
            this.playback = playback;
            this.cameras = cameras;
            this.canPick = canPick;
            playback.PlayChanged += Clear;

            // World-space ink stays on the turf, behind bodies and beneath the HUD.
            field = new GameObject("Player path");
            field.transform.SetParent(playback.transform, false);
            var shader = Shader.Find("Universal Render Pipeline/Unlit");
            paint = new Material(shader);
            border = new Material(shader) { color = ReviewUi.Ink };
            outline = Line("Selection edge", border, .18f, true);
            ring = Line("Selected player", paint, .105f, true);
            trail = Line("Recent path", paint, .125f, false);
            trail.widthCurve = AnimationCurve.Linear(0, 1, 1, .24f);
            field.SetActive(false);

            card = ReviewUi.Panel(transform, "Player readout", 0, 0, 312, 68, new Color32(9, 22, 31, 243));
            card.GetComponent<Image>().raycastTarget = false;
            card.pivot = new Vector2(0, 0);
            title = ReviewUi.Text(card, "Selected player", 15, 6, 282, 28, 21);
            title.fontStyle = FontStyles.Bold;
            title.enableAutoSizing = true;
            title.fontSizeMin = 15;
            title.fontSizeMax = 21;
            detail = ReviewUi.Text(card, "Recent movement", 15, 35, 282, 25, 17);
            title.textWrappingMode = detail.textWrappingMode = TextWrappingModes.NoWrap;
            title.overflowMode = detail.overflowMode = TextOverflowModes.Truncate;
            title.richText = false;
            jerseyTools = ReviewUi.Rect(card, "Player assignments", 14, 69, 284, 152);
            var input = ReviewUi.Panel(jerseyTools, "Jersey number", 0, 0, 69, 36, new Color32(38, 59, 74, 255));
            jersey = input.gameObject.AddComponent<TMP_InputField>();
            jersey.textViewport = input;
            jersey.textComponent = ReviewUi.Text(input, "", 8, 3, 53, 30, 18);
            jersey.placeholder = ReviewUi.Text(input, "#", 8, 3, 53, 30, 18, UiStyle.TextMuted);
            jersey.characterValidation = TMP_InputField.CharacterValidation.Digit;
            jersey.characterLimit = 2;
            jersey.onSelect.AddListener(_ => { if (playback.IsPlaying) playback.TogglePlay(); });
            jersey.onSubmit.AddListener(_ => SetNumber(false));
            saveNumber = ReviewUi.Button(jerseyTools, "Set jersey", 78, 0, 115, 36, () => SetNumber(false), true);
            resetNumber = ReviewUi.Button(jerseyTools, "Reset", 202, 0, 82, 36, () => SetNumber(true));
            saveNumber.GetComponentInChildren<TextMeshProUGUI>().fontSize = 17;
            resetNumber.GetComponentInChildren<TextMeshProUGUI>().fontSize = 17;
            swap = ReviewUi.Button(jerseyTools, "Swap tracks", 0, 43, 157, 36, () => ChoosePair(false));
            tackle = ReviewUi.Button(jerseyTools, "Tackled by…", 0, 86, 284, 36, () => ChoosePair(true));
            tackleText = tackle.GetComponentInChildren<TextMeshProUGUI>();
            undo = ReviewUi.Button(jerseyTools, "Undo edit", 166, 43, 118, 36, UndoOrCancel);
            swapText = swap.GetComponentInChildren<TextMeshProUGUI>();
            undoText = undo.GetComponentInChildren<TextMeshProUGUI>();
            foreach (var label in new[] { swapText, undoText, detail })
            {
                label.enableAutoSizing = true;
                label.fontSizeMin = 13;
                label.fontSizeMax = 17;
                label.richText = false;
                label.textWrappingMode = TextWrappingModes.NoWrap;
            }
            local = ReviewUi.Text(jerseyTools, "", 0, 126, 284, 24, 14, UiStyle.TextMuted);
            local.richText = false;
            card.gameObject.SetActive(false);

            conflictBar = ReviewUi.Panel(transform, "Held edit", 0, 0, 312, 42, new Color32(9, 22, 31, 247));
            conflictBar.pivot = Vector2.zero;
            review = ReviewUi.Button(conflictBar, "Review edit", 4, 3, 304, 36, BeginReview);
            reviewText = review.GetComponentInChildren<TextMeshProUGUI>();
            reviewPrompt = ReviewUi.Text(conflictBar, "", 10, 3, 292, 68, 16, Alternate);
            applyReview = ReviewUi.Button(conflictBar, "Relink", 8, 75, 93, 36, () => Decide(false), true);
            skipReview = ReviewUi.Button(conflictBar, "Skip edit", 108, 75, 99, 36, () => Decide(true));
            skipText = skipReview.GetComponentInChildren<TextMeshProUGUI>();
            closeReview = ReviewUi.Button(conflictBar, "Cancel", 214, 75, 90, 36, EndReview);
            foreach (var text in conflictBar.GetComponentsInChildren<TextMeshProUGUI>())
            {
                text.richText = false;
                text.enableAutoSizing = true;
                text.fontSizeMin = 12;
                text.fontSizeMax = 17;
            }
            conflictBar.gameObject.SetActive(false);
        }

        void BeginReview()
        {
            if (playback.Assignments?.Reviewable != true) return;
            Clear(playback.Timeline);
            reviewing = true;
            playback.Scrub(playback.Assignments.ReviewFrame);
            ReviewPrompt();
        }

        void EndReview()
        {
            Clear(playback.Timeline);
        }

        void ReviewPrompt(string message = null)
        {
            var edits = playback.Assignments;
            reviewFrame = Mathf.RoundToInt(playback.CurrentFrame);
            string selected = SelectedIndex < 0 ? "" : playback.Timeline.Players[SelectedIndex].trackId;
            bool ready = SelectedIndex >= 0 && (!edits.NeedsPair || partner >= 0);
            applyReview.interactable = ready && !confirmSkip;
            skipText.text = confirmSkip ? "Confirm" : "Skip edit";
            string prompt = SelectedIndex < 0 ? "Click a tracked player to relink" :
                !edits.NeedsPair ? $"Apply label to {selected}?" :
                edits.RelinkingTackle ? (partner < 0 ? $"{selected} · click the tackler" :
                    $"{selected} tackled by {playback.Timeline.Players[partner].trackId}?") :
                partner < 0 ? $"{selected} · click the other teammate" :
                $"Swap {selected} + {playback.Timeline.Players[partner].trackId} from here?";
            reviewPrompt.text = $"{edits.HeldLabel}   ·   {reviewFrame / playback.FrameRate:0.00}s\n" +
                $"{edits.Conflict} · {edits.HeldCount} held\n" +
                (message ?? (confirmSkip ? "Skip just this edit? Later edits stay." : prompt));
        }

        void Decide(bool skip)
        {
            if (!reviewing || playback.IsPlaying || playback.Assignments?.Reviewable != true) return;
            if (skip && !confirmSkip) { confirmSkip = true; ReviewPrompt(); return; }
            if (!skip && (!applyReview.interactable || Mathf.Abs(playback.CurrentFrame - reviewFrame) > .01f)) return;
            if (!playback.ReviewAssignment(skip, SelectedIndex, partner))
            {
                confirmSkip = false;
                ReviewPrompt(playback.Assignments.Error);
                return;
            }
            cameras.FollowPlayer(cameras.FollowedPlayerId);
            EndReview();
            if (EventSystem.current) EventSystem.current.SetSelectedGameObject(null);
        }

        void ReviewControls()
        {
            if (reviewing && (playback.IsPlaying || Keyboard.current?.escapeKey.wasPressedThisFrame == true ||
                playback.Assignments?.Reviewable != true)) EndReview();
            bool shown = playback.Assignments?.Reviewable == true;
            conflictBar.gameObject.SetActive(shown);
            if (!shown) return;
            var bounds = cameras.ActiveCamera.pixelRect;
            var parent = (RectTransform)transform;
            RectTransformUtility.ScreenPointToLocalPointInRectangle(parent, bounds.min, null, out Vector2 low);
            conflictBar.localPosition = low + new Vector2(16,16);
            conflictBar.sizeDelta = new Vector2(312, reviewing ? 119 : 42);
            review.gameObject.SetActive(!reviewing);
            reviewPrompt.gameObject.SetActive(reviewing);
            applyReview.gameObject.SetActive(reviewing);
            skipReview.gameObject.SetActive(reviewing);
            closeReview.gameObject.SetActive(reviewing);
            var edits = playback.Assignments;
            if (!reviewing)
            {
                // Keep the collapsed control compact on split-screen film.
                if (reviewFrame != edits.ReviewFrame)
                {
                    reviewFrame = edits.ReviewFrame;
                    reviewText.text = $"Review edit · {edits.HeldLabel} · {reviewFrame / playback.FrameRate:0.00}s";
                }
            }
            else if (Mathf.Abs(playback.CurrentFrame - reviewFrame) > .01f)
            {
                playback.Scrub(Mathf.Round(playback.CurrentFrame));
                SelectedIndex = partner = -1;
                confirmSkip = false;
                Hide();
                ReviewPrompt();
            }
        }

        LineRenderer Line(string name, Material material, float width, bool loop)
        {
            var line = new GameObject(name).AddComponent<LineRenderer>();
            line.transform.SetParent(field.transform, false);
            line.transform.rotation = Quaternion.Euler(90, 0, 0);
            line.alignment = LineAlignment.TransformZ;
            line.sharedMaterial = material;
            line.shadowCastingMode = ShadowCastingMode.Off;
            line.receiveShadows = false;
            line.useWorldSpace = !loop;
            line.loop = loop;
            line.widthMultiplier = width;
            line.numCapVertices = 3;
            line.numCornerVertices = 3;
            line.positionCount = loop ? 48 : 0;
            for (int i = 0; i < line.positionCount; i++)
            {
                float a = i * 2f * Mathf.PI / line.positionCount;
                line.SetPosition(i, new Vector3(Mathf.Cos(a), Mathf.Sin(a), 0f) * .73f);
            }
            return line;
        }

        bool Available => playback != null && playback.Timeline != null && cameras != null &&
            !cameras.IsFollowView && cameras.ActiveCamera != null && cameras.ActiveCamera.isActiveAndEnabled &&
            (canPick == null || canPick());

        void LateUpdate()
        {
            if (!Available)
            {
                if (reviewing) EndReview();
                conflictBar?.gameObject.SetActive(false);
                CancelSwap(); Hide(); return;
            }
            ReviewControls();
            if (swapFrame >= 0 && (playback.IsPlaying || Mathf.Abs(playback.CurrentFrame - swapFrame) > .01f ||
                Keyboard.current?.escapeKey.wasPressedThisFrame == true)) CancelSwap();
            var mouse = Mouse.current;
            if (mouse != null && mouse.leftButton.wasPressedThisFrame) Pick(mouse.position.ReadValue());
            if (SelectedIndex < 0) return;

            var timeline = playback.Timeline;
            float frame = Mathf.Min(playback.CurrentFrame, timeline.LastFrame);
            if (!playback.ShowPlayer(SelectedIndex, frame)) { Hide(); return; }

            Vector2 xy = timeline.PlayerPosition(SelectedIndex, frame);
            Vector3 point = new(xy.x, .065f, xy.y);
            Camera camera = cameras.ActiveCamera;
            Rect bounds = camera.pixelRect;
            Vector3 screen = camera.WorldToScreenPoint(point);
            if (screen.z <= 0 || !bounds.Contains(screen)) { Hide(); return; }

            field.SetActive(true);
            outline.transform.position = point;
            ring.transform.position = point + Vector3.up * .018f;
            DrawPath(timeline, frame, point);

            // Pin the readout inside the camera, away from the marker tools and
            // transport bar. Only permit the card where it fits in the viewport.
            var parent = (RectTransform)transform;
            RectTransformUtility.ScreenPointToLocalPointInRectangle(parent, bounds.min, null, out Vector2 low);
            RectTransformUtility.ScreenPointToLocalPointInRectangle(parent, bounds.max, null, out Vector2 high);
            float offset = conflictBar.gameObject.activeSelf ? 50 : 0;
            card.gameObject.SetActive(!reviewing && high.x - low.x >= 344 && high.y - low.y >= card.sizeDelta.y + 32 + offset);
            card.localPosition = low + new Vector2(16, 16 + offset);
            int sample = Mathf.RoundToInt(frame);
            if (sample == lastSample) return;
            lastSample = sample;
            detail.text = Readout(timeline, sample);
        }

        // Exclude all UI hits, including the local jersey editor.
        public void Pick(Vector2 screenPoint)
        {
            if (!Available || !cameras.ActiveCamera.pixelRect.Contains(screenPoint)) return;
            EventSystem events = EventSystem.current;
            if (events != null)
            {
                events.RaycastAll(new PointerEventData(events) { position = screenPoint }, hits);
                foreach (var hit in hits)
                    if (hit.module is GraphicRaycaster) return;
            }
            Camera camera = cameras.ActiveCamera;
            var timeline = playback.Timeline;
            int nearest = -1;
            float best = float.PositiveInfinity;
            for (int i = 0; i < playback.PlayerViews.Count; i++)
            {
                if (!playback.ShowPlayer(i, playback.CurrentFrame)) continue;
                PlayerView player = playback.PlayerViews[i];
                Vector3 foot = player.transform.position;
                Vector3 from = camera.WorldToScreenPoint(foot);
                if (from.z <= 0) continue;
                // The screen-space body axis collapses to a point when overhead.
                Vector2 axis = camera.WorldToScreenPoint(foot + Vector3.up * player.EyeHeight) - from;
                Vector2 delta = screenPoint - (Vector2)from;
                float t = Mathf.Clamp01(Vector2.Dot(delta, axis) / Mathf.Max(.01f, axis.sqrMagnitude));
                float distance = (delta - axis * t).magnitude;
                float radius = Vector3.Distance(camera.WorldToScreenPoint(foot + camera.transform.right * .56f), from);
                if (distance > Mathf.Max(9f, radius) || distance >= best) continue;
                best = distance;
                nearest = i;
            }
            if (reviewing)
            {
                confirmSkip = false;
                if (nearest < 0 || !timeline.PlayerObserved(nearest, reviewFrame))
                {
                    SelectedIndex = partner = -1;
                    Hide();
                    ReviewPrompt("Pick a tracked player");
                    return;
                }
                if (playback.Assignments.NeedsPair && SelectedIndex >= 0 && nearest != SelectedIndex)
                {
                    partner = nearest;
                    ReviewPrompt();
                    return;
                }
                partner = -1;
                if (nearest == SelectedIndex) { SelectedIndex = -1; Hide(); ReviewPrompt(); return; }
            }
            if (swapFrame >= 0)
            {
                if (nearest < 0 || nearest == SelectedIndex) return;
                var selected = timeline.Players[SelectedIndex];
                var other = timeline.Players[nearest];
                bool sameTeam=other.club==selected.club;
                if ((choosingTackle ? sameTeam : !sameTeam) || !timeline.PlayerObserved(nearest, swapFrame))
                {
                    detail.text = choosingTackle ? "Pick a tracked opponent" : "Pick a tracked teammate";
                    partner = -1;
                    RefreshActions();
                    return;
                }
                partner = nearest;
                detail.text = choosingTackle ? $"{selected.trackId} tackled by {other.trackId}?" :
                    $"Swap {selected.trackId} and {other.trackId} from here?";
                RefreshActions();
                return;
            }
            if (nearest < 0 || nearest == SelectedIndex) { Clear(timeline); return; }

            SelectedIndex = nearest;
            if (reviewing) ReviewPrompt();
            lastSample = -1;
            alternate = timeline.Play.simulated || timeline.Play.suggested;
            paint.color = detail.color = alternate ? Alternate : Recorded;
            PlayerInfo info = timeline.Players[nearest];
            bool editable = playback.Assignments != null && !string.IsNullOrEmpty(info.trackId);
            jerseyTools.gameObject.SetActive(editable);
            card.sizeDelta = new Vector2(312, editable ? 228 : 68);
            RefreshLabel(info);
            int capacity = Mathf.Min(timeline.FrameCount, Mathf.CeilToInt(2f * timeline.FrameRate)) + 2;
            if (path.Length < capacity) path = new Vector3[capacity];
        }

        void RefreshLabel(PlayerInfo info)
        {
            string number = info.DisplayNumber >= 0 ? $"#{info.DisplayNumber}  " : "";
            string person = string.IsNullOrWhiteSpace(info.name) ? info.trackId : info.name;
            title.text = $"{number}{person}  {info.position}".Trim() + (info.CoachNumber.HasValue ? "   ·   Coach label" : "");
            jersey.SetTextWithoutNotify(info.DisplayNumber >= 0 ? info.DisplayNumber.ToString() : "");
            priorNumber = false;
            if (!jerseyTools.gameObject.activeSelf) return;
            // Earlier versions keyed numbers only by clip and track. Offer
            // that number for review without assigning it to a recycled ID.
            if (!info.CoachNumber.HasValue)
            {
                string key = playback.Timeline.Play.clipName + "/" + info.club + "/" + info.trackId;
                int prior = PlayerPrefs.GetInt("Hindsight.Jersey." + Hash128.Compute(key), -1);
                priorNumber = prior is >= 0 and <= 99 && !playback.Assignments.HasNumberEdit(SelectedIndex);
                if (priorNumber) jersey.SetTextWithoutNotify(prior.ToString());
            }
            RefreshActions();
        }

        void SetNumber(bool reset)
        {
            if (SelectedIndex < 0 || swapFrame >= 0 || !jerseyTools.gameObject.activeInHierarchy) return;
            int? value = null;
            if (!reset)
            {
                if (!int.TryParse(jersey.text, out int number) || number < 0 || number > 99)
                {
                    detail.text = "Enter a number from 0 to 99";
                    return;
                }
                value = number;
            }
            Edited(playback.LabelJersey(SelectedIndex, value), reset ? "Original label restored" : "Saved on this device");
        }

        void RefreshActions()
        {
            var changes = playback.Assignments;
            bool choosing = swapFrame >= 0;
            bool editable = !choosing && changes.Conflict == null;
            jersey.interactable = saveNumber.interactable = editable;
            resetNumber.interactable = editable && playback.Timeline.Players[SelectedIndex].CoachNumber.HasValue;
            swap.interactable = editable || (partner >= 0 && !choosingTackle);
            swapText.text = !choosing || choosingTackle ? "Swap tracks" : partner < 0 ? "Pick teammate" : "Confirm swap";
            tackle.interactable = editable || (choosing && choosingTackle && partner >= 0);
            tackleText.text = !choosing || !choosingTackle ? "Tackled by…" :
                partner < 0 ? "Pick the tackler in 3D" : "Confirm tackle";
            undo.interactable = choosing || changes.CanUndo;
            undoText.text = choosing ? "Cancel" : changes.UndoLabel;
            local.text = choosing && choosingTackle ? "First contact here · local replay only" :
                choosing ? $"From {swapFrame / playback.FrameRate:0.00}s to end of clip" :
                changes.Conflict ?? "Local replay only · model unchanged";
        }

        void ChoosePair(bool isTackle)
        {
            if (SelectedIndex < 0 || playback.Assignments == null) return;
            if (swapFrame < 0)
            {
                int frame = Mathf.Clamp(Mathf.RoundToInt(playback.CurrentFrame), 0, playback.Timeline.FrameCount - 1);
                playback.Scrub(frame);
                if (!playback.Timeline.PlayerObserved(SelectedIndex, frame))
                { detail.text = "Pause on a tracked frame"; return; }
                choosingTackle = isTackle;
                swapFrame = lastSample = frame;
                detail.text = isTackle ? "Select the defender at contact" : "Click the other player in 3D";
                RefreshActions();
                return;
            }
            if (partner < 0 || playback.IsPlaying || Mathf.Abs(playback.CurrentFrame - swapFrame) > .01f)
            { CancelSwap(); return; }
            if (choosingTackle) Edited(playback.MarkTackle(SelectedIndex,partner), "Tackle saved on this device");
            else Edited(playback.SwapAssignments(SelectedIndex, partner), "Tracks swapped from here");
        }

        void CancelSwap()
        {
            if (swapFrame < 0) return;
            swapFrame = partner = lastSample = -1;
            if (playback != null && playback.Assignments != null && SelectedIndex >= 0) RefreshActions();
        }

        void UndoOrCancel()
        {
            if (swapFrame >= 0) { CancelSwap(); return; }
            if (SelectedIndex >= 0 && playback.Assignments != null)
                Edited(playback.UndoAssignment(), "Last edit undone");
        }

        void Edited(bool saved, string message)
        {
            swapFrame = partner = -1;
            lastSample = Mathf.RoundToInt(playback.CurrentFrame);
            if (saved)
            {
                reviewFrame = -1;
                RefreshLabel(playback.Timeline.Players[SelectedIndex]);
                cameras.FollowPlayer(cameras.FollowedPlayerId);
            }
            else RefreshActions();
            detail.text = saved ? message : playback.Assignments.Error ?? "Edit unavailable";
            if (EventSystem.current) EventSystem.current.SetSelectedGameObject(null);
        }

        void DrawPath(PlayTimeline timeline, float frame, Vector3 origin)
        {
            int p = SelectedIndex;
            int count = 0;
            // The fractional endpoint must also lie between two observed samples.
            if (timeline.PlayerObserved(p, Mathf.Ceil(frame)) && timeline.PlayerObserved(p, Mathf.Floor(frame)))
            {
                path[count++] = origin;
                int first = Mathf.Max(0, Mathf.CeilToInt(frame - 2f * timeline.FrameRate));
                for (int i = Mathf.CeilToInt(frame) - 1; i >= first; i--)
                {
                    if (!timeline.PlayerObserved(p, i)) break;
                    var frames = timeline.Play.frames;
                    if (frames[i + 1].frameId - frames[i].frameId > 1) break;
                    Vector2 pos = timeline.PlayerPosition(p, i);
                    Vector3 sample = new(pos.x, origin.y, pos.y);
                    if ((sample - path[count - 1]).sqrMagnitude > .0004f) path[count++] = sample;
                }
            }
            trail.positionCount = count > 1 ? count : 0;
            for (int i = 0; i < trail.positionCount; i++) trail.SetPosition(i, path[i]);
        }

        string Readout(PlayTimeline timeline, int sample)
        {
            if (alternate) return "Simulated path";
            if (playback.Assignments?.Conflict != null) return "Saved edit needs review";
            var action=timeline.Contact;
            if (timeline.Play.IsFilm && action.Lead>=0 && sample>=action.ContactFrame &&
                (SelectedIndex==action.Runner || action.IsTackler(SelectedIndex)))
            {
                string role=SelectedIndex==action.Runner ? "Runner" : SelectedIndex==action.Lead ? "Tackler" : "Assist";
                string source=action.Reviewed && !action.Joins(SelectedIndex) ? "Coach" : "Inferred";
                string estimate=timeline.PlayerObserved(SelectedIndex,sample) ? "" : " · estimated";
                return $"{role} · {source}{estimate}";
            }
            if (!timeline.PlayerObserved(SelectedIndex, sample)) return "Estimated position";
            if (timeline.Play.IsFilm)
            {
                if (priorNumber) return "Check prior number before saving";
                return playback.Assignments?.Count > 0 ? "Tracked · coach edits applied" : "Tracked from video";
            }
            // Frame rows can be in a different order from the roster. Never use
            // playback velocity or an interpolated video gap as measured speed.
            long id = timeline.Players[SelectedIndex].nflId;
            var states = timeline.Play.frames[sample].players;
            if (states != null)
                foreach (PlayerState state in states)
                    if (state.nflId == id && state.s > 0f && state.s <= 14f)
                        return $"Tracked speed   {state.s:0.0} yd/s";
            return "Recorded path";
        }

        void Clear(PlayTimeline _)
        {
            reviewing = confirmSkip = false;
            reviewFrame = -1;
            if (conflictBar) conflictBar.gameObject.SetActive(false);
            SelectedIndex = -1;
            swapFrame = partner = -1;
            lastSample = -1;
            Hide();
        }

        void Hide()
        {
            if (field && field.activeSelf) field.SetActive(false);
            if (card && card.gameObject.activeSelf) card.gameObject.SetActive(false);
        }

        void OnDisable() { Hide(); if (conflictBar) conflictBar.gameObject.SetActive(false); }

        void OnDestroy()
        {
            if (playback != null) playback.PlayChanged -= Clear;
            if (field) Destroy(field);
            if (paint) Destroy(paint);
            if (border) Destroy(border);
        }
    }
}
