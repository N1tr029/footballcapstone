using System.IO;
using UnityEngine;

namespace Hindsight.Playback
{
    /// <summary>
    /// Visual for the football. Lives on BallModel.prefab. Points its long axis (+z) along
    /// its direction of travel while moving, and rolls about that axis by the given spin.
    /// </summary>
    public class BallView : MonoBehaviour
    {
        static Mesh mesh;
        static Material material;

        static void Load()
        {
            using var stream=new MemoryStream(Resources.Load<TextAsset>("Hindsight/Leather").bytes);
            using var r=new BinaryReader(stream);
            if(new string(r.ReadChars(4))!="HSB1") throw new InvalidDataException("Unknown football format");
            int count=r.ReadInt32(),faces=r.ReadInt32();
            var pos=new Vector3[count];
            var normals=new Vector3[count];
            var parts=new Vector2[count];
            var uv=new Vector2[count];
            var color=new Color32[count];
            var indices=new int[faces*3];
            for(int i=0;i<count;i++)
            {
                pos[i]=new Vector3(r.ReadSingle(),r.ReadSingle(),r.ReadSingle());
                normals[i]=new Vector3(r.ReadSingle(),r.ReadSingle(),r.ReadSingle());
                uv[i]=new Vector2(Mathf.Atan2(pos[i].x,pos[i].y)*.093f,pos[i].z);
                color[i]=new Color32(255,255,255,255);
            }
            for(int i=0;i<indices.Length;i+=3)
            {
                for(int j=0;j<3;j++) indices[i+j]=r.ReadUInt16();
                int panel=r.ReadByte();
                for(int j=0;j<3;j++) parts[indices[i+j]].x=panel==0 ? 10 : panel==1 ? 2 : 3;
            }
            mesh=new Mesh {name="Leather",vertices=pos,normals=normals,uv=uv,uv2=parts,
                colors32=color,triangles=indices};
            mesh.SetUVs(2,pos);
            mesh.UploadMeshData(true);
            material=new Material(Resources.Load<Shader>("Hindsight/Athlete"));
        }

        internal void UseLeather()
        {
            if (!mesh) Load();
            var model = transform.Find("Model");
            if (model) model.gameObject.SetActive(false);
            var leather = new GameObject("Four panel football");
            leather.transform.SetParent(transform,false);
            leather.AddComponent<MeshFilter>().sharedMesh = mesh;
            var surface = leather.AddComponent<MeshRenderer>();
            surface.sharedMaterial = material;
            surface.enabled = visible;
            renderers = new Renderer[] { surface };
        }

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
