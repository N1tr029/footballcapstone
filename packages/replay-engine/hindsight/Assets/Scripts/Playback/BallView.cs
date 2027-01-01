using System.IO;
using UnityEngine;

namespace Hindsight.Playback
{
    // The root remains at the measured coordinates for analysis and camera
    // tracking. Only the leather mesh follows the estimated grip.
    public class BallView : MonoBehaviour
    {
        Transform leather;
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

        void CreateLeather()
        {
            if(!mesh) Load();
            var original=GetComponentInChildren<MeshFilter>();
            if(original) original.GetComponent<MeshRenderer>().enabled=false;
            leather=new GameObject("Four panel football").transform;
            leather.SetParent(transform,false);
            leather.gameObject.AddComponent<MeshFilter>().sharedMesh=mesh;
            leather.gameObject.AddComponent<MeshRenderer>().sharedMaterial=material;
        }

        internal void Place(Vector3 position,Vector3 tangent,float seconds,bool flight,
                            System.Collections.Generic.IReadOnlyList<PlayerView> players)
        {
            if (!leather) CreateLeather();
            transform.position=position;
            var orientation=tangent.sqrMagnitude>.00001f ? Quaternion.LookRotation(tangent) : Quaternion.identity;
            if(flight) orientation*=Quaternion.AngleAxis(seconds*2160f,Vector3.forward);
            float total=0;
            Vector3 grip=Vector3.zero;
            foreach(var player in players)
            {
                float w=player.Motion.Grip;
                if(w<=0) continue;
                grip+=player.Pocket*w;
                orientation=Quaternion.Slerp(orientation,player.BallRotation,w);
                total+=w;
            }
            if(total>0) position=Vector3.Lerp(position,grip/total,total);
            leather.SetPositionAndRotation(position,orientation);
        }
    }
}
