using Hindsight.Data;
using TMPro;
using UnityEngine;

namespace Hindsight.Playback
{
    /// <summary>
    /// Visual for one player. Lives on the Player prefab; swap the prefab's meshes for nicer
    /// models and keep this component. The root's forward (+z) is the player's facing.
    /// </summary>
    public class PlayerView : MonoBehaviour
    {
        static readonly int BaseColor = Shader.PropertyToID("_BaseColor");

        [Tooltip("Renderers tinted with the jersey color.")]
        [SerializeField] Renderer[] jerseyRenderers;
        [Tooltip("Renderers tinted with the number/trim color (e.g. the facing marker).")]
        [SerializeField] Renderer[] trimRenderers;
        [SerializeField] TMP_Text numberLabel;

        MaterialPropertyBlock block;
        AthleteSkin skin;
        AthleteMotion motion;
        internal AthleteMotion Motion => motion;

        public void Prepare(PlayTimeline timeline,int index)
        {
            motion=AthleteTrack.Build(timeline,index);
            skin ??= new AthleteSkin(transform);
            skin.Dress(TeamColors.For(Info.club,Info.club==timeline.Play.homeTeam),
                Info.jerseyNumber,AthleteTrack.IsLine(Info.position));
            if (jerseyRenderers!=null) foreach (var r in jerseyRenderers) if (r) r.enabled=false;
            if (trimRenderers!=null) foreach (var r in trimRenderers) if (r) r.enabled=false;
            if (numberLabel) numberLabel.rectTransform.anchoredPosition=new Vector2(0,2.25f);
        }

        static Vector3 Position(System.Numerics.Vector3 v) => new Vector3(v.X,v.Y,v.Z);
        internal Vector3 Pocket => skin.ToField(Position(motion.Pocket));
        internal Quaternion BallRotation => Quaternion.LookRotation(
            skin.ToField(Position(motion.BallAxis))-transform.position,Vector3.up);

        public Vector3? Eye => skin?.Eye;
        public PlayerInfo Info { get; private set; }

        public void Setup(PlayerInfo info, TeamColors.Kit kit)
        {
            Info = info;
            name = $"{info.club} #{info.jerseyNumber} {info.name}";
            Tint(jerseyRenderers, kit.Jersey);
            Tint(trimRenderers, kit.Number);
            if (numberLabel != null)
            {
                numberLabel.text = info.jerseyNumber.ToString();
                numberLabel.color = kit.Number;
            }
        }

        /// <param name="position">Unity world position.</param>
        /// <param name="yaw">Degrees about +Y; same convention as the data's o/dir.</param>
        public void SetPose(Vector3 position, float yaw, float frame=0)
        {
            motion?.Solve(frame);
            Display(position,yaw);
        }

        internal void Display(Vector3 position,float yaw)
        {
            transform.SetPositionAndRotation(position, Quaternion.Euler(0f, yaw, 0f));
            if (motion!=null) skin.Apply(motion);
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
