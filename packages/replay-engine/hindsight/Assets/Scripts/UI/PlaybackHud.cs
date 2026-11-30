using Hindsight.Cameras;
using Hindsight.Data;
using Hindsight.Playback;
using TMPro;
using UnityEngine;
using UnityEngine.EventSystems;
using UnityEngine.InputSystem.UI;
using UnityEngine.UI;

namespace Hindsight.UI
{
    /// <summary>
    /// Minimal screen overlay built in code: play context at the top, the play navigator bar
    /// at the bottom, the control bar above it, and playback state above that.
    /// </summary>
    public class PlaybackHud : MonoBehaviour
    {
        [SerializeField] float fontSize = 22f;
        [SerializeField] float navigatorHeight = 116f;
        [SerializeField] float followPickerWidth = 360f;
        [SerializeField] float controlBarHeight = 52f;

        const float Margin = 16f;

        PlaybackController playback;
        PlayLoader loader;
        CameraRig cameras;
        TextMeshProUGUI header;
        TextMeshProUGUI status;
        TextMeshProUGUI simulatedBadge;
        ShortcutsModal shortcuts;
        VideoUploadPanel uploader;
        ReviewWorkspace workspace;
        string loadError;
        string hoverText;

        public void Init(PlaybackController playbackController, PlayLoader playLoader, CameraRig cameraRig)
        {
            playback = playbackController;
            loader = playLoader;
            cameras = cameraRig;
            BuildCanvas();
            playback.PlayChanged += OnPlayChanged;
            loader.LoadFailed += message => loadError = message;
        }

        void OnDestroy()
        {
            if (playback != null) playback.PlayChanged -= OnPlayChanged;
        }

        void OnPlayChanged(PlayTimeline timeline)
        {
            loadError = null;
            PlayData p = timeline.Play;
            bool receiverWhatIf=loader.Kind==PlayLoader.SourceKind.ReceiverWhatIf;
            ShowSimulated(receiverWhatIf || p.simulated || p.suggested || p.IsFilm || AnyOrientationInferred(p));
            simulatedBadge.text = p.simulated || p.suggested
                ? "SIMULATED — THIS DID NOT HAPPEN"
                : receiverWhatIf ? "ACTUAL PLAY · WHAT-IF REVIEW" : p.IsFilm ? "ESTIMATED FROM VIDEO" : "FACING DIRECTION ESTIMATED";
            simulatedBadge.color=p.simulated||p.suggested?new Color32(255,205,106,255):new Color32(153,211,244,255);
            if (p.suggested)
            {
                header.text = SuggestedHeader(timeline);
                return;
            }
            if (p.IsFilm)
            {
                header.text = FilmHeader(p);
                return;
            }
            string matchup = p.possessionTeam == p.homeTeam
                ? $"{p.visitorTeam} @ <b>{p.homeTeam}</b>"
                : $"<b>{p.visitorTeam}</b> @ {p.homeTeam}";
            header.text =
                $"{matchup}   Q{p.quarter} {p.gameClock}   {Ordinal(p.down)} & {p.yardsToGo}   " +
                $"<size=80%>drive {p.driveNumber}, play {loader.CurrentIndex + 1}/{loader.Plays.Count}</size>\n" +
                $"<size=80%>{(p.receiverWhatIf?.HasEstimate == true ? p.receiverWhatIf.Summary : p.description)}</size>";

            // A simulated play must never draw like a measured one. The description
            // says so too, but a description is read once and a badge is on every
            // frame — which is the standard docs/roles.md sets: "The simulation is
            // never presented as fact. Every simulated frame is labelled."
        }

        static bool AnyOrientationInferred(PlayData play)
        {
            // Not only fully simulated plays: a track from video has every body angle
            // inferred from its own velocity, and a viewer reading a player's facing
            // off the screen deserves to know that nothing measured it.
            if (play.frames == null) return false;
            foreach (var frame in play.frames)
            {
                if (frame.players == null) continue;
                foreach (var p in frame.players)
                {
                    if (!p.OrientationMeasured) return true;
                }
            }
            return false;
        }

        void ShowSimulated(bool on)
        {
            if (simulatedBadge == null) return;
            simulatedBadge.transform.parent.gameObject.SetActive(on);
        }

        // A clip from game film: no quarter, clock or down, and the positions are estimates.
        string FilmHeader(PlayData p)
        {
            string situation = p.yardsToGo > 0 ? $"& {p.yardsToGo}   " : "";
            string next = p.analysisReady
                ? "Suggested review available."
                : p.analysisBlockers is { Length: > 0 } b
                    ? "Replay available; see review readiness in the side panel."
                    : "Replay available.";
            string teams=string.IsNullOrEmpty(p.possessionTeam)?"Team roles not identified":$"{p.possessionTeam} vs {p.defensiveTeam}";
            return
                $"<color={FilmColor}><b>FILM</b></color> {p.description}   " +
                $"<b>{teams}</b>   {situation}" +
                $"<size=80%>clip {loader.CurrentIndex + 1}/{loader.Plays.Count}</size>\n" +
                $"<size=80%>Estimated from video, not recorded{(p.trackingQuality?.assisted == true ? "; throw and catch marked by hand" : "")}. {next}</size>";
        }

        const string FilmColor = "#7FC8FF";

        // The suggested play's source has no teams, quarter, clock or drive, so the header shows
        // the model's verdict instead: who it would have thrown to, and why.
        string SuggestedHeader(PlayTimeline t)
        {
            PlayData p = t.Play;
            Recommendation rec = p.recommendation;
            string situation = p.down > 0 ? $"{Ordinal(p.down)} & {p.yardsToGo}   " : "";
            string verdict = "";
            if (rec != null && rec.targetNflId != 0)
            {
                verdict = rec.targetNflId == rec.targetedNflId
                    ? $"model agrees with the throw to {PlayerName(t, rec.targetNflId)}   "
                    : $"model throws to <color={RecommendedColor}>{PlayerName(t, rec.targetNflId)}</color>, " +
                      $"not {PlayerName(t, rec.targetedNflId)}" +
                      (rec.separationAdvantageYards > 0 ? $" (+{rec.separationAdvantageYards:0.0} yd open)   " : "   ");
            }
            string name = p.IsFilm ? $"<color={FilmColor}>FILM</color> {p.realPlayDescription}" : $"{p.gameId}_{p.playId}";
            string caveat = p.IsFilm && !string.IsNullOrEmpty(rec?.caveat) ? $" <color=#FFFFFF99>({rec.caveat})</color>" : "";
            return
                $"<color={RecommendedColor}><b>SUGGESTED</b></color> {name}   {situation}{verdict}" +
                $"<size=80%>suggested {loader.CurrentSuggestedIndex + 1}/{loader.Suggested.Count}</size>\n" +
                $"<size=80%>{rec?.reason ?? p.description}{caveat}</size>";
        }

        static string PlayerName(PlayTimeline t, long nflId)
        {
            PlayerInfo info = System.Array.Find(t.Players, p => p.nflId == nflId);
            if (info == null) return $"#{nflId}";
            return string.IsNullOrEmpty(info.name) ? $"{info.position} {nflId}" : info.name;
        }

        const string RecommendedColor = "#FFC62F";

        void Update()
        {
            if (status == null) return;
            if (loadError != null)
            {
                status.text = $"<color=#FF6B6B>{loadError}</color>";
                return;
            }
            PlayTimeline t = playback.Timeline;
            if (t == null)
            {
                status.text = "Loading...";
                return;
            }
            // Play state, speed and camera are on the control bar, so this line is only what it can't show.
            float frame = playback.CurrentFrame;
            string evt = t.EventAt(frame);
            status.text =
                $"<color=#FFFFFFAA>frame {t.FrameIdAt(frame)}/{t.Play.frames[t.FrameCount - 1].frameId}" +
                $"   {(frame - t.SnapIndex) / t.FrameRate:+0.0;-0.0}s from snap" +
                (evt != null ? $"   {evt}" : "") + "</color>" +
                SourceLabel(t, frame) +
                FilmLabel(t, frame) +
                (loader.IsLoading ? "   loading..." : "") +
                (cameras != null && cameras.IsFollowView ? $"   <color=#FFFFFFAA>{CameraLabel(t, frame)}</color>" : "") +
                (hoverText != null ? $"\n<size=75%><color=#FFFFFF99>{hoverText}</color></size>" : "");
        }

        string CameraLabel(PlayTimeline t, float frame)
        {
            if (cameras == null) return "";
            string view = cameras.Current switch
            {
                CameraRig.View.TopDown => "top-down",
                CameraRig.View.Broadcast => "broadcast",
                CameraRig.View.FirstPerson => "first person",
                _ => "third person",
            };
            if (!cameras.IsFollowView) return $"[{view}]";

            int subject = -1;
            if (cameras.FollowedPlayerId != 0)
                subject = System.Array.FindIndex(t.Players, p => p.nflId == cameras.FollowedPlayerId);
            else
                subject = t.CarrierAt(frame);
            string who = subject < 0
                ? "ball"
                : $"{t.Players[subject].club} {t.Players[subject].NumberLabel} {t.Players[subject].name}";
            return $"[{view}: {who}]";
        }

        /// <summary>On a suggested play, whether this frame is recorded tracking or the model's prediction.</summary>
        static string SourceLabel(PlayTimeline t, float frame)
        {
            PlayData p = t.Play;
            if (!p.suggested || p.simulationStartFrameId <= 0) return "";
            return t.FrameIdAt(frame) >= p.simulationStartFrameId
                ? $"   <color={RecommendedColor}>MODEL PREDICTION</color>"
                : t.Play.IsFilm ? "   ESTIMATED FROM VIDEO" : "   RECORDED";
        }

        /// <summary>On a film clip, how much of the field the camera saw at this frame.</summary>
        static string FilmLabel(PlayTimeline t, float frame)
        {
            if (!t.Play.IsFilm) return "";
            int f = Mathf.Clamp(Mathf.RoundToInt(frame), 0, t.FrameCount - 1);
            BallState ball = t.Play.frames[f].ball;
            string ballText = !t.BallVisible(frame) ? "ball not seen"
                : string.IsNullOrEmpty(ball?.dataOrigin) ? "ball" : $"ball: {ball.dataOrigin}";
            return $"   <color={FilmColor}>{t.VisiblePlayers(frame)}/{t.Players.Length} observed; ~ = estimated, {ballText}</color>";
        }

        static string Ordinal(int n) => n switch { 1 => "1st", 2 => "2nd", 3 => "3rd", _ => $"{n}th" };

        void BuildCanvas()
        {
            var canvasGo = new GameObject("HUD", typeof(Canvas), typeof(CanvasScaler), typeof(GraphicRaycaster));
            canvasGo.transform.SetParent(transform, false);
            var canvas = canvasGo.GetComponent<Canvas>();
            canvas.renderMode = RenderMode.ScreenSpaceOverlay;
            var scaler = canvasGo.GetComponent<CanvasScaler>();
            scaler.uiScaleMode = CanvasScaler.ScaleMode.ScaleWithScreenSize;
            scaler.referenceResolution = new Vector2(1920, 1080);
            scaler.matchWidthOrHeight = 0.5f;

            header = CreateText(canvas.transform, "Header", top: true);
            // Leave the top-right corner for the follow picker.
            var headerRect = (RectTransform)header.transform;
            headerRect.anchoredPosition=new Vector2(0,-86);
            headerRect.offsetMax = new Vector2(-730, headerRect.offsetMax.y);

            var pickerRect = new GameObject("FollowPicker", typeof(RectTransform)).GetComponent<RectTransform>();
            pickerRect.SetParent(canvas.transform, false);
            pickerRect.anchorMin = pickerRect.anchorMax = pickerRect.pivot = Vector2.one;
            pickerRect.anchoredPosition = new Vector2(-390, -88);
            pickerRect.sizeDelta = new Vector2(followPickerWidth, 36f);
            pickerRect.gameObject.AddComponent<FollowPicker>().Init(playback, cameras, fontSize);
            var controlsRect = new GameObject("ControlBar", typeof(RectTransform)).GetComponent<RectTransform>();
            controlsRect.SetParent(canvas.transform, false);
            controlsRect.anchorMin = Vector2.zero;
            controlsRect.anchorMax = new Vector2(1f, 0f);
            controlsRect.pivot = new Vector2(0.5f, 0f);
            controlsRect.anchoredPosition = new Vector2(0f, Margin + navigatorHeight + 6f);
            controlsRect.sizeDelta = new Vector2(-2f * Margin, controlBarHeight);
            controlsRect.gameObject.AddComponent<ControlBar>()
                .Init(playback, loader, cameras, text => hoverText = text, () => shortcuts.Toggle(), () => {if(workspace!=null)workspace.OpenUpload();else uploader.Toggle();}, () => workspace?.ShowCurrentWhatIf(), fontSize);

            status = CreateText(canvas.transform, "Status", top: false);
            ((RectTransform)status.transform).anchoredPosition =
                new Vector2(0f, Margin + navigatorHeight + 6f + controlBarHeight + 6f);

            var navRect = new GameObject("PlayNavigator", typeof(RectTransform)).GetComponent<RectTransform>();
            navRect.SetParent(canvas.transform, false);
            navRect.anchorMin = Vector2.zero;
            navRect.anchorMax = new Vector2(1f, 0f);
            navRect.pivot = new Vector2(0.5f, 0f);
            navRect.anchoredPosition = new Vector2(0f, Margin);
            navRect.sizeDelta = new Vector2(-2f * Margin, navigatorHeight);
            navRect.gameObject.AddComponent<PlayNavigator>().Init(loader, text => hoverText = text);

            simulatedBadge = BuildSimulatedBadge(canvas.transform);
            ShowSimulated(false);
            // Last, so it draws over everything else.
            var shortcutsRect = new GameObject("ShortcutsModal", typeof(RectTransform)).GetComponent<RectTransform>();
            shortcutsRect.SetParent(canvas.transform, false);
            shortcutsRect.anchorMin = Vector2.zero;
            shortcutsRect.anchorMax = Vector2.one;
            shortcutsRect.offsetMin = shortcutsRect.offsetMax = Vector2.zero;
            shortcuts = shortcutsRect.gameObject.AddComponent<ShortcutsModal>();
            shortcuts.Init(fontSize);

            var uploadRect = new GameObject("VideoUpload", typeof(RectTransform)).GetComponent<RectTransform>();
            uploadRect.SetParent(canvas.transform, false);
            uploadRect.anchorMin = Vector2.zero; uploadRect.anchorMax = Vector2.one;
            uploadRect.offsetMin = uploadRect.offsetMax = Vector2.zero;
            uploader = uploadRect.gameObject.AddComponent<VideoUploadPanel>();
            uploader.Init(loader);
            var workspaceGo=new GameObject("Review workspace",typeof(RectTransform));workspaceGo.transform.SetParent(canvas.transform,false);
            var workspaceRect=(RectTransform)workspaceGo.transform;workspaceRect.anchorMin=Vector2.zero;workspaceRect.anchorMax=Vector2.one;workspaceRect.offsetMin=workspaceRect.offsetMax=Vector2.zero;
            workspace=workspaceGo.AddComponent<ReviewWorkspace>();workspace.Init(loader,playback,cameras,uploader);
            simulatedBadge.transform.parent.SetParent(workspace.AppBar,false);

            // Clicks need an EventSystem; the Input System module picks up its default UI actions.
            if (EventSystem.current == null && FindAnyObjectByType<EventSystem>() == null)
                new GameObject("EventSystem", typeof(EventSystem), typeof(InputSystemUIInputModule))
                    .transform.SetParent(transform, false);
        }

        TextMeshProUGUI BuildSimulatedBadge(Transform parent)
        {
            // Top-centre, on its own, in a colour nothing else on the HUD uses. It is
            // deliberately not subtle: this is the one thing in the viewer that
            // separates a record of what happened from a model's guess about what
            // might have.
            var go = new GameObject("SimulatedBadge", typeof(RectTransform));
            go.transform.SetParent(parent, false);
            var rt = (RectTransform)go.transform;
            rt.anchorMin = new Vector2(0.5f, 1f);
            rt.anchorMax = new Vector2(0.5f, 1f);
            rt.pivot = new Vector2(0.5f, 1f);
            rt.anchoredPosition = new Vector2(-20f, -18f);
            rt.sizeDelta = new Vector2(500f, 34f);

            var background = go.AddComponent<Image>();
            background.sprite=UiStyle.Rounded(10);background.type=Image.Type.Sliced;
            background.color = new Color(.12f,.23f,.3f,.95f);
            background.raycastTarget = false;

            var labelGo = new GameObject("Label", typeof(RectTransform));
            labelGo.transform.SetParent(go.transform, false);
            var labelRt = (RectTransform)labelGo.transform;
            labelRt.anchorMin = Vector2.zero;
            labelRt.anchorMax = Vector2.one;
            labelRt.sizeDelta = Vector2.zero;

            var label = labelGo.AddComponent<TextMeshProUGUI>();
            label.text = "SIMULATED — THIS DID NOT HAPPEN";
            label.fontSize = 17f;
            label.fontStyle = FontStyles.Bold;
            label.color = Color.white;
            label.alignment = TextAlignmentOptions.Center;
            label.raycastTarget = false;
            return label;
        }

        TextMeshProUGUI CreateText(Transform parent, string objectName, bool top)
        {
            var go = new GameObject(objectName, typeof(RectTransform));
            go.transform.SetParent(parent, false);
            var rt = (RectTransform)go.transform;
            rt.anchorMin = new Vector2(0f, top ? 1f : 0f);
            rt.anchorMax = new Vector2(1f, top ? 1f : 0f);
            rt.pivot = new Vector2(0.5f, top ? 1f : 0f);
            rt.anchoredPosition = new Vector2(0f, top ? -16f : 16f);
            rt.sizeDelta = new Vector2(-48f, 90f);

            var text = go.AddComponent<TextMeshProUGUI>();
            text.fontSize = fontSize;
            text.color = Color.white;
            text.alignment = top ? TextAlignmentOptions.TopLeft : TextAlignmentOptions.BottomLeft;
            text.textWrappingMode = TextWrappingModes.Normal;
            text.overflowMode = TextOverflowModes.Ellipsis;
            text.raycastTarget = false;
            return text;
        }
    }
}
