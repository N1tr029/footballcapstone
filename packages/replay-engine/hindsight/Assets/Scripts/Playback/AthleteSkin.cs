using System.IO;
using UnityEngine;

namespace Hindsight.Playback
{
    // One mesh, one material and one draw per player. The equipment follows
    // the same skin as the body. Bind pivots are authored in tools/build_athlete.py.
    internal sealed class AthleteSkin
    {
        static Mesh mesh, shadowQuad;
        static Material material, shade;
        static Vector3[] pivots;
        readonly Transform[] bones;
        readonly MeshRenderer shadow;
        readonly MaterialPropertyBlock soles = new();
        CleatSpray spray;
        public Vector3 ToField(Vector3 point) => renderer.transform.TransformPoint(point);
        public Vector3 Eye => bones[2].TransformPoint(0,.154f,.11f);
        readonly SkinnedMeshRenderer renderer;
        readonly MaterialPropertyBlock kit = new();

#if UNITY_STANDALONE_WIN && !UNITY_EDITOR
        // The mesh and material are independent of individual recordings.
        // Build once while the local runtime is connecting to the library.
        internal static void Prime() { if (!mesh) Load(); }
#endif

        static void Load()
        {
            if (!TryLocalPair())
                LoadPair(Resources.Load<TextAsset>("Hindsight/Varsity").bytes,
                         Resources.Load<TextAsset>("Hindsight/Folds").bytes);
            // Keep local contact visible beyond shadow distance and when using
            // the unlit fallback on a low quality setting.
            shadowQuad = new Mesh {
                name="Ground contact",
                vertices=new[] { new Vector3(-1,.019f,-1.15f), new Vector3(-1,.019f,1.15f),
                    new Vector3(1,.019f,1.15f), new Vector3(1,.019f,-1.15f) },
                triangles=new[] {0,1,2,0,2,3}
            };
            shade = new Material(Resources.Load<Shader>("Hindsight/Footprint"));
            material = new Material(Resources.Load<Shader>("Hindsight/Athlete"));
            material.SetTexture("_Bowl",Resources.Load<Texture2D>("Hindsight/Afternoon"));
            material.SetTexture("_Digits",Resources.Load<Texture2D>("Hindsight/Digits"));
        }

        // Opt in at process launch only. Never mix a local mesh with packaged
        // folds, or accept a path from an uploaded film or a replay.
        static bool TryLocalPair()
        {
            var args = System.Environment.GetCommandLineArgs();
            int i = System.Array.IndexOf(args,"-hindsightAthlete");
            if (i < 0) return false;
            try
            {
                string folder = i+1 < args.Length ? args[i+1] : "";
                if (!Path.IsPathFullyQualified(folder) || folder.Replace('\\','/').StartsWith("//"))
                    throw new InvalidDataException("Expected an absolute local directory");
                byte[] Read(string name)
                {
                    using var input = File.OpenRead(Path.Combine(folder,name+".bytes"));
                    if (input.Length < 16 || input.Length > 5*1024*1024)
                        throw new InvalidDataException("Invalid athlete asset size");
                    using var reader = new BinaryReader(input);
                    return reader.ReadBytes((int)input.Length);
                }
                LoadPair(Read("Varsity"),Read("Folds"));
                Debug.Log("[Athlete] Loaded local Varsity and Folds");
                return true;
            }
            catch (System.Exception e) when (e is IOException or InvalidDataException or
                System.UnauthorizedAccessException or System.ArgumentException or System.NotSupportedException)
            {
                Debug.LogWarning("[Athlete] Using packaged athlete. "+e.Message);
                return false;
            }
        }

        static Vector3 ReadPoint(BinaryReader reader)
        {
            Vector3 value = new(reader.ReadSingle(),reader.ReadSingle(),reader.ReadSingle());
            if (!(value.sqrMagnitude < 64f)) throw new InvalidDataException("Invalid athlete vector");
            return value;
        }

        static void LoadPair(byte[] body,byte[] folds)
        {
            using var stream = new MemoryStream(body);
            using var r = new BinaryReader(stream);
            if (new string(r.ReadChars(4)) != "HSA2") throw new InvalidDataException("Unknown athlete format");
            int count = r.ReadInt32(), vertices = r.ReadInt32(), faces = r.ReadInt32();
            if (count != 21 || vertices < 3 || vertices > 65535 || faces < 1 ||
                16L+12L*count+34L*vertices+7L*faces != body.Length)
                throw new InvalidDataException("Invalid athlete geometry");
            var joints = new Vector3[count];
            var bind = new Matrix4x4[count];
            for (int i=0; i<count; i++)
            {
                joints[i] = ReadPoint(r);
                bind[i] = Matrix4x4.Translate(-joints[i]);
            }
            var positions = new Vector3[vertices];
            var normals = new Vector3[vertices];
            var weights = new BoneWeight[vertices];
            var uv = new Vector2[vertices];
            var palette = new Vector2[vertices];
            var cavity = new Color32[vertices];
            for (int i=0; i<vertices; i++)
            {
                positions[i] = ReadPoint(r);
                normals[i] = ReadPoint(r);
                int a = r.ReadByte(), b = r.ReadByte();
                float t = r.ReadSingle();
                float ao = r.ReadSingle();
                if (a>=count || b>=count || !(t>=0 && t<=1 && ao>=0 && ao<=1))
                    throw new InvalidDataException("Invalid athlete weights");
                cavity[i] = new Color32((byte)(255*ao),255,255,255);
                if (t>.5f) { (a,b)=(b,a); t=1-t; }
                weights[i] = new BoneWeight {boneIndex0=a, boneIndex1=b, weight0=1-t, weight1=t};
                // Front and back lettering must both read left-to-right.
                var p = positions[i];
                uv[i] = new Vector2(-Mathf.Sign(p.z)*p.x,p.y);
                // Project the entire sleeve. Changing projection halfway
                // across a triangle adds a second thin stroke of jersey ink.
                bool sleeve=a==6 || a==12 || a==16 || a==19;
                bool torso=(a==0 || a==1) && Mathf.Abs(p.z)>.078f;
                if(sleeve) uv[i]=new Vector2(Mathf.Sign(p.x)*p.z*(.292f/.154f),
                    1.295f+(p.y-1.506f)*(.253f/.123f));
                palette[i] = new Vector2(0, (sleeve && Mathf.Abs(p.x)>.33f) || torso ? 1:0);
            }
            var indices = new int[faces*3];
            for (int i=0; i<indices.Length; i+=3)
            {
                for (int j=0;j<3;j++)
                    if ((indices[i+j] = r.ReadUInt16()) >= vertices)
                        throw new InvalidDataException("Invalid athlete triangle");
                byte tag = r.ReadByte();
                for (int j=0;j<3;j++) palette[indices[i+j]].x = tag;
            }
            var candidate = new Mesh { name="Varsity", vertices=positions, normals=normals, uv=uv,
                uv2=palette, colors32=cavity, boneWeights=weights, bindposes=bind, triangles=indices };
            try
            {
                candidate.SetUVs(2,positions);
                AddFolds(candidate,vertices,folds);
                candidate.UploadMeshData(true);
            }
            catch
            {
                Object.Destroy(candidate);
                throw;
            }
            pivots = joints;
            mesh = candidate;
        }

        static void AddFolds(Mesh target,int count,byte[] folds)
        {
            using var stream=new MemoryStream(folds);
            using var reader=new BinaryReader(stream);
            if(new string(reader.ReadChars(4))!="HSF1") throw new InvalidDataException("Unknown jersey format");
            int first=reader.ReadInt32(),length=reader.ReadInt32(),shapes=reader.ReadInt32();
            if(first<0 || length<=0 || first>count-length || shapes!=3 || folds.Length!=16L+72L*length)
                throw new InvalidDataException("Jersey does not match player mesh");
            var delta=new Vector3[count];
            var normals=new Vector3[count];
            foreach(string name in new[]{"Gather left","Gather right","Compress"})
            {
                for(int i=first;i<first+length;i++)
                {
                    delta[i]=ReadPoint(reader);
                    normals[i]=ReadPoint(reader);
                }
                target.AddBlendShapeFrame(name,100,delta,normals,null);
            }
        }

        public AthleteSkin(Transform root)
        {
            if (!mesh) Load();
            var model = new GameObject("Varsity");
            model.transform.SetParent(root,false);
            var ground = new GameObject("Contact");
            ground.transform.SetParent(model.transform,false);
            ground.AddComponent<MeshFilter>().sharedMesh=shadowQuad;
            shadow=ground.AddComponent<MeshRenderer>();
            shadow.sharedMaterial=shade;
            renderer = model.AddComponent<SkinnedMeshRenderer>();
            bones = new Transform[pivots.Length];
            string[] names = {"Pelvis","Torso","Helmet","Left thigh","Left shin","Left boot",
                "Left upper arm","Left forearm","Left glove","Right thigh","Right shin",
                "Right boot","Right upper arm","Right forearm","Right glove",
                "Left kneecap","Left pad","Left elbow","Right kneecap","Right pad","Right elbow"};
            for (int i=0; i<bones.Length; i++)
            {
                bones[i] = new GameObject(names[i]).transform;
                bones[i].SetParent(model.transform,false);
                bones[i].localPosition = pivots[i];
            }
            renderer.rootBone = model.transform;
            renderer.bones = bones;
            renderer.sharedMesh = mesh;
            renderer.sharedMaterial = material;
            renderer.localBounds = new Bounds(Vector3.up,Vector3.one*3.2f);
        }

        public void Dress(TeamColors.Kit colors, int number, Vector3 build)
        {
            kit.SetColor("_Jersey",colors.Jersey);
            kit.SetColor("_Trim",colors.Trim);
            kit.SetColor("_Ink",colors.Number);
            kit.SetColor("_Helmet",colors.Helmet);
            kit.SetColor("_Pants",colors.Pants);
            kit.SetFloat("_Number",number);
            renderer.SetPropertyBlock(kit);
            renderer.transform.localScale = build;
        }

        void Bend(int index,int parent,int child,float blend)
        {
            bones[index].SetLocalPositionAndRotation(bones[child].localPosition,
                Quaternion.Slerp(bones[parent].localRotation,bones[child].localRotation,blend));
        }

        public void SetVisible(bool show)
        {
            renderer.enabled = show;
            shadow.enabled = show;
            spray?.SetVisible(show);
        }

        public void Apply(AthleteMotion motion, bool onGround)
        {
            for (int i=0;i<motion.Pose.Length;i++)
            {
                var p = motion.Pose[i].Point;
                var q = motion.Pose[i].Rotation;
                bones[i].SetLocalPositionAndRotation(new Vector3(p.X,p.Y,p.Z),new Quaternion(q.X,q.Y,q.Z,q.W));
            }
            for(int side=0;side<2;side++)
            {
                int baseIndex=3+6*side, helper=15+3*side;
                Bend(helper,baseIndex,baseIndex+1,.5f);
                Bend(helper+1,1,baseIndex+3,.35f);
                Bend(helper+2,baseIndex+3,baseIndex+4,.5f);
            }
            var front=Quaternion.Inverse(bones[0].localRotation)*bones[1].localRotation*Vector3.forward;
            float twist=Mathf.Clamp(front.x*2.3f,-1,1);
            renderer.SetBlendShapeWeight(0,100*Mathf.Max(0,-twist));
            renderer.SetBlendShapeWeight(1,100*Mathf.Max(0,twist));
            renderer.SetBlendShapeWeight(2,100*Mathf.Clamp01(-front.y*1.45f));
            soles.SetVector("_LeftSole",bones[5].localPosition);
            soles.SetVector("_RightSole",bones[11].localPosition);
            shadow.SetPropertyBlock(soles);
            shadow.enabled = renderer.enabled && onGround;
            if(onGround && motion.SprayAge>=0) spray ??= new CleatSpray(renderer.transform.parent);
            spray?.Apply(motion, onGround, renderer.enabled);
        }
    }
}
