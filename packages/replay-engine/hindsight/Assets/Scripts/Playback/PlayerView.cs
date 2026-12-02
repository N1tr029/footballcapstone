using Hindsight.Data;
using TMPro;
using UnityEngine;

namespace Hindsight.Playback
{
    /// <summary>
    /// Visual for one player. Lives on PlayerAnimated.prefab (Hindsight > Setup Animated Player).
    /// The root's forward (+z) is the player's facing. The Animator's locomotion blend tree
    /// follows the tracking velocity; a prefab without an Animator just slides.
    /// </summary>
    public class PlayerView : MonoBehaviour
    {
        static readonly int BaseColor = Shader.PropertyToID("_BaseColor");
        static readonly int ForwardParam = Animator.StringToHash("Forward");
        static readonly int StrafeParam = Animator.StringToHash("Strafe");
        static readonly int LocomotionState = Animator.StringToHash("Locomotion");
        static readonly int TackledState = Animator.StringToHash("Tackled");
        /// <summary>Seconds of play time for the blend parameters to catch up; the data is 10 Hz.</summary>
        const float MotionDamping = 0.15f;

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
        bool positionEstimated;
        bool recommended;
        string Label => (recommended ? "* " : "") + Info.OverheadLabel + (positionEstimated ? " ~" : "");

        public PlayerInfo Info { get; private set; }
        public float EyeHeight => eyeHeight;
        /// <summary>World position of a ball this player is carrying. (When they are tackled,
        /// PlaybackController takes over and knocks it loose.)</summary>
        public Vector3 BallHoldPosition
        {
            get
            {
                Transform hand=animator != null && animator.isHuman ? animator.GetBoneTransform(HumanBodyBones.RightHand) : null;
                return hand != null ? hand.position + transform.right * .06f : transform.TransformPoint(ballHoldOffset);
            }
        }

        /// <summary>Seconds the Tackled clip lasts; 0 when the prefab has none.</summary>
        public float FallClipLength => animator != null ? fallClipLength : 0f;

        /// <summary>True while the Tackled animation is showing.</summary>
        public bool IsFallen => fallSeconds >= 0f;

        public void Setup(PlayerInfo info, TeamColors.Kit kit)
        {
            Info = info;
            positionEstimated = false;
            recommended = false;
            name = $"{info.club} {info.NumberLabel} {info.name}";
            foreach(var renderer in GetComponentsInChildren<Renderer>(true))
            {
                if(renderer is MeshRenderer && renderer.GetComponent<TMP_Text>()!=null)continue;
                renderer.shadowCastingMode=UnityEngine.Rendering.ShadowCastingMode.On;renderer.receiveShadows=true;
            }
            Tint(jerseyRenderers, kit.Jersey);
            Tint(trimRenderers, kit.Number);
            if (numberLabel != null)
            {
                numberLabel.text = info.OverheadLabel;
                numberLabel.color = kit.Number;
            }
        }

        /// <param name="position">Unity world position.</param>
        /// <param name="yaw">Degrees about +Y; same convention as the data's o/dir.</param>
        public void SetPose(Vector3 position, float yaw)
        {
            transform.SetPositionAndRotation(position, Quaternion.Euler(0f, yaw, 0f));
        }

        /// <param name="velocity">Yards per second of play time in the player's own frame: x = right, y = forward.</param>
        /// <param name="rate">Playback speed; 0 while paused, which freezes the pose.</param>
        public void SetMotion(Vector2 velocity, float distance, float seconds, float contact = 0f)
        {
            if (animator == null || fallSeconds >= 0f) return;
            if (velocity.magnitude < .3f) velocity=Vector2.zero;
            velocity *= 1f-contact*.85f;
            animator.SetFloat(StrafeParam, velocity.x);
            animator.SetFloat(ForwardParam, velocity.y);
            // Distance, rather than accumulated render time, drives the gait.
            // Pause, scrubbing, reverse seeking and repeated loads agree.
            float phase=velocity.sqrMagnitude>.01f ? distance/2.4f : seconds*.25f;
            animator.speed=0f;
            animator.Play(LocomotionState,0,Mathf.Repeat(phase,1f));
            animator.Update(0f);
            if (contact>0 && animator.isHuman)
            {
                Transform spine=animator.GetBoneTransform(HumanBodyBones.Spine);
                if(spine!=null)spine.localRotation*=Quaternion.Euler(18f*contact,0,0);
            }
        }

        /// <param name="seconds">Play time since the fall began; negative = on their feet. The pose is
        /// set from this every frame rather than played forward, so scrubbing and slow motion match.</param>
        public void SetFallen(float seconds, float duration = .65f)
        {
            if (animator == null || fallClipLength <= 0f) return;
            if (seconds < 0f)
            {
                if (fallSeconds >= 0f) animator.Play(LocomotionState, 0, 0f); // scrubbed back before the tackle
                fallSeconds = -1f;
                return;
            }
            fallSeconds = seconds;
            animator.speed = 0f;
            animator.Play(TackledState, 0, Mathf.Clamp01(seconds / Mathf.Max(duration,.1f)));
            animator.Update(0f);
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

        public void SetRecommended(bool value)
        {
            recommended = value;
            if (numberLabel != null && Info != null) numberLabel.text = Label;
        }

        void ApplyVisibility()
        {
            renderers ??= GetComponentsInChildren<Renderer>(true);
            bool show = !hiddenByCamera && !offCamera;
            foreach (var r in renderers)
                if (r != null) r.enabled = show;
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
