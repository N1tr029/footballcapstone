using System.Collections.Generic;
using UnityEngine;

namespace Hindsight.Playback
{
    // One shared mesh with a launch velocity and delay for each fragment.
    // The object follows the original toe position, even as its parent runs on.
    internal sealed class CleatSpray
    {
        static Mesh mesh;
        static Material material;
        readonly MeshRenderer renderer;
        readonly MaterialPropertyBlock properties = new();

        static void Build()
        {
            const int count=48;
            var rng=new System.Random(461);
            float Range(float a,float b) => a+(float)rng.NextDouble()*(b-a);
            var points=new Vector3[3*count];
            var indices=new int[points.Length];
            var launches=new List<Vector4>(points.Length);
            var colors=new Color[points.Length];
            for(int i=0;i<count;i++)
            {
                bool grass=i%3!=0;
                int v=3*i;
                float w=Range(.003f,.009f), h=grass ? .018f : w*1.3f;
                var tint=grass ? new Color(.22f,.32f,.051f) : new Color(.081f,.046f,.018f);
                var speed=new Vector4(Range(-.8f,.8f),Range(.67f,2.34f),
                    Range(.64f,2.7f),Range(0,.036f));
                points[v]=new Vector3(-w,0,0);
                points[v+1]=new Vector3(w,-h*.45f,w);
                points[v+2]=new Vector3(w*.42f,h,0);
                for(int j=v;j<v+3;j++)
                {
                    indices[j]=j;
                    colors[j]=tint*Range(.6f,1.2f);
                    launches.Add(speed);
                }
            }
            mesh=new Mesh { name="Turf clippings",vertices=points,colors=colors,triangles=indices };
            mesh.SetUVs(0,launches);
            mesh.bounds=new Bounds(new Vector3(0,.16f,.6f),new Vector3(1,.6f,1.6f));
            mesh.UploadMeshData(true);
            material=new Material(Resources.Load<Shader>("Hindsight/Clippings"));
        }

        internal CleatSpray(Transform root)
        {
            if(!mesh) Build();
            var obj=new GameObject("Toe release");
            obj.transform.SetParent(root,false);
            obj.AddComponent<MeshFilter>().sharedMesh=mesh;
            renderer=obj.AddComponent<MeshRenderer>();
            renderer.sharedMaterial=material;
            renderer.shadowCastingMode=UnityEngine.Rendering.ShadowCastingMode.Off;
        }

        bool spraying;
        internal void SetVisible(bool show) => renderer.enabled = show && spraying;

        internal void Apply(AthleteMotion motion, bool onGround, bool visible)
        {
            spraying = onGround && motion.SprayAge>=0;
            SetVisible(visible);
            if(!spraying) return;
            var toe=motion.Launch.Toe;
            var v=motion.Launch.Backward;
            renderer.transform.SetPositionAndRotation(new Vector3(toe.X,toe.Y,toe.Z),
                Quaternion.LookRotation(new Vector3(v.X,0,v.Z)));
            properties.SetFloat("_Age",motion.SprayAge);
            renderer.SetPropertyBlock(properties);
        }
    }
}
