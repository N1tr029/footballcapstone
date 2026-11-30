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
            if (timeline == null) { header.text="Choose a video from My videos, or explore Samples."; ShowSimulated(false); return; }
            PlayData p = timeline.Play;
            ShowSimulated(true);
            simulatedBadge.text = loader.CurrentSourceLabel.ToUpperInvariant()+" · "+(p.simulated||p.suggested?"WHAT-IF ESTIMATE":"ORIGINAL REPLAY");
            simulatedBadge.color=p.simulated||p.suggested?new Color32(255,205,106,255):ReviewUi.Mint;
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

        void ShowSimulated(bool on)
        {
            if (simulatedBadge == null) return;
            simulatedBadge.transform.parent.gameObject.SetActive(on);
        }

        // A clip from game film: no quarter, clock or down, and the positions are estimates.
        string FilmHeader(PlayData p)
        {
            string label=loader.CurrentKind==PlayLoader.SourceKind.Video?"Reconstructed from your uploaded video":"Reconstructed from demo footage";
            return $"<b>{ReviewUi.Safe(loader.CurrentTitle)}</b>\n<size=80%>{label} · Positions may include estimates.</size>";
        }


        // The suggested play's source has no teams, quarter, clock or drive, so the header shows
        // the model's verdict instead: who it would have thrown to, and why.
        string SuggestedHeader(PlayTimeline t)
        {
            PlayData p = t.Play;
            var rec=p.recommendation;
            string target=rec!=null&&rec.targetNflId!=0?" · Suggested receiver: "+PlayerName(t,rec.targetNflId):"";
            return $"<b>{ReviewUi.Safe(loader.CurrentTitle)} · What-if</b>\n<size=80%>Model estimate{ReviewUi.Safe(target)}. Player reactions to a different throw are not predicted.</size>";
        }

        static string PlayerName(PlayTimeline t, long nflId)
        {
            PlayerInfo info = System.Array.Find(t.Players, p => p.nflId == nflId);
            if (info == null) return $"#{nflId}";
            return string.IsNullOrEmpty(info.name) ? $"{info.position} {nflId}" : info.name;
        }


        void Update()
        {
            if (status == null) return;
            if (loadError != null)
            {
                status.text = "<color=#FF6B6B>Could not open this replay. Choose it again from My videos or Samples.</color>";
                return;
            }
            PlayTimeline t = playback.Timeline;
            if (t == null)
            {
                status.text = loader.IsLoading?"Opening replay…":"Choose a video to begin.";
                return;
            }
            // Play state, speed and camera are on the control bar, so this line is only what it can't show.
            float frame = playback.CurrentFrame;
            string evt = t.EventAt(frame);
            int at=Mathf.Clamp(Mathf.RoundToInt(frame),0,t.FrameCount-1);
            string origin=t.Play.frames[at].ball?.dataOrigin;
            string ball=!t.BallVisible(frame)?"Ball not located":origin=="detected"?"Ball seen in video":t.Play.IsFilm?"Ball position estimated":"Ball from sample data";
            status.text=$"{frame/t.FrameRate:0.0}s / {t.Duration:0.0}s   ·   {ball}"+
                (loader.IsLoading?"   ·   Opening replay…":"")+
                (hoverText!=null?$"\n<size=75%>{hoverText}</size>":"");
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
                .Init(playback, loader, cameras, text => hoverText = text, () => shortcuts.Toggle(), fontSize);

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
            rt.anchoredPosition = new Vector2(-100f, -18f);
            rt.sizeDelta = new Vector2(380f, 34f);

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
            label.fontSize = 17f;label.enableAutoSizing=true;label.fontSizeMin=13;label.fontSizeMax=17;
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
