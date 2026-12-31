using System;
using System.Collections.Generic;
using Hindsight.Cameras;
using Hindsight.Playback;
using TMPro;
using UnityEngine;
using UnityEngine.EventSystems;
using UnityEngine.UI;

namespace Hindsight.UI
{
    /// <summary>Freehand screen annotations with a small color palette, undo, and clear.</summary>
    public sealed class ScreenWhiteboard : MonoBehaviour
    {
        public sealed class Stroke
        {
            public readonly Color Color;
            public readonly List<Vector2> Points = new();
            public Stroke(Color color) => Color = color;
        }

        static readonly Color[] MarkerColors =
        {
            new Color32(248, 250, 252, 255), // white
            new Color32(255, 202, 40, 255),  // yellow
            new Color32(255, 82, 82, 255),   // red
            new Color32(70, 215, 255, 255),  // cyan
        };

        PlaybackController playback;
        CameraRig cameras;
        Func<bool> canUse;
        RectTransform drawingRect;
        RectTransform toolbar;
        WhiteboardGraphic drawingGraphic;
        Button drawButton;
        Button undoButton;
        Button[] colorButtons;
        readonly List<Stroke> strokes = new();
        Stroke activeStroke;
        int selectedColor;
        bool drawingMode;
        MeetingDrawing pendingLayer;
        RectTransform sourceImage;
        Rect VideoArea()
        {
            if (sourceImage == null) sourceImage = FindAnyObjectByType<SourcePreview>()?.Picture;
            if (sourceImage == null || !sourceImage.gameObject.activeInHierarchy) return default;
            var corners = new Vector3[4];
            sourceImage.GetWorldCorners(corners);
            return Rect.MinMaxRect(corners[0].x,corners[0].y,corners[2].x,corners[2].y);
        }
        public MeetingDrawing Capture(int frame)
        {
            Rect area = VideoArea();
            if (strokes.Count==0 || area.width<1 || area.height<1 || currentLayout!=SourcePreview.Layout.Footage) return null;
            var layer = new MeetingDrawing { frame=frame };
            foreach(var stroke in strokes)
            {
                var points=new List<Vector2>();
                foreach(var local in stroke.Points)
                {
                    var point=RectTransformUtility.WorldToScreenPoint(null,drawingRect.TransformPoint(local));
                    if(area.Contains(point))points.Add(Rect.PointToNormalized(area,point));
                }
                if(points.Count>0)layer.lines.Add(new MeetingDrawing.Line{color=stroke.Color,points=points.ToArray()});
            }
            return layer.lines.Count==0?null:layer;
        }

        public void ShowLayer(MeetingDrawing layer) => pendingLayer=layer;

        void RestoreLayer()
        {
            if (pendingLayer==null || currentLayout!=SourcePreview.Layout.Footage || playback.WaitingForFootage) return;
            Rect area=VideoArea();
            if(area.width<1 || area.height<1)return;
            Clear();
            foreach(var line in pendingLayer.lines)
            {
                var stroke=new Stroke(line.color);
                foreach(var point in line.points)
                {
                    var screen=Rect.NormalizedToPoint(area,point);
                    if(RectTransformUtility.ScreenPointToLocalPointInRectangle(drawingRect,screen,null,out var local))
                        stroke.Points.Add(local);
                }
                strokes.Add(stroke);
            }
            pendingLayer=null;
            drawingGraphic.SetVerticesDirty(); UpdateToolbar();
        }
        public bool Drawing => drawingMode;
        Rect stage;
        SourcePreview.Layout currentLayout;
        CameraRig.View currentView;

        public void Fit(Rect area, SourcePreview.Layout layout, float scale)
        {
            if (currentLayout != layout || stage != area || cameras.Current != currentView)
            {
                // Screen-space markings no longer describe the same pixels after a view change.
                Clear();
                currentView = cameras.Current;
                currentLayout = layout;
                stage = area;
            }
            drawingGraphic.ActiveCameraRect = area;
            RestoreLayer();
            float x = layout == SourcePreview.Layout.Split ? area.width * .5f / scale + 20 : 20;
            toolbar.anchoredPosition = new Vector2(x, -(Screen.height - area.yMax) / scale - 9);
        }

        public void Init(Transform canvas, PlaybackController playbackController, CameraRig cameraRig, Func<bool> canUseWhiteboard)
        {
            playback = playbackController;
            cameras = cameraRig;
            canUse = canUseWhiteboard;
            playback.PlayChanged += OnPlayChanged;

            var drawingGo = new GameObject("Marker drawing surface", typeof(RectTransform), typeof(CanvasRenderer), typeof(WhiteboardGraphic));
            drawingGo.transform.SetParent(canvas, false);
            drawingRect = (RectTransform)drawingGo.transform;
            drawingRect.anchorMin = Vector2.zero;
            drawingRect.anchorMax = Vector2.one;
            drawingRect.offsetMin = drawingRect.offsetMax = Vector2.zero;
            drawingGraphic = drawingGo.GetComponent<WhiteboardGraphic>();
            drawingGraphic.raycastTarget = true;
            drawingGraphic.Strokes = strokes;
            drawingGraphic.CanReceiveInput = CanDrawAt;
            drawingGraphic.PointerDown = BeginStroke;
            drawingGraphic.PointerMoved = ContinueStroke;
            drawingGraphic.PointerUp = EndStrokeAt;

            toolbar = ReviewUi.Panel(canvas, "Whiteboard tools", 22, 178, 448, 44, new Color32(12, 21, 29, 238));
            var markerLabel=ReviewUi.Text(toolbar, "MARKER", 8, 8, 62, 28, 13, ReviewUi.Mint);
            markerLabel.alignment = TextAlignmentOptions.Center;
            markerLabel.textWrappingMode = TextWrappingModes.NoWrap;
            drawButton = ReviewUi.Button(toolbar, "Draw", 74, 6, 68, 32, ToggleDrawing);
            drawButton.GetComponentInChildren<TextMeshProUGUI>().fontSize=18;
            colorButtons = new Button[MarkerColors.Length];
            for (int i = 0; i < MarkerColors.Length; i++)
                colorButtons[i] = CreateColorButton(i, 150 + i * 34);
            undoButton = ReviewUi.Button(toolbar, "Undo", 290, 6, 68, 32, Undo);
            ReviewUi.Button(toolbar, "Clear", 366, 6, 68, 32, Clear);
            undoButton.GetComponentInChildren<TextMeshProUGUI>().fontSize=14;
            toolbar.GetChild(toolbar.childCount-1).GetComponentInChildren<TextMeshProUGUI>().fontSize=14;
            UpdateToolbar();
        }

        void OnDestroy()
        {
            if (playback != null) playback.PlayChanged -= OnPlayChanged;
        }

        Button CreateColorButton(int colorIndex, float x)
        {
            var button = ReviewUi.Button(toolbar, "", x, 6, 28, 32, () => SelectColor(colorIndex));
            var swatchGo = new GameObject("Marker color", typeof(RectTransform), typeof(Image));
            swatchGo.transform.SetParent(button.transform, false);
            var swatchRect = (RectTransform)swatchGo.transform;
            swatchRect.anchorMin = swatchRect.anchorMax = new Vector2(0.5f, 0.5f);
            swatchRect.sizeDelta = new Vector2(17, 17);
            var swatch = swatchGo.GetComponent<Image>();
            swatch.sprite = UiStyle.Circle();
            swatch.color = MarkerColors[colorIndex];
            swatch.raycastTarget = false;
            return button;
        }

        void Update()
        {
            bool available = playback != null && playback.CanPlay && (canUse == null || canUse());
            toolbar.gameObject.SetActive(available);
            drawingGraphic.enabled = available;
            drawingGraphic.InputEnabled = available && drawingMode;
            if (!available)
            {
                EndStroke();
                return;
            }
            drawingGraphic.ExcludedRect = toolbar;
            if (playback.IsPlaying && drawingMode) ToggleDrawing();
        }

        bool CanDrawAt(Vector2 screen)
        {
            return drawingMode && cameras != null && cameras.ActiveCamera != null &&
                   stage.Contains(screen) &&
                   !RectTransformUtility.RectangleContainsScreenPoint(toolbar, screen, null);
        }

        void BeginStroke(Vector2 screen)
        {
            if (!CanDrawAt(screen)) return;
            activeStroke = new Stroke(MarkerColors[selectedColor]);
            strokes.Add(activeStroke);
            AddPoint(screen);
            UpdateToolbar();
        }

        void ContinueStroke(Vector2 screen)
        {
            if (activeStroke != null) AddPoint(screen);
        }

        void EndStrokeAt(Vector2 screen)
        {
            if (activeStroke != null) AddPoint(screen);
            EndStroke();
        }

        void EndStroke() => activeStroke = null;

        void AddPoint(Vector2 screen)
        {
            if (!stage.Contains(screen) || activeStroke == null || !RectTransformUtility.ScreenPointToLocalPointInRectangle(drawingRect, screen, null, out Vector2 local))
                return;
            if (activeStroke.Points.Count == 0 || Vector2.Distance(activeStroke.Points[activeStroke.Points.Count - 1], local) >= 1.5f)
            {
                activeStroke.Points.Add(local);
                drawingGraphic.SetVerticesDirty();
            }
        }

        void ToggleDrawing()
        {
            drawingMode = !drawingMode;
            if (drawingMode) playback.Scrub(playback.CurrentFrame);
            else EndStroke();
            UpdateToolbar();
        }
        void SelectColor(int index) { selectedColor = index; UpdateToolbar(); }
        void Undo()
        {
            if (strokes.Count == 0) return;
            strokes.RemoveAt(strokes.Count - 1);
            drawingGraphic.SetVerticesDirty();
            UpdateToolbar();
        }
        void Clear()
        {
            activeStroke = null;
            strokes.Clear();
            drawingGraphic.SetVerticesDirty();
            UpdateToolbar();
        }
        void OnPlayChanged(PlayTimeline _) { pendingLayer=null; drawingMode = false; Clear(); }

        void UpdateToolbar()
        {
            if (drawButton == null) return;
            bool expanded = drawingMode || strokes.Count > 0;
            toolbar.sizeDelta = new Vector2(expanded ? 448 : 82, 44);
            foreach (Transform item in toolbar)
                if (item != drawButton.transform) item.gameObject.SetActive(expanded);
            ((RectTransform)drawButton.transform).anchoredPosition = new Vector2(expanded ? 74 : 7,-6);
            SetButtonStyle(drawButton, drawingMode);
            drawButton.GetComponentInChildren<TextMeshProUGUI>().text = drawingMode ? "Stop" : "Draw";
            undoButton.interactable = strokes.Count > 0;
            for (int i = 0; i < colorButtons.Length; i++) SetButtonStyle(colorButtons[i], i == selectedColor);
        }

        static void SetButtonStyle(Button button, bool selected)
        {
            var background = button.GetComponent<Image>();
            background.color = selected ? ReviewUi.Mint : new Color32(41, 60, 74, 255);
            var label = button.GetComponentInChildren<TextMeshProUGUI>();
            if (label != null) label.color = selected ? ReviewUi.Ink : UiStyle.Text;
        }
    }

    public sealed class WhiteboardGraphic : Graphic, IPointerDownHandler, IDragHandler, IPointerUpHandler, ICanvasRaycastFilter
    {
        public List<ScreenWhiteboard.Stroke> Strokes { get; set; }
        public Func<Vector2, bool> CanReceiveInput { get; set; }
        public Action<Vector2> PointerDown { get; set; }
        public Action<Vector2> PointerMoved { get; set; }
        public Action<Vector2> PointerUp { get; set; }
        public RectTransform ExcludedRect { get; set; }
        public Rect ActiveCameraRect { get; set; }
        public bool InputEnabled { get; set; }
        const float Width = 3.5f;

        public bool IsRaycastLocationValid(Vector2 screenPoint, Camera eventCamera)
        {
            if (!InputEnabled || !ActiveCameraRect.Contains(screenPoint)) return false;
            return ExcludedRect == null ||
                   !RectTransformUtility.RectangleContainsScreenPoint(ExcludedRect, screenPoint, eventCamera);
        }

        public void OnPointerDown(PointerEventData eventData)
        {
            if (!InputEnabled || CanReceiveInput == null || !CanReceiveInput(eventData.position)) return;
            PointerDown?.Invoke(eventData.position);
            eventData.Use();
        }

        public void OnDrag(PointerEventData eventData)
        {
            if (!InputEnabled) return;
            PointerMoved?.Invoke(eventData.position);
            eventData.Use();
        }

        public void OnPointerUp(PointerEventData eventData)
        {
            PointerUp?.Invoke(eventData.position);
            eventData.Use();
        }

        protected override void OnPopulateMesh(VertexHelper vh)
        {
            vh.Clear();
            if (Strokes == null) return;
            foreach (var stroke in Strokes)
            {
                if (stroke.Points.Count == 1)
                {
                    AddDot(vh, stroke.Points[0], stroke.Color);
                    continue;
                }
                for (int i = 1; i < stroke.Points.Count; i++)
                    AddSegment(vh, stroke.Points[i - 1], stroke.Points[i], stroke.Color);
            }
        }

        static void AddDot(VertexHelper vh, Vector2 point, Color color)
        {
            float radius = Width * 0.65f;
            AddQuad(vh, point + new Vector2(-radius, -radius), point + new Vector2(-radius, radius),
                point + new Vector2(radius, radius), point + new Vector2(radius, -radius), color);
        }

        static void AddSegment(VertexHelper vh, Vector2 from, Vector2 to, Color color)
        {
            Vector2 delta = to - from;
            if (delta.sqrMagnitude < 0.001f) { AddDot(vh, from, color); return; }
            Vector2 normal = new Vector2(-delta.y, delta.x).normalized * (Width * 0.5f);
            AddQuad(vh, from + normal, from - normal, to - normal, to + normal, color);
        }

        static void AddQuad(VertexHelper vh, Vector2 a, Vector2 b, Vector2 c, Vector2 d, Color color)
        {
            int start = vh.currentVertCount;
            vh.AddVert(a, color, Vector2.zero);
            vh.AddVert(b, color, Vector2.zero);
            vh.AddVert(c, color, Vector2.zero);
            vh.AddVert(d, color, Vector2.zero);
            vh.AddTriangle(start, start + 1, start + 2);
            vh.AddTriangle(start, start + 2, start + 3);
        }
    }
}
