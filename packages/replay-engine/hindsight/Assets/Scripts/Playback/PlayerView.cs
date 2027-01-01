using Hindsight.Data;
using TMPro;
using UnityEngine;

namespace Hindsight.Playback
{
    /// <summary>
    /// Visual for one player. Lives on PlayerAnimated.prefab (Hindsight > Setup Animated Player).
    /// The root's forward (+z) is the player's facing. The animation graph uses the
    /// controller's humanoid clips, with an optional football-specific pose layer.
    /// </summary>
    public class PlayerView : MonoBehaviour, System.IDisposable
    {
        static readonly int BaseColor = Shader.PropertyToID("_BaseColor");
        [Tooltip("Renderers tinted with the jersey color.")]
        [SerializeField] Renderer[] jerseyRenderers;
        [Tooltip("Renderers tinted with the number/trim color (e.g. the facing marker).")]
        [SerializeField] Renderer[] trimRenderers;
        [SerializeField] TMP_Text numberLabel;
        [Tooltip("First-person camera height above the turf, in yards.")]
        [SerializeField] float eyeHeight = 0.75f;
        [Tooltip("Where a carried ball sits, in the player's frame (x right, y up, z forward), yards: tucked under the right arm.")]
        [SerializeField] Vector3 ballHoldOffset = new(0.22f, 1.15f, 0.22f);

        [Header("Animation (optional)")]
        [Tooltip("Locomotion animator with Forward and Strafe floats (yd/s). Empty = no animation.")]
        [SerializeField] Animator animator;
        [Tooltip("Ground speed (yd/s) of the fastest clip in the blend tree. Faster than this, the clip plays faster.")]
        [SerializeField] float topClipSpeed = 7.5f;
        [Tooltip("Length in seconds of the controller's Tackled clip (Fall Flat). 0 = no fall animation.")]
        [SerializeField] float fallClipLength;

        MaterialPropertyBlock block;
        Renderer[] renderers;
        bool hiddenByCamera;
        bool labelsVisible = true;
        bool offCamera;
        float fallSeconds = -1f;
        float fallDuration = .65f;
        AthleteSkin skin;
        internal AthleteMotion Athlete { get; private set; }
        internal Vector3 BuildScale { get; private set; }
        FootballMotion motion;
        FootballPose pose;
        PlayerUniform uniform;
        FieldHelmet helmet;
        bool lineman, passer;
        float phaseOffset;
        Vector3 originalScale;
        bool positionEstimated;
        bool recommended;
        string Label => (recommended ? "* " : "") + Info.OverheadLabel + (positionEstimated ? " ~" : "");

        public PlayerInfo Info { get; private set; }
        public float EyeHeight => skin != null ? Mathf.Clamp(skin.Eye.y - transform.position.y, .25f, 2.1f) :
            pose == null ? eyeHeight : Mathf.Clamp(pose.EyeHeight, .35f, eyeHeight + .12f);
        // Follow the actual crouch and fall. Limit side-to-side gait sway
        // while keeping a level horizon and the tracked body heading.
        public Vector3 EyePosition
        {
            get
            {
                Vector3 anchor = transform.position + Vector3.up * EyeHeight;
                if (skin == null && pose == null) return anchor;
                Vector3 offset = Vector3.ProjectOnPlane((skin?.Eye ?? pose.Head) - anchor, Vector3.up);
                float weight = Mathf.InverseLerp(1.35f, .47f, EyeHeight);
                return anchor + Vector3.ClampMagnitude(offset * Mathf.Lerp(.52f, .91f, weight),
                    Mathf.Lerp(.19f, .61f, weight));
            }
        }
        public bool Tracked => !offCamera;
        static Vector3 Local(System.Numerics.Vector3 v) => new(v.X,v.Y,v.Z);
        public Vector3 BallHoldPosition => skin != null ? skin.ToField(Local(Athlete.Pocket)) :
            pose != null ? pose.BallPosition : transform.TransformPoint(ballHoldOffset);
        public Quaternion BallHoldRotation => skin != null ?
            Quaternion.LookRotation(transform.TransformVector(Vector3.Scale(BuildScale, Local(Athlete.BallAxis)))) :
            pose != null ? pose.BallRotation : transform.rotation;

        /// <summary>Seconds the Tackled clip lasts; 0 when the prefab has none.</summary>
        public float FallClipLength => animator != null ? fallClipLength : 0f;

        /// <summary>True while the Tackled animation is showing.</summary>
        public bool IsFallen => fallSeconds >= 0f;
        public float FallProgress => IsFallen ? Mathf.SmoothStep(0,1,fallSeconds/fallDuration) : 0f;

        public void Setup(PlayerInfo info, TeamColors.Kit kit, bool lowStance = false, bool throwing = false,
            PlayTimeline timeline = null, int player = -1)
        {
            Info = info;
            positionEstimated = false;
            recommended = false;
            name = $"{info.club} {info.NumberLabel} {info.name}";
            fallSeconds = -1f;
            lineman = AthleteTrack.IsLine(info.position);
            if (string.IsNullOrWhiteSpace(info.position)) lineman = lowStance;
            passer = info.position == "QB" || throwing;
            phaseOffset = ((info.nflId % 97) * 37 % 97) / 97f;

            if (timeline != null)
            {
                if (skin == null)
                {
                    animator.gameObject.SetActive(false);
                    skin = new AthleteSkin(transform);
                }
                BuildScale = lineman ? Local(AthleteMotion.LineBuild) :
                    info.position is "TE" or "LB" or "ILB" or "OLB" ? new Vector3(1.09f,1,1.06f) : Vector3.one;
                if (string.IsNullOrWhiteSpace(info.position) && info.padScale > 0)
                {
                    float width = Mathf.Clamp(info.padScale * (lowStance ? 1.13f : 1.045f), .95f, 1.24f);
                    BuildScale = new Vector3(width,1,Mathf.Lerp(1,width,.75f));
                }
                Athlete = AthleteTrack.Build(timeline, player, lineman,
                    new System.Numerics.Vector3(BuildScale.x,BuildScale.y,BuildScale.z));
                skin.Dress(kit,info.DisplayNumber,BuildScale);
                skin.SetVisible(!hiddenByCamera && !offCamera);
            }
            else SetupModel(info, kit, lowStance);
            if (numberLabel != null)
            {
                numberLabel.text = info.OverheadLabel;
                // Keep the floating label legible over turf and white yard lines.
                // Dark away numbers read well on the shirt but disappear on grass.
                Color accent = kit.Number.grayscale >= .52f ? kit.Number : kit.Jersey;
                numberLabel.color = Color.Lerp(accent, Color.white, .33f);
                if (numberLabel.fontSharedMaterial != null)
                {
                    numberLabel.fontSize = 6f;
                    numberLabel.outlineColor = new Color32(7, 17, 26, 255);
                    numberLabel.outlineWidth = .25f;
                }
            }
        }

        void SetupModel(PlayerInfo info, TeamColors.Kit kit, bool lowStance)
        {
            bool hasShirt = jerseyRenderers is { Length: 1 } && jerseyRenderers[0] != null && jerseyRenderers[0].name == "shirt";
            if (hasShirt && animator && animator.isHuman && helmet == null)
            {
                helmet = FieldHelmet.Attach(animator.GetBoneTransform(HumanBodyBones.Head), jerseyRenderers[0].sharedMaterial);
                // Refresh after adding the distant helmet. First-person and off-camera
                // visibility must include both levels of detail.
                renderers = null;
            }
            renderers ??= GetComponentsInChildren<Renderer>(true);
            foreach (Renderer renderer in renderers)
            {
                if (renderer is MeshRenderer && renderer.GetComponent<TMP_Text>() != null) continue;
                renderer.shadowCastingMode = UnityEngine.Rendering.ShadowCastingMode.On;
                renderer.receiveShadows = true;
            }
            if (animator != null)
            {
                if (motion == null) originalScale = animator.transform.localScale;
                // Wider pads and a deeper torso distinguish the line from the backs.
                // Always use the original proportions when this view changes players.
                Vector3 build = lineman ? new(1.19f, 1.035f, 1.13f) :
                    info.position is "TE" or "LB" or "ILB" or "OLB" ? new(1.09f, 1.025f, 1.06f) :
                    info.position is "RB" or "HB" ? new(1.05f, .975f, 1.04f) : Vector3.one;
                // Source silhouettes are a cue for pad width only. They say
                // nothing about height, position, stride or athletic ability.
                if (string.IsNullOrWhiteSpace(info.position) && info.padScale > 0f)
                {
                    float width = Mathf.Clamp(info.padScale * (lowStance ? 1.13f : 1.045f), .95f, 1.24f);
                    build = new Vector3(width, 1f, Mathf.Lerp(1f, width, .75f));
                }
                animator.transform.localScale = Vector3.Scale(originalScale, build);
                motion ??= new FootballMotion(animator);
                if (motion.IsValid) pose ??= new FootballPose(animator, transform);
            }
            if (hasShirt)
            {
                uniform ??= new PlayerUniform();
                uniform.Dress(jerseyRenderers[0], renderers, kit, info.DisplayNumber, helmet);
            }
            else Tint(jerseyRenderers, kit.Jersey);
            Tint(trimRenderers, kit.Number);
        }

        /// <param name="position">Unity world position.</param>
        /// <param name="yaw">Degrees about +Y; same convention as the data's o/dir.</param>
        public void SetPose(Vector3 position, float yaw)
        {
            transform.SetPositionAndRotation(position, Quaternion.Euler(0f, yaw, 0f));
        }

        /// <summary>Accumulate once per tracking step. Stride length grows with
        /// speed, limiting the cadence even at a sprint or during noisy video estimates.</summary>
        public static float StrideCycles(float distance, float speed, float turn = 0f)
        {
            float stride = Mathf.Lerp(1.45f, 2.52f, Mathf.InverseLerp(1.25f, 3.2f, speed));
            stride = Mathf.Lerp(stride, 4.12f, Mathf.InverseLerp(3.2f, 8.1f, speed));
            return distance / Mathf.Max(stride * (1f - .19f * turn), speed / 2.45f);
        }

        /// <summary>Local velocity is right/forward in yards per second. Pose weights are
        /// 0..1, except cut and drive (-1..1). The caller owns jump height via SetPose.</summary>
        public void SetMotion(Vector2 velocity, float distance, float seconds, float contact = 0f,
            float carry = 0f, float jump = 0f, float reach = 0f, float cut = 0f, float release = 0f,
            float cycles = -1f, float drive = 0f, PlayTimeline timeline = null, int player = -1)
        {
            if (motion == null || !motion.IsValid) return;
            float phase = (cycles < 0f ? distance / 2.6f : cycles) + phaseOffset;
            motion.Sample(velocity, seconds + phaseOffset * 4f, phase, topClipSpeed, fallSeconds, fallDuration, out float falling);
            float landing = Mathf.Clamp01((fallSeconds + .01f) / (fallDuration + .23f));
            PlayTimeline.FootPlant left = default, right = default;
            ReplayContact.Impact impact = default;
            float compression = 0f;
            if (timeline != null && player >= 0 && jump < 1f)
            {
                float frame = Mathf.Clamp(seconds * timeline.FrameRate, 0, timeline.LastFrame);
                impact = timeline.Contact.ImpactAt(player, frame);
                compression = timeline.Contact.JumpCompression(player, frame);
                if (falling < 1f)
                {
                    left = timeline.Plant(player, frame, phase, velocity.magnitude, -1f);
                    right = timeline.Plant(player, frame, phase, velocity.magnitude, 1f);
                }
            }
            pose.Apply(velocity, phase, falling, landing, lineman, passer,
                contact, carry, jump, reach, cut, release, drive, left, right, impact, compression);
        }

        /// <summary>Queue a fall for this frame's SetMotion. Negative seconds restore
        /// locomotion immediately, including when seeking backward through contact.</summary>
        public void SetFallen(float seconds, float duration = .65f)
        {
            fallSeconds = Athlete != null || FallClipLength > 0f ? seconds : -1f;
            fallDuration = Mathf.Max(.1f, duration);
        }

        internal void SampleAthlete(PlayTimeline timeline, int player, float frame, float grip)
        {
            Athlete.Solve(frame,grip);
            var action = timeline.Contact;
            var impact = action.PoseImpact(player, frame);
            Vector3 opponent = transform.InverseTransformPoint(impact.Opponent);
            Athlete.Finish(fallSeconds,fallDuration,action.JumpHeight(player,frame),
                action.JumpCompression(player,frame), new System.Numerics.Vector3(opponent.x,opponent.y,opponent.z),
                impact.Weight,impact.Side,player==action.Runner,impact.Blocking,
                action.Kind,action.Joins(player),player==action.Third);
        }

        // Render once, after the contact pass has seen the airborne and
        // grounded poses for the entire roster.
        internal void DisplayAthlete() =>
            skin.Apply(Athlete, !positionEstimated && !IsFallen && transform.position.y < .01f);

        internal void Park()
        {
            SetTracked(false);
            SetHidden(false);
            // Keep the renderer and its bones together. Release per-play
            // motion buffers so a long recording is not pinned by the pool.
            Athlete = null;
        }

        void OnDestroy() => Dispose();

        // Editor verification instantiates the prefab without entering play mode,
        // so OnDestroy is not guaranteed there.
        public void Dispose()
        {
            motion?.Dispose();
            uniform?.Dispose();
            helmet?.Dispose();
            motion = null;
            pose = null;
            uniform = null;
            helmet = null;
        }

        /// <summary>Hide or show this player's meshes and number (e.g. for a first-person camera inside them).</summary>
        public void SetHidden(bool hidden)
        {
            hiddenByCamera = hidden;
            ApplyVisibility();
        }

        public void SetLabelsVisible(bool visible)
        {
            if(labelsVisible==visible)return;
            labelsVisible=visible;
            ApplyVisibility();
        }

        /// <summary>False while the play has no sample of this player (video: off camera).</summary>
        public void SetTracked(bool tracked)
        {
            if (offCamera == !tracked) return;
            offCamera = !tracked;
            ApplyVisibility();
        }

        public void SetEstimated(bool estimated)
        {
            if (positionEstimated == estimated) return;
            positionEstimated = estimated;
            if (numberLabel != null && Info != null)
                numberLabel.text = Label;
        }

        public void RefreshNumber(TeamColors.Kit kit)
        {
            skin?.Dress(kit, Info.DisplayNumber, BuildScale);
            if (uniform != null) uniform.Dress(jerseyRenderers[0], renderers, kit, Info.DisplayNumber, helmet);
            if (numberLabel != null) numberLabel.text = Label;
        }

        public void SetRecommended(bool value)
        {
            recommended = value;
            if (numberLabel != null && Info != null) numberLabel.text = Label;
        }

        void ApplyVisibility()
        {
            bool show = !hiddenByCamera && !offCamera;
            if (skin != null) skin.SetVisible(show);
            else
            {
                renderers ??= GetComponentsInChildren<Renderer>(true);
                foreach (var r in renderers)
                    if (r != null) r.enabled = show;
            }
            if(numberLabel!=null)numberLabel.gameObject.SetActive(show&&labelsVisible);
        }

        void Tint(Renderer[] renderers, Color color)
        {
            if (renderers == null) return;
            block ??= new MaterialPropertyBlock();
            foreach (var r in renderers)
            {
                if (r == null) continue;
                r.GetPropertyBlock(block);
                block.SetColor(BaseColor, color);
                r.SetPropertyBlock(block);
            }
        }
    }
}
