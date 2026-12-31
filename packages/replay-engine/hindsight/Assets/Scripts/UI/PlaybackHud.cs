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
        [SerializeField] float controlBarHeight = 52f;

        const float Margin = 16f;

        PlaybackController playback;
        PlayLoader loader;
        CameraRig cameras;
        TextMeshProUGUI header;
        TextMeshProUGUI status;
        Canvas hudCanvas;
        RectTransform controlBarRect;
        RectTransform navRect, notesRect;
        ScreenWhiteboard whiteboard;
        readonly Vector3[] corners = new Vector3[4];
        public bool ShortcutsOpen => shortcuts != null && shortcuts.IsOpen;
        /// <summary>The status block in the context bar: the time/ball line plus the hover line under it.</summary>
        const float StatusWidth = 560f, StatusHeight = 70f; // in an 84-tall bar: status line + two hint lines
        /// <summary>Space between the field and the UI above and below it, in canvas units.</summary>
        const float FieldGap = 6f;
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
            loadError=null;
            if (playback.Film != null)
            {
                header.text = $"<size=60%><color=#A9BBC3>VIDEO UPLOADS   /   ORIGINAL RECORDING</color></size>\n<b>{ReviewUi.Safe(playback.Film.Name)}</b>";
                ShowSimulated(true);
                return;
            }
            if(timeline==null){header.text="<b>Video uploads</b>\n<size=70%>Choose a video and a clip to begin.</size>";ShowSimulated(false);return;}
            var p=timeline.Play;ShowSimulated(true);
            bool suggested=p.simulated||p.suggested;
            simulatedBadge.text=p.scenario?.author=="user"?"YOUR WHAT-IF\n<size=70%>ILLUSTRATION</size>":suggested?"SUGGESTED PLAY\n<size=70%>MODEL ESTIMATE</size>":p.IsFilm?"VIDEO RECONSTRUCTION":"ORIGINAL PLAY";
            simulatedBadge.color=suggested?new Color32(255,205,106,255):ReviewUi.Mint;
            var original=loader.CurrentOriginalPlay??p;
            float duration=Mathf.Max(0,(original.frames?.Length??1)-1)/(float)Mathf.Max(1,original.frameRate);
            string detail=p.IsFilm?$"{loader.CurrentSelection} · {duration:0.0}s":$"{loader.CurrentSelection} · Q{original.quarter} {original.gameClock} · {Ordinal(original.down)} & {original.yardsToGo}";
            header.text=$"<size=60%><color=#A9BBC3>{ReviewUi.Safe(loader.CurrentSourceLabel.ToUpperInvariant())} / {ReviewUi.Safe(detail)}</color></size>\n<b>{ReviewUi.Safe(loader.CurrentCollection)}</b>";
        }

        void ShowSimulated(bool on)
        {
            if (simulatedBadge == null) return;
            simulatedBadge.transform.parent.gameObject.SetActive(on);
        }

        void LateUpdate()
        {
            if (workspace == null || cameras == null || controlBarRect == null || Screen.height < 1) return;
            bool film = playback.Film != null || playback.Timeline?.Play.IsFilm == true;
            bool focus = workspace.Focused;
            navRect.gameObject.SetActive(!focus && !film);
            notesRect.gameObject.SetActive(!focus && film);
            controlBarRect.anchoredPosition = new Vector2(0, Margin + (focus ? 0 : navigatorHeight + 6));
            float scale = hudCanvas.scaleFactor;
            float gap = FieldGap * scale;
            controlBarRect.GetWorldCorners(corners);
            float bottom = corners[1].y + gap;
            workspace.FitTools((Screen.height - bottom) / scale);
            workspace.ContextBar.gameObject.SetActive(!focus);
            ((RectTransform)(focus ? workspace.AppBar : workspace.ContextBar)).GetWorldCorners(corners);
            float top = corners[0].y - gap;
            if (top - bottom < 20) return;

            float fullWidth = Screen.width;
            float right = workspace.HideTools ? fullWidth : fullWidth - 384 * scale;
            var stage = Rect.MinMaxRect(0, bottom, right, top);
            var mode = workspace.Preview.Mode;
            float split = mode == SourcePreview.Layout.Split ? Mathf.Round(right * .50f) : 0;
            var field = Rect.MinMaxRect(split > 0 ? split + gap : 0, bottom, right, top);
            var source = Rect.MinMaxRect(0, bottom, split > 0 ? split : right, top);
            workspace.Preview.Fit(Normalized(source));
            var viewport = Normalized(field);
            SetRect(cameras.Broadcast);
            SetRect(cameras.TopDown);
            SetRect(cameras.Follow);
            whiteboard.Fit(stage, mode, scale);
            if (film)
            {
                var play = playback.Timeline?.Play;
                bool model = play != null && mode != SourcePreview.Layout.Footage && (play.simulated || play.suggested);
                simulatedBadge.color = model ? UiStyle.Accent : ReviewUi.Mint;
                simulatedBadge.text = mode == SourcePreview.Layout.Footage ? "ORIGINAL FOOTAGE" :
                    model ? play.scenario?.author == "user" ? "YOUR WHAT-IF\n<size=70%>ILLUSTRATION</size>" :
                    "SUGGESTED PLAY\n<size=70%>MODEL ESTIMATE</size>" :
                    mode == SourcePreview.Layout.Split ? "FOOTAGE  /  3D REPLAY" : "VIDEO RECONSTRUCTION";
            }

            Rect Normalized(Rect rect) => new Rect(rect.x / fullWidth, rect.y / Screen.height,
                rect.width / fullWidth, rect.height / Screen.height);
            void SetRect(Camera cam)
            {
                if (cam == null) return;
                // The video is opaque in footage mode. Keep the clear camera
                // and UI live without submitting a hidden stadium to the GPU.
                bool visible = mode != SourcePreview.Layout.Footage && playback.Timeline != null;
                if (cam.enabled != visible) cam.enabled = visible;
                if (cam.rect != viewport) cam.rect = viewport;
            }
        }

        void Update()
        {
            if (status == null) return;
            if (playback.Film != null)
            {
                string time = workspace.Preview.Failed ? "Video unavailable" : playback.CanPlay ? $"{playback.CurrentFrame / playback.FrameRate:0.00}s / {playback.LastFrame / playback.FrameRate:0.00}s    ·    {playback.FrameRate:0.##} fps" : "Opening original…";
                string detail = loadError != null ? "Replay unavailable. Review the original or try Videos again." :
                    loader.IsLoading ? "Opening replay…" : workspace.FilmStatus;
                status.text = time + "\n<size=80%>" + ReviewUi.Safe(hoverText ?? detail) + "</size>";
                return;
            }
            if (loadError != null)
            {
                status.text = "<color=#FF6B6B>Could not open this replay. Choose it again from Data or Video uploads.</color>";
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
            int at=Mathf.Clamp(Mathf.RoundToInt(frame),0,t.FrameCount-1);
            string origin=t.Play.frames[at].ball?.dataOrigin;
            bool illustrated=t.Play.simulated&&(t.Play.simulationStartFrameId<=0||t.Play.frames[at].frameId>=t.Play.simulationStartFrameId);
            string ball=!t.BallVisible(frame)?"Ball not located":illustrated?"Illustrated ball path":origin=="detected"?"Ball seen in video":t.Play.IsFilm?"Ball position estimated":"Ball from sample data";
            string motion = t.Contact.Inferred && frame >= t.Contact.FinishIndex - t.FrameRate
                ? "Tackle inferred · Check the film" : "Body motion and contact reconstructed";
            status.text=$"{Mathf.Min(frame / t.FrameRate, t.Duration):0.00}s / {t.Duration:0.00}s   ·   {ball}" +
                (hoverText == null ? $"\n<size=75%>{motion}</size>" : "") +
                (loader.IsLoading?"   ·   Opening replay…":"")+
                (hoverText!=null?$"\n<size=75%>{hoverText}</size>":"");
        }

        static string Ordinal(int n) => n switch { 1 => "1st", 2 => "2nd", 3 => "3rd", _ => $"{n}th" };

        void BuildCanvas()
        {
            var canvasGo = new GameObject("HUD", typeof(Canvas), typeof(CanvasScaler), typeof(GraphicRaycaster));
            canvasGo.transform.SetParent(transform, false);
            var canvas = canvasGo.GetComponent<Canvas>();
            hudCanvas = canvas;
            canvas.renderMode = RenderMode.ScreenSpaceOverlay;
            var scaler = canvasGo.GetComponent<CanvasScaler>();
            scaler.uiScaleMode = CanvasScaler.ScaleMode.ScaleWithScreenSize;
            scaler.referenceResolution = new Vector2(1920, 1080);
            scaler.matchWidthOrHeight = 0.5f;

            header = CreateText(canvas.transform, "Header", top: true);
            var controlsRect = new GameObject("ControlBar", typeof(RectTransform)).GetComponent<RectTransform>();
            controlBarRect = controlsRect;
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
            // (Moved into the context bar below, once the workspace exists.)

            navRect = new GameObject("PlayNavigator", typeof(RectTransform)).GetComponent<RectTransform>();
            navRect.SetParent(canvas.transform, false);
            navRect.anchorMin = Vector2.zero;
            navRect.anchorMax = new Vector2(1f, 0f);
            navRect.pivot = new Vector2(0.5f, 0f);
            navRect.anchoredPosition = new Vector2(0f, Margin);
            navRect.sizeDelta = new Vector2(-2f * Margin, navigatorHeight);
            navRect.gameObject.AddComponent<PlayNavigator>().Init(loader, text => hoverText = text);

            notesRect = ReviewUi.Panel(canvas.transform, "Film notes",0,0,0,navigatorHeight);
            notesRect.anchorMin = Vector2.zero;
            notesRect.anchorMax = Vector2.right;
            notesRect.pivot = new Vector2(.5f,0f);
            notesRect.anchoredPosition = new Vector2(0,Margin);
            notesRect.sizeDelta = new Vector2(-2 * Margin,navigatorHeight);
            var notes = notesRect.gameObject.AddComponent<FilmNotes>();
            notes.Init(loader, playback);
            notesRect.gameObject.SetActive(false);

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
            uploader.FilmSaved += notes.BindUpload;
            var workspaceGo=new GameObject("Review workspace",typeof(RectTransform));workspaceGo.transform.SetParent(canvas.transform,false);
            var workspaceRect=(RectTransform)workspaceGo.transform;workspaceRect.anchorMin=Vector2.zero;workspaceRect.anchorMax=Vector2.one;workspaceRect.offsetMin=workspaceRect.offsetMax=Vector2.zero;
            workspace=workspaceGo.AddComponent<ReviewWorkspace>();workspace.Init(loader,playback,cameras,uploader);
            whiteboard=canvasGo.AddComponent<ScreenWhiteboard>();
            whiteboard.Init(canvas.transform,playback,cameras,()=>!workspace.IsNavigationOpen && !ShortcutsOpen);
            var trace = ReviewUi.Rect(canvas.transform, "Player analysis",0,0,0,0);
            trace.anchorMin=Vector2.zero;trace.anchorMax=Vector2.one;trace.offsetMin=trace.offsetMax=Vector2.zero;
            trace.gameObject.AddComponent<PlayerTrace>().Init(playback,cameras,()=>!workspace.IsNavigationOpen &&
                !whiteboard.Drawing && !ShortcutsOpen && workspace.Preview.Mode != SourcePreview.Layout.Footage);
            var headerRect=header.rectTransform;headerRect.SetParent(workspace.ContextBar,false);
            headerRect.anchorMin=headerRect.pivot=new Vector2(0,1);headerRect.anchorMax=Vector2.one;
            headerRect.anchoredPosition=new Vector2(22,-10);headerRect.sizeDelta=new Vector2(-342-StatusWidth-20,66);header.fontSize=28;
            // The time / ball line and the hover hint sit in the context bar with the play's title,
            // between it and the badge, instead of in a strip of their own above the control bar.
            // Top-aligned and right-aligned in a fixed box: the hover line appearing never moves the
            // first line. Text wraps (the hover hint gets two lines) and only what still doesn't fit
            // is cut with "…".
            var statusRect=status.rectTransform;statusRect.SetParent(workspace.ContextBar,false);
            statusRect.anchorMin=statusRect.anchorMax=statusRect.pivot=Vector2.one;
            statusRect.anchoredPosition=new Vector2(-20-280-20,-8);statusRect.sizeDelta=new Vector2(StatusWidth,StatusHeight);
            status.fontSize=20;status.alignment=TextAlignmentOptions.TopRight;
            status.textWrappingMode=TextWrappingModes.Normal;status.overflowMode=TextOverflowModes.Truncate;
            var badgeRect=(RectTransform)simulatedBadge.transform.parent;badgeRect.SetParent(workspace.ContextBar,false);
            badgeRect.anchorMin=badgeRect.anchorMax=badgeRect.pivot=Vector2.one;
            badgeRect.anchoredPosition=new Vector2(-20,-15);badgeRect.sizeDelta=new Vector2(280,54);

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
            text.overflowMode = TextOverflowModes.Truncate;
            text.raycastTarget = false;
            return text;
        }
    }
}
