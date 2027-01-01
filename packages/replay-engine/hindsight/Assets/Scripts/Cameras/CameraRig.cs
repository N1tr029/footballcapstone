using System;
using Hindsight.Field;
using Hindsight.Playback;
using UnityEngine;

namespace Hindsight.Cameras
{
    /// <summary>
    /// Five replay views, cycled with Next():
    ///   TopDown      orthographic, follows the formation with manual pan and zoom
    ///   Broadcast    sideline view that follows play in both axes
    ///   Offense      wide downfield view behind the pocket (default)
    ///   FirstPerson  from the followed player's head, looking along their body orientation
    ///   ThirdPerson  close behind and above the followed player
    /// The first- and third-person views follow the ball carrier by default, and ride behind
    /// the ball while it is in the air or loose. FollowPlayer() pins them to one player instead.
    /// All cameras are tagged MainCamera; only the active one is enabled, so Camera.main tracks it.
    /// </summary>
    [DefaultExecutionOrder(-100)] // position cameras before billboards read them
    public class CameraRig : MonoBehaviour
    {
        public enum View { TopDown, Broadcast, FirstPerson, ThirdPerson, Offense }

        [Header("Top-down")]
        [Tooltip("Yards of space kept around the field.")]
        [SerializeField] float topDownMargin = 4f;
        [Tooltip("Slightly tighter framing for the overhead replay.")]
        [SerializeField, Range(0.8f, 1f)] float topDownZoom = 0.94f;

        [Header("Broadcast")]
        [Tooltip("Sideline camera height and distance behind the boundary, in yards.")]
        [SerializeField] Vector2 sidelineTower = new Vector2(18.5f, 13f);
        [Tooltip("Yards from the chosen sideline to the center of the pre-snap frame.")]
        [SerializeField] float formationDepth = 20.5f;
        [Tooltip("Half the vertical span at the subject, in yards, for formation, pursuit and contact.")]
        [SerializeField] Vector3 framing = new Vector3(9.5f, 6.4f, 4.25f);
        [Tooltip("Seconds of tracking to sample on either side of the current frame.")]
        [SerializeField] float followSmoothTime = 0.35f;
        [SerializeField] float minFollowX = 25f;
        [SerializeField] float maxFollowX = 95f;

        [Header("First person")]
        [SerializeField] float firstPersonFov = 75f;
        [Tooltip("Degrees the view is tilted down.")]
        [SerializeField] float firstPersonPitch = 4f;
        [Tooltip("Yards behind the ball while it is in the air or loose.")]
        [SerializeField] float ballChaseDistance = 1.5f;
        [SerializeField] float ballChaseHeight = 0.3f;

        [Header("Third person")]
        [SerializeField] float thirdPersonFov = 60f;
        [SerializeField] float thirdPersonDistance = 4f;
        [SerializeField] float thirdPersonHeight = 2.2f;
        [Tooltip("Yards ahead of the subject the camera aims at.")]
        [SerializeField] float thirdPersonLookAhead = 4f;

        [Header("Follow")]
        [Tooltip("Seconds to smooth the subject's heading (orientation data is jittery).")]
        [SerializeField] float headingSmoothTime = 0.15f;
        [Tooltip("Seconds to blend when the subject changes, e.g. QB to ball to receiver.")]
        [SerializeField] float subjectBlendTime = 0.35f;

        [SerializeField] Color background = new Color32(0x16, 0x1C, 0x24, 0xFF);

        public View Current { get; private set; } = View.TopDown;
        public bool IsFollowView => Current is View.FirstPerson or View.ThirdPerson;
        public Camera TopDown { get; private set; }
        public Camera Broadcast { get; private set; }
        public Camera Follow { get; private set; }
        public Camera ActiveCamera => Current switch { View.TopDown => TopDown, View.Broadcast or View.Offense => Broadcast, _ => Follow };
        public bool BroadcastFromFarSideline => Current == View.Offense ? reverseOffense : broadcastFromFarSideline;

        /// <summary>nflId the follow views are pinned to, or 0 to follow the ball.</summary>
        public long FollowedPlayerId { get; private set; }
        public PlayTimeline.FollowEvidence FollowQuality { get; private set; }
        string pinVideo, pinClip;
        /// <summary>Raised when the follow choice changes, including a reset on a new play.</summary>
        public event Action FollowChanged;

        PlaybackController playback;
        Transform target;
        bool broadcastFromFarSideline;
        bool contactCloseUp;
        float topDownPanX;
        float topDownPanZ;
        float topDownZoomFactor = 1f;
        float broadcastPanX;
        float broadcastPanY;
        float broadcastZoomFactor = 1f;
        float orbit, elevation;
        float playerZoom = 1f;
        float offenseZoom = 1f, offenseSide, offenseHeight;
        Vector2 formationCenter;
        // Distance needed to frame the nearest and widest players changes
        // with the aspect ratio, especially when the film pane is open.
        float setupAspect, setupDistance;
        bool setupReversed;
        bool reverseOffense;
        Vector3[] sidelineSubjects; // field x, field y, availability of a ball or carrier

        int followedIndex = -1;        // index into Timeline.Players, -1 = follow the ball
        int snapReceiver = -1;
        int lastSubject = int.MinValue; // player index, -1 for the ball
        float heading;
        float headingVelocity;
        float lastFollowFrame;
        bool snap = true;
        float blend = 1f;
        Vector3 blendFromPosition;
        Quaternion blendFromRotation;
        PlayerView hiddenView;

        public void Build(PlaybackController playbackController)
        {
            playback = playbackController;
            playback.PlayChanged += OnPlayChanged;

            CreateBackdrop();
            TopDown = CreateCamera("TopDownCamera");
            TopDown.orthographic = true;
            TopDown.transform.SetPositionAndRotation(
                new Vector3(FieldBuilder.Length / 2f, 60f, FieldBuilder.Width / 2f),
                Quaternion.Euler(90f, 0f, 0f));

            Broadcast = CreateCamera("BroadcastCamera");
            Broadcast.orthographic = false;

            Follow = CreateCamera("FollowCamera");
            Follow.orthographic = false;

            SetView(View.Offense);
        }

        void OnDestroy()
        {
            if (playback != null) playback.PlayChanged -= OnPlayChanged;
        }

        void OnDisable() => Hide(null);

        /// <summary>What the broadcast camera follows (normally the ball).</summary>
        public void SetTarget(Transform followTarget)
        {
            target = followTarget;
        }

        /// <summary>Cycle through all replay cameras.</summary>
        public void Next(int direction = 1)
        {
            int count = Enum.GetValues(typeof(View)).Length;
            SetView((View)((((int)Current + direction) % count + count) % count));
        }

        public void SetView(View view)
        {
            if (view == View.TopDown && Current == view)
            {
                topDownZoomFactor=1f;
                topDownPanX=topDownPanZ=0f;
            }
            if (view == View.ThirdPerson && Current == view)
            {
                orbit = elevation = 0;
                playerZoom = 1f;
            }
            if (view == View.Offense && Current == view)
            {
                offenseZoom = 1f;
                offenseSide = offenseHeight = 0;
                reverseOffense = false;
            }
            Current = view;
            contactCloseUp = false;
            TopDown.gameObject.SetActive(view == View.TopDown);
            Broadcast.gameObject.SetActive(view is View.Broadcast or View.Offense);
            Follow.gameObject.SetActive(IsFollowView);
            Follow.fieldOfView = view == View.FirstPerson ? firstPersonFov : thirdPersonFov;
            Follow.nearClipPlane = view == View.FirstPerson ? 0.05f : 0.3f;
            snap = true;
            if (!IsFollowView) Hide(null);
            RefreshPlayerLabels();
        }

        /// <summary>Move the sideline camera to the opposite sideline while keeping the same play target.</summary>
        public void SwapSidelineAngle()
        {
            if (Current == View.Offense)
            {
                reverseOffense = !reverseOffense;
                offenseSide = 0;
                return;
            }
            if (Current != View.Broadcast) return;
            broadcastFromFarSideline = !broadcastFromFarSideline;
            broadcastPanY = -broadcastPanY;
        }

        /// <summary>Pan a field camera or orbit the pinned player in the follow view.</summary>
        public void PanHorizontal(int direction)
        {
            if (direction == 0) return;
            float step = 5f * Mathf.Sign(direction);
            if (Current == View.Offense)
                offenseSide = Mathf.Clamp(offenseSide + .5f*step,-18f,18f);
            else if (Current == View.ThirdPerson)
                orbit = Mathf.Repeat(orbit + 30f * Mathf.Sign(direction), 360f);
            else if (Current == View.TopDown)
                topDownPanX = Mathf.Clamp(topDownPanX + step, -FieldBuilder.Length / 2f, FieldBuilder.Length / 2f);
            else if (Current == View.Broadcast)
            {
                // From the far sideline, screen left points toward increasing field x.
                float screenDirection = broadcastFromFarSideline ? -1f : 1f;
                broadcastPanX = Mathf.Clamp(broadcastPanX + step * screenDirection, -40f, 40f);
            }
        }

        public void PanVertical(int direction)
        {
            if (direction == 0) return;
            float step = 5f * Mathf.Sign(direction);
            if (Current == View.Offense)
                offenseHeight = Mathf.Clamp(offenseHeight + .3f*step,-4.5f,9f);
            else if (Current == View.ThirdPerson)
                elevation = Mathf.Clamp(elevation + .45f * Mathf.Sign(direction),-1.65f,3f);
            else if (Current == View.TopDown)
                topDownPanZ = Mathf.Clamp(topDownPanZ + step, -FieldBuilder.Width / 2f, FieldBuilder.Width / 2f);
            else if (Current == View.Broadcast)
                broadcastPanY = Mathf.Clamp(broadcastPanY + step, -20f, 20f);
        }

        public void Zoom(int direction)
        {
            if (direction == 0) return;
            float factor = direction > 0 ? 0.86f : 1f / 0.86f;
            if (Current == View.Offense)
                offenseZoom = Mathf.Clamp(offenseZoom*factor,.58f,1.65f);
            else if (Current == View.ThirdPerson)
                playerZoom = Mathf.Clamp(playerZoom * factor, .49f, 2f);
            else if (Current == View.TopDown)
                topDownZoomFactor = Mathf.Clamp(topDownZoomFactor * factor, 0.45f, 4.5f);
            else if (Current == View.Broadcast)
                broadcastZoomFactor = Mathf.Clamp(broadcastZoomFactor * factor, 0.55f, 2.4f);
        }

        public bool ShowLabels { get; private set; }
        public void ToggleLabels()
        {
            ShowLabels = !ShowLabels;
            RefreshPlayerLabels();
        }

        void RefreshPlayerLabels()
        {
            if (playback == null) return;
            // Field-scale labels obscure the action in both close player cameras.
            foreach (var player in playback.PlayerViews)
                player.SetLabelsVisible(ShowLabels && !IsFollowView && !contactCloseUp);
        }

        /// <summary>Pin the follow views to one player, or pass 0 to follow the ball again.</summary>
        public void FollowPlayer(long nflId)
        {
            FollowedPlayerId = nflId;
            followedIndex = IndexOf(nflId);
            if (followedIndex < 0) FollowedPlayerId = 0;
            var film = playback.Timeline?.Play;
            pinVideo = film?.IsFilm == true ? film.sourceVideo?.videoId : null;
            pinClip = film?.IsFilm == true ? film.clipName : null;
            FollowQuality = PlayTimeline.FollowEvidence.Tracked;
            snap = true;
            FollowChanged?.Invoke();
        }

        void OnPlayChanged(PlayTimeline timeline)
        {
            // Views are reused between plays, so un-hide before the subject changes under us.
            Hide(null);
            contactCloseUp = false;
            RefreshPlayerLabels();
            snap = true;
            heading = AttackDirection(timeline) * 90f;
            if (timeline == null) target = null;
            sidelineSubjects = BuildSidelineSubjects(timeline);
            ReadFormation(timeline);
            snapReceiver = FindSnapReceiver(timeline);
            // Detector IDs repeat across uploads. Never hand a pinned player
            // to an unrelated clip just because it also has a p01.
            var film = timeline?.Play;
            if ((film?.IsFilm == true ? film.sourceVideo?.videoId : null) != pinVideo ||
                (film?.IsFilm == true ? film.clipName : null) != pinClip) FollowedPlayerId = 0;
            FollowQuality = PlayTimeline.FollowEvidence.Tracked;
            followedIndex = IndexOf(FollowedPlayerId);
            if (followedIndex < 0) FollowedPlayerId = 0;
            FollowChanged?.Invoke();
        }

        void LateUpdate()
        {
            if (TopDown == null) return;

            if (Current == View.TopDown) UpdateOverhead();
            if (Current == View.Broadcast) UpdateBroadcast();
            if (Current == View.Offense) UpdateOffense();
            if (IsFollowView) UpdateFollow();
        }

        float overheadSpan;
        void UpdateOverhead()
        {
            float aspect=Mathf.Max(.4f,TopDown.pixelWidth/(float)Mathf.Max(1,TopDown.pixelHeight));
            float midX=FieldBuilder.Length*.5f, midZ=FieldBuilder.Width*.5f;
            float whole=Mathf.Max(midZ+topDownMargin,(midX+topDownMargin)/aspect);
            float size=whole;
            Vector2 center=new Vector2(midX,midZ);
            var t=playback?.Timeline;
            if(t!=null && sidelineSubjects?.Length>0)
            {
                float frame=playback.CurrentFrame;
                Vector2 path=SidelineSample(frame,Mathf.Max(1.5f,t.FrameRate*.36f));
                float moving=Mathf.SmoothStep(0,1,(frame-t.SnapIndex)/(t.FrameRate*.85f));
                center=Vector2.Lerp(formationCenter+Vector2.right*AttackDirection(t)*2f,path,moving);
                // Use a fixed formation envelope. Never change zoom in response
                // to a missed player, a whistle, or a single-frame ball reading.
                size=Mathf.Max(overheadSpan,16f/aspect);
            }
            size=Mathf.Min(whole,size*topDownZoom*topDownZoomFactor);
            TopDown.orthographicSize=size;
            float edgeX=Mathf.Min(midX,size*aspect-1), edgeZ=Mathf.Min(midZ,size-1);
            TopDown.transform.position=new Vector3(
                Mathf.Clamp(center.x+topDownPanX,edgeX,FieldBuilder.Length-edgeX),60,
                Mathf.Clamp(center.y+topDownPanZ,edgeZ,FieldBuilder.Width-edgeZ));
        }

        // Frame from the spread of the observed formation, leaving the
        // measured roots alone. A lone stray track cannot force a stadium-wide shot.
        void ReadFormation(PlayTimeline t)
        {
            setupAspect = 0f;
            if (t == null) return;
            int f = t.SnapIndex;
            Vector2 spot = t.BallVisible(f) ? t.BallPosition(f) : FocusAt(t, f);
            if (t.Play.lineOfScrimmage > 0f && Mathf.Abs(t.Play.lineOfScrimmage-spot.x) < 9f)
                spot.x = t.Play.lineOfScrimmage;
            float left = spot.y, right = spot.y;
            float direction = AttackDirection(t);
            for (int i=0; i<t.Players.Length; i++)
            {
                if (!t.PlayerObserved(i,f)) continue;
                Vector2 point = t.PlayerPosition(i,f);
                float depth = (spot.x-point.x)*direction;
                if (depth < -6f || depth > 10f || point.y < 0f || point.y > FieldBuilder.Width) continue;
                left = Mathf.Min(left,point.y);
                right = Mathf.Max(right,point.y);
            }
            spot.y += Mathf.Clamp((left+right)*.5f-spot.y,-3.25f,3.25f);
            formationCenter = spot;
            overheadSpan = Mathf.Clamp(Mathf.Max(spot.y-left,right-spot.y)+4f,19f,29f);
            topDownPanX=topDownPanZ=0;
            topDownZoomFactor=1f;
        }

        // Fit pads and cleats in perspective. A wideout at the line and
        // a safety twelve yards deeper do not require the same lens width.
        // Fit once at the snap so tracking noise cannot pump the zoom.
        float PocketDistance(PlayTimeline play, float direction, float aspect, float lens)
        {
            if (setupAspect == aspect && setupReversed == reverseOffense) return setupDistance;
            setupAspect = aspect;
            setupReversed = reverseOffense;
            float distance = 15.4f;
            int snap = play.SnapIndex;
            for (int i = 0; i < play.Players.Length; i++)
            {
                if (!play.PlayerObserved(i, snap)) continue;
                Vector2 offset = play.PlayerPosition(i, snap) - formationCenter;
                float near = -direction * offset.x;
                if (near > (reverseOffense ? 20f : 11f) || Mathf.Abs(offset.y) > FieldBuilder.Width * .6f) continue;
                float across = (Mathf.Abs(offset.y) + .7f) / (.91f * lens * aspect);
                // View depth at helmet height with the lens tilted down
                // roughly 22 degrees. Allow room below backs for controls.
                float horizontal = (across + .94f * near + .84f) / 1.106f;
                float vertical = 2.5f * near + 2.1f;
                distance = Mathf.Max(distance, Mathf.Max(horizontal, vertical));
            }
            return setupDistance = Mathf.Min(distance, 50f);
        }

        // PlaybackHud fits the film panes after the camera LateUpdate.
        // Refit immediately so the first full-frame view doesn't render
        // from the previous half-width camera (or crop when splitting).
        internal void ViewportChanged()
        {
            if (Current == View.TopDown) UpdateOverhead();
            if (Current == View.Offense) UpdateOffense();
            if (Current == View.Broadcast) UpdateBroadcast();
        }

        void UpdateOffense()
        {
            PlayTimeline t = playback?.Timeline;
            if (t == null || sidelineSubjects == null || sidelineSubjects.Length == 0) return;
            float advance = AttackDirection(t);
            float direction = reverseOffense ? -advance : advance;
            float f = playback.CurrentFrame;
            float radius = Mathf.Max(1.6f,t.FrameRate*.48f);
            Vector3 path = SidelineSample(f,radius);
            Vector2 lead = SidelineSample(f+radius,radius) - SidelineSample(f-radius,radius);
            float live = Mathf.SmoothStep(0f,1f,(f-t.SnapIndex)/(t.FrameRate*1.22f));
            float flight = ThrowArc.HeightAt(t.Throw,f);
            float attack = Mathf.SmoothStep(0f,1f,Mathf.InverseLerp(-2f,7f,
                (path.x-formationCenter.x)*advance));
            float pursuit = live*path.z*attack;
            Vector2 center = Vector2.Lerp(formationCenter,(Vector2)path + Vector2.ClampMagnitude(.16f*lead,2f),live);
            float aspect = Mathf.Clamp(Broadcast.pixelWidth/(float)Mathf.Max(1,Broadcast.pixelHeight),.55f,3f);
            // Leave room below the QB for the backfield, and above the
            // safeties for developing routes. Narrow split panes dolly back.
            const float fov = 40f;
            float formation = PocketDistance(t,direction,aspect,Mathf.Tan(.5f*fov*Mathf.Deg2Rad));
            float trailing = Mathf.Lerp(formation,Mathf.Clamp(12f/aspect,10.8f,20f),live*.61f + pursuit*.39f);
            trailing = (trailing+.53f*flight)*offenseZoom;
            float height = Mathf.Max(4.1f,trailing*Mathf.Lerp(.49f,.435f,pursuit)+offenseHeight);
            float offset = Mathf.Lerp(1.75f,2.75f,live);
            Vector3 eye = new(center.x-direction*trailing,height,center.y-direction*offenseSide);
            Vector3 aim = new(center.x+direction*offset,.76f+.18f*flight,eye.z);
            Broadcast.fieldOfView = fov;
            Broadcast.transform.SetPositionAndRotation(eye,Quaternion.LookRotation(aim-eye));
        }

        // Only the camera bridges brief losses of the ball in video. The replay
        // still shows the original gaps and never creates observations here.
        static Vector3[] BuildSidelineSubjects(PlayTimeline play)
        {
            if (play == null) return null;
            var subjects = new Vector3[play.FrameCount];
            int previous = -1;
            for (int f = 0; f < subjects.Length; f++)
            {
                Vector2 center = FocusAt(play, f);
                bool tracked = play.BallVisible(f) || play.IsBallDead(f) || play.CarrierAt(f) >= 0;
                subjects[f] = new Vector3(center.x, center.y, tracked ? 1f : 0f);
                if (!tracked) continue;
                if (previous >= 0 && f - previous <= .6f * play.FrameRate)
                    for (int i = previous + 1; i < f; i++)
                        subjects[i] = Vector3.Lerp(subjects[previous], subjects[f], (float)(i - previous) / (f - previous));
                previous = f;
            }
            return subjects;
        }

        // Symmetric weights fade to zero with zero slope. This keeps a switch
        // from QB to pass to receiver smooth even when scrubbing backwards.
        Vector3 SidelineSample(float frame, float radius)
        {
            int last = sidelineSubjects.Length - 1;
            frame = Mathf.Clamp(frame, 0f, last);
            float total = 0f;
            Vector3 sum = Vector3.zero;
            int end = Mathf.FloorToInt(frame + radius);
            for (int f = Mathf.CeilToInt(frame - radius); f <= end; f++)
            {
                float t = (f - frame) / radius;
                float w = 1f - t * t;
                sum += sidelineSubjects[Mathf.Clamp(f, 0, last)] * (w * w);
                total += w * w;
            }
            return sum / total;
        }

        // Sample in play time. A scrub to the catch should show the same framing as
        // playback at 0.25x, and the view must stay put while a coach draws on it.
        void UpdateBroadcast()
        {
            PlayTimeline timeline = playback != null ? playback.Timeline : null;
            float frame = playback != null ? playback.CurrentFrame : 0f;
            float side = broadcastFromFarSideline ? -1f : 1f;
            float near = broadcastFromFarSideline ? FieldBuilder.Width : 0f;
            var focus = target != null
                ? new Vector2(target.position.x, target.position.z)
                : new Vector2(FieldBuilder.Length * .5f, near + side * formationDepth);
            float action = 0f, finish = 0f, flight = 0f;
            if (timeline != null && sidelineSubjects?.Length > 0 && playback.Ball != null && target == playback.Ball.transform)
            {
                float h = Mathf.Max(1.5f, timeline.FrameRate * followSmoothTime);
                Vector3 path = SidelineSample(frame, h);
                Vector2 ahead = SidelineSample(frame + h, h);
                Vector2 behind = SidelineSample(frame - h, h);
                Vector2 lead = Vector2.ClampMagnitude((ahead - behind) * .23f, 2.7f);
                float sinceSnap = (frame - timeline.SnapIndex) / timeline.FrameRate;
                float pursuit = Mathf.SmoothStep(0f, 1f, sinceSnap / 1.25f);
                // Widen to include the observed group when video loses the ball.
                action = pursuit * path.z;
                flight = ThrowArc.HeightAt(timeline.Throw, frame);
                if (timeline.Contact.FinishIndex >= 0 && (timeline.Contact.Inferred || timeline.TackledPlayer >= 0))
                {
                    float toContact = (timeline.Contact.FinishIndex - frame) / timeline.FrameRate;
                    finish = Mathf.SmoothStep(0f, 1f, 1f - toContact / 1.25f) * path.z;
                }
                // Keep the formation steady through the snap, then pan into the
                // pocket. Let the runner catch up to the framing at contact.
                float line = timeline.Play.lineOfScrimmage;
                if (line <= 0f) line = sidelineSubjects[timeline.SnapIndex].x;
                var formation = new Vector2(line + AttackDirection(timeline) * 1.7f, near + side * formationDepth);
                var moving = (Vector2)path + lead * (1f - finish);
                focus = Vector2.Lerp(formation, moving, Mathf.Max(pursuit, finish));
            }

            // Floating numerals stack over each other in the pile. Keep them
            // on video, where the tilde is part of the tracking provenance.
            bool closeUp = finish > .44f && timeline != null && !timeline.Play.IsFilm;
            if (closeUp != contactCloseUp)
            {
                contactCloseUp = closeUp;
                RefreshPlayerLabels();
            }
            float aimX = Mathf.Clamp(focus.x + broadcastPanX, 0f, FieldBuilder.Length);
            float aimZ = Mathf.Clamp(focus.y + broadcastPanY * side, 0f, FieldBuilder.Width);
            // The tower stays slightly inside the play, panning towards either
            // end zone without ever clamping the subject to the camera rail.
            float railX = ClampX(Mathf.Lerp(aimX, FieldBuilder.Length * .5f, .14f));
            var position = new Vector3(Mathf.Clamp(railX, aimX - 11f, aimX + 11f),
                sidelineTower.x, near - side * sidelineTower.y);
            var aim = new Vector3(aimX, Mathf.Lerp(.95f + flight * .45f, .55f, finish), aimZ);
            Vector3 look = aim - position;

            // Set the shot size in yards at the subject. The same runner stays
            // readable crossing the field, and a split pane keeps lateral context.
            float aspect = Mathf.Max(.5f, Broadcast.pixelWidth / (float)Mathf.Max(1, Broadcast.pixelHeight));
            float span = Mathf.Lerp(Mathf.Max(framing.x, 13f / aspect), Mathf.Max(framing.y, 8.5f / aspect), action);
            // Ease the lens into the finish without changing the path of any
            // participant. Leave space on both sides for a second defender.
            float finishSpan = timeline?.Play.IsFilm == true
                ? Mathf.Max(2.75f, 3.15f / aspect) : Mathf.Max(framing.z, 5.5f / aspect);
            span = Mathf.Lerp(span, finishSpan, finish);
            // Share the frame between a high throw and the route underneath.
            float slope = (span + .3f * flight) / (look.magnitude * broadcastZoomFactor);
            Broadcast.fieldOfView = Mathf.Clamp(2f * Mathf.Atan(slope) * Mathf.Rad2Deg, 3f, 76f);
            Broadcast.transform.SetPositionAndRotation(position, Quaternion.LookRotation(look));
        }

        static float AttackDirection(PlayTimeline timeline) => timeline?.Play?.DisplayAttackSign ?? 1f;

        static Vector2 FocusAt(PlayTimeline timeline, float frame)
        {
            // Tracking can leave the ball several yards from the carrier even at
            // the whistle. Frame the player holding the rendered football.
            int runner = timeline.CarrierAt(frame);
            if (runner >= 0 && timeline.PlayerVisible(runner, frame))
                return timeline.PlayerPosition(runner, frame);
            if (timeline.BallVisible(frame) || timeline.IsBallDead(frame))
                return timeline.BallPosition(frame);
            // Video can begin before a ball is detected, or have no ball at all.
            Vector2 sum = Vector2.zero;
            int count = 0;
            for (int p = 0; p < timeline.Players.Length; p++)
            {
                if (!timeline.PlayerVisible(p, frame)) continue;
                sum += timeline.PlayerPosition(p, frame);
                count++;
            }
            return count > 0 ? sum / count : new Vector2(FieldBuilder.Length * .5f, FieldBuilder.Width * .5f);
        }

        // The snap travels backwards. Riding it at ground level before spinning
        // through 180 degrees loses the formation. When possession is known,
        // start on the QB receiving the snap for the automatic close views.
        static int FindSnapReceiver(PlayTimeline play)
        {
            if (play == null) return -1;
            int end = Mathf.Min(play.FrameCount - 1, play.SnapIndex + Mathf.CeilToInt(.6f * play.FrameRate));
            for (int f = play.SnapIndex; f <= end; f++)
            {
                int p = play.CarrierAt(f);
                if (p >= 0 && play.Players[p].position == "QB") return p;
            }
            return -1;
        }

        void UpdateFollow()
        {
            PlayTimeline timeline = playback != null ? playback.Timeline : null;
            if (timeline == null || playback.Ball == null) return;
            float frame = playback.CurrentFrame;
            float step = (frame - lastFollowFrame) / timeline.FrameRate;
            lastFollowFrame = frame;
            if ((!playback.IsPlaying && step != 0f) || step < 0f || step > .25f) snap = true;

            int subject = followedIndex >= 0 ? followedIndex : timeline.CarrierAt(frame);
            if (followedIndex < 0 && snapReceiver >= 0 && frame <= timeline.SnapIndex + .35f * timeline.FrameRate &&
                (subject < 0 || timeline.Players[subject].position == "C"))
                subject = snapReceiver;
            if (subject >= playback.PlayerViews.Count) subject = -1;
            Vector2 sighting = default;
            float bearing = 0f;
            var previousQuality = FollowQuality;
            FollowQuality = subject < 0 ? PlayTimeline.FollowEvidence.Tracked :
                timeline.FollowAt(subject, frame, out sighting, out bearing);
            bool hidden = subject >= 0 && !playback.ShowPlayer(subject, frame);
            // With no earlier sighting there is no player location to show.
            // Keep the selection and rejoin as soon as the subject enters.
            if (hidden && (followedIndex < 0 || FollowQuality == PlayTimeline.FollowEvidence.Waiting)) subject = -1;
            bool onBall = subject < 0;

            Vector3 anchor;
            float targetHeading;
            if (onBall)
            {
                Vector2 focus = FocusAt(timeline, frame);
                anchor = timeline.BallVisible(frame) || timeline.IsBallDead(frame)
                    ? playback.Ball.transform.position : new Vector3(focus.x, 1.4f, focus.y);
                anchor.y = Mathf.Max(1.1f, anchor.y);
                targetHeading = BallHeading(timeline, frame, snap ? AttackDirection(timeline) * 90f : heading);
            }
            else if (hidden)
            {
                anchor = new Vector3(sighting.x, 0f, sighting.y);
                targetHeading = bearing;
            }
            else
            {
                anchor = playback.PlayerViews[subject].transform.position;
                targetHeading = playback.PlayerViews[subject].transform.eulerAngles.y;
            }

            if (snap)
            {
                heading = targetHeading;
                headingVelocity = 0f;
                blend = 1f;
            }
            else
            {
                if (subject != lastSubject || (previousQuality == PlayTimeline.FollowEvidence.LastSeen &&
                    FollowQuality == PlayTimeline.FollowEvidence.Tracked))
                {
                    blendFromPosition = Follow.transform.position;
                    blendFromRotation = Follow.transform.rotation;
                    blend = 0f;
                }
                if (step > 0f)
                    heading = Mathf.SmoothDampAngle(heading, targetHeading, ref headingVelocity,
                        headingSmoothTime, Mathf.Infinity, step);
            }
            lastSubject = subject;
            snap = false;

            Quaternion yaw = Quaternion.Euler(0f, heading, 0f);
            Vector3 forward = yaw * Vector3.forward;
            Vector3 position;
            Quaternion rotation;

            if (Current == View.FirstPerson && !onBall)
            {
                position = hidden ? anchor + Vector3.up * 1.76f :
                    FirstPersonPosition(playback.PlayerViews[subject], playback.PlayerViews, forward);
                // Look down into the collision, then recover some horizon
                // at turf level. Never copy the full sideways helmet roll.
                float fall=hidden ? 0 : playback.PlayerViews[subject].FallProgress;
                float dip=fall*(1f-fall)*4f;
                float roll=0;
                if(fall>0)
                {
                    var impact=timeline.Contact.ImpactAt(subject,frame);
                    roll=(impact.Side<0 ? -1 : 1)*(impact.Carrier ? -1 : 1);
                }
                rotation = yaw * Quaternion.Euler(firstPersonPitch+dip*13f+fall*3f,0f,roll*(dip*4f+fall*9f));
            }
            else if (Current == View.FirstPerson)
            {
                position = anchor - forward * ballChaseDistance + Vector3.up * ballChaseHeight;
                rotation = Quaternion.LookRotation(anchor + forward * 4f - position);
            }
            else
            {
                // Approach the player's center as the lens moves in. Preserve
                // the ball chase when the play enters a free-flight segment.
                Vector3 axis = onBall ? forward : Quaternion.Euler(0,orbit,0) * forward;
                float distance = thirdPersonDistance * (onBall ? .85f : playerZoom);
                float height = onBall ? thirdPersonHeight * .6f :
                    Mathf.Max(.44f, 1f + (thirdPersonHeight - 1f)*playerZoom + elevation);
                position = anchor - axis * distance + Vector3.up * height;
                float ahead = onBall ? 1f : Mathf.SmoothStep(0f, .82f, Mathf.InverseLerp(.5f,1f,playerZoom));
                var look = anchor + axis * (thirdPersonLookAhead * ahead)
                    + Vector3.up * (onBall ? .65f : Mathf.Lerp(.97f,.56f,ahead));
                if (!onBall && !hidden)
                {
                    // Keep the lens out of nearby pads during an orbit. Lift
                    // over the obstruction without hiding defenders or moving
                    // anyone on the field. The result depends only on this frame.
                    float clearance = 0;
                    foreach (var other in playback.PlayerViews)
                    {
                        if (!other.Tracked || other == playback.PlayerViews[subject]) continue;
                        Vector3 delta = other.EyePosition - position;
                        float along = Vector3.Dot(delta,axis);
                        if (along < -.65f || along > distance * .86f) continue;
                        float lateral = Mathf.Abs(Vector3.Dot(delta,Vector3.Cross(Vector3.up,axis)));
                        float weight = Mathf.SmoothStep(1,0,Mathf.InverseLerp(.26f,.93f,lateral)) *
                            Mathf.SmoothStep(0,1,Mathf.InverseLerp(-.65f,0,along)) *
                            Mathf.SmoothStep(1,0,Mathf.InverseLerp(.63f,.86f,along/distance));
                        float lift = (other.EyePosition.y + .37f - anchor.y - .94f) /
                            Mathf.Max(.3f,1-along/distance) + .94f - height;
                        clearance = Mathf.Max(clearance,weight * Mathf.Min(lift,1.9f));
                    }
                    position.y += clearance;
                    look = Vector3.Lerp(look,anchor + Vector3.up * .92f,Mathf.Clamp01(clearance));
                }
                rotation = Quaternion.LookRotation(look - position);
            }

            if (blend < 1f)
            {
                blend = Mathf.Min(1f, blend + step / Mathf.Max(subjectBlendTime, .01f));
                float t = Mathf.SmoothStep(0f, 1f, blend);
                position = Vector3.Lerp(blendFromPosition, position, t);
                rotation = Quaternion.Slerp(blendFromRotation, rotation, t);
            }
            Follow.transform.SetPositionAndRotation(position, rotation);

            // Keep the helmet and pads of the followed player out of view.
            Hide(Current == View.FirstPerson && !onBall && !hidden ? playback.PlayerViews[subject] : null);
        }

        /// <summary>Ease a crowded head camera away from opposing pads. Use
        /// only this frame's pose so a cold seek has the same clearance.
        /// Orientation remains tied to the player's body, never a guessed gaze.</summary>
        public static Vector3 FirstPersonPosition(PlayerView subject,
            System.Collections.Generic.IReadOnlyList<PlayerView> players, Vector3 forward)
        {
            Vector3 eye = subject.EyePosition;
            float crowd = 0f;
            for (int i = 0; i < players.Count; i++)
            {
                PlayerView player = players[i];
                if (!player || player == subject || !player.Tracked ||
                    (player.transform.position - subject.transform.position).sqrMagnitude > 4f) continue;
                Vector3 head = player.EyePosition;
                Vector3 hip = player.transform.position + Vector3.up * Mathf.Min(.95f, player.EyeHeight * .55f);
                Vector3 body = head - hip;
                Vector3 closest = hip + body * Mathf.Clamp01(Vector3.Dot(eye - hip, body) / Mathf.Max(.01f, body.sqrMagnitude));
                Vector3 gap = closest - eye;
                // Don't back into a pursuer. In front, keep the eye behind
                // the pad shell and lift it slightly through a falling pile.
                float ahead = Mathf.InverseLerp(-.17f, 0f, Vector3.Dot(gap, forward));
                crowd = Mathf.Max(crowd, ahead * Mathf.SmoothStep(0f, 1f, Mathf.InverseLerp(.64f, .19f, gap.magnitude)));
            }
            return eye + (Vector3.up * .115f - forward * .29f) * crowd;
        }

        /// <summary>Ball's direction of travel in degrees (0 = +y, clockwise), or fallback when it's still.</summary>
        static float BallHeading(PlayTimeline timeline, float frame, float fallback)
        {
            if (frame <= timeline.SnapIndex + .35f * timeline.FrameRate || !timeline.BallVisible(frame))
                return AttackDirection(timeline) * 90f;
            float span = Mathf.Max(1f, timeline.FrameRate * .12f);
            Vector2 delta = timeline.BallPosition(frame + span) - timeline.BallPosition(frame - span);
            if (delta.sqrMagnitude < 0.05f * 0.05f) return fallback;
            return Mathf.Atan2(delta.x, delta.y) * Mathf.Rad2Deg;
        }

        void Hide(PlayerView view)
        {
            if (hiddenView == view) return;
            if (hiddenView != null) hiddenView.SetHidden(false);
            hiddenView = view;
            if (hiddenView != null) hiddenView.SetHidden(true);
        }

        int IndexOf(long nflId)
        {
            var players = playback != null ? playback.Timeline?.Players : null;
            if (nflId == 0 || players == null) return -1;
            for (int p = 0; p < players.Length; p++)
                if (players[p].nflId == nflId) return p;
            return -1;
        }

        float ClampX(float x) => Mathf.Clamp(x, minFollowX, maxFollowX);

        /// <summary>
        /// Clears the whole window to the background color before the view cameras draw.
        /// The review workspace shrinks the view cameras to part of the screen (camera.rect),
        /// and Unity only clears the area a camera covers, so without this the margins are never
        /// wiped: HUD text drawn there (status, hover text) piles up frame after frame.
        /// Renders nothing (empty culling mask), first (lowest depth), and isn't tagged
        /// MainCamera so Camera.main stays the active view.
        /// </summary>
        void CreateBackdrop()
        {
            var go = new GameObject("BackdropCamera");
            go.transform.SetParent(transform, false);
            var cam = go.AddComponent<Camera>();
            cam.clearFlags = CameraClearFlags.SolidColor;
            cam.backgroundColor = background;
            cam.cullingMask = 0;
            cam.depth = -100f;
            cam.rect = new Rect(0f, 0f, 1f, 1f);
        }

        Camera CreateCamera(string cameraName)
        {
            var go = new GameObject(cameraName) { tag = "MainCamera" };
            go.transform.SetParent(transform, false);
            var cam = go.AddComponent<Camera>();
            cam.clearFlags = CameraClearFlags.Skybox;
            cam.backgroundColor = background;
            cam.nearClipPlane = 0.3f;
            cam.farClipPlane = 300f;
            return cam;
        }
    }
}
