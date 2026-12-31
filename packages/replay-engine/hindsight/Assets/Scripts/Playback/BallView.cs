using UnityEngine;

namespace Hindsight.Playback
{
    /// <summary>
    /// Visual for the football. Lives on BallModel.prefab. Points its long axis (+z) along
    /// its direction of travel while moving, and rolls about that axis by the given spin.
    /// </summary>
    public class BallView : MonoBehaviour
    {
        const float MinMoveForHeading = 0.02f;

        Vector3 lastPosition;
        bool hasLast;
        Quaternion heading = Quaternion.identity;
        Renderer[] renderers;
        bool visible = true;

        /// <summary>False while the play has no ball position (video: not seen, no known carrier).</summary>
        public void SetVisible(bool show)
        {
            if (show == visible) return;
            visible = show;
            renderers ??= GetComponentsInChildren<Renderer>(true);
            foreach (var r in renderers)
                if (r != null) r.enabled = show;
        }

        /// <summary>Use a sampled pose for carries and replay flight. No previous frame is required.</summary>
        public void SetCarried(Vector3 position, Quaternion rotation)
        {
            heading = rotation;
            lastPosition = position;
            hasLast = true;
            transform.SetPositionAndRotation(position, rotation);
        }

        /// <param name="spin">Degrees of roll about the long axis (the spiral of a thrown ball).</param>
        /// <param name="lying">Dead on the turf: keep its compass direction but lie level, instead of
        /// pointing along its (mostly vertical) drop.</param>
        public void SetPosition(Vector3 position, float spin = 0f, bool lying = false)
        {
            Vector3 delta = position - lastPosition;
            if (lying)
                heading = Quaternion.Euler(0f, heading.eulerAngles.y, 0f);
            else if (hasLast && delta.sqrMagnitude > MinMoveForHeading * MinMoveForHeading)
                heading = Quaternion.LookRotation(delta);
            transform.SetPositionAndRotation(position, heading * Quaternion.Euler(0f, 0f, spin));
            lastPosition = position;
            hasLast = true;
        }

        /// <summary>A ball lying on the turf, its long axis across <paramref name="rollYaw"/> (the way
        /// it is rolling) and turned <paramref name="roll"/> degrees about that axis.</summary>
        public void SetRolling(Vector3 position, float rollYaw, float roll)
        {
            heading = Quaternion.Euler(0f, rollYaw + 90f, 0f);
            transform.SetPositionAndRotation(position, heading * Quaternion.Euler(0f, 0f, roll));
            lastPosition = position;
            hasLast = true;
        }

        /// <summary>Forget the previous position, e.g. after a jump to another frame or play.</summary>
        public void ResetHeading()
        {
            hasLast = false;
            heading = Quaternion.identity;
            transform.rotation = heading;
        }
    }
}
