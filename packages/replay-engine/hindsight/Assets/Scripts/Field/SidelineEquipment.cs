using System.Collections.Generic;
using UnityEngine;

namespace Hindsight.Field
{
    /// <summary>
    /// Equipment is batched by material. The chain markers inherit the virtual
    /// lines' position and visibility, including on mirrored or unmarked clips.
    /// </summary>
    sealed class SidelineEquipment
    {
        enum Finish { Orange, Navy, Metal, White, Mint, Brown, Tan }
        enum Pose { Watching, Calling, Chart, Sitting, Camera }
        static readonly Color32[] Palette =
        {
            new(255, 86, 18, 255), new(15, 34, 57, 255), new(126, 146, 159, 255),
            new(225, 235, 239, 255), new(86, 215, 184, 255),
            new(130, 79, 53, 255), new(205, 148, 109, 255)
        };

        readonly Material[] material = new Material[Palette.Length];
        readonly List<int>[] triangles = new List<int>[Palette.Length];
        readonly List<Vector3> vertices = new();

        public SidelineEquipment(Material source)
        {
            for (int i = 0; i < Palette.Length; i++)
            {
                material[i] = new Material(source)
                {
                    name = "Sideline " + (Finish)i, color = Palette[i], mainTexture = null
                };
                if (material[i].HasProperty("_EmissionColor"))
                    material[i].SetColor("_EmissionColor", Color.black);
                triangles[i] = new List<int>();
            }
        }

        public void Build(Transform field, Transform scrimmage, Transform gain,
            List<Mesh> geometry, List<Material> materials)
        {
            materials.AddRange(material);
            const float width = FieldBuilder.Width;
            var random = new System.Random(2185);
            foreach (int side in new[] { -1, 1 })
            {
                float edge = side == 1 ? width : 0f;
                foreach (float x in new[] { 0f, 10f, 110f, 120f })
                    Box(Finish.Orange, x, .25f, edge + side * .1f, .125f, .5f, .125f);
                for (int i = 0; i < 6; i++)
                {
                    float x = 35f + 10f * i;
                    float z = edge + side * 6.6f;
                    // Aluminum bench and padded back with a narrow contrast stripe.
                    Box(Finish.Metal, x, .49f, z, 6.4f, .09f, .6f);
                    Box(Finish.Navy, x, .87f, z + .3f * side, 6.4f, .56f, .14f);
                    Box(Finish.Mint, x, 1.17f, z + .3f * side, 6.4f, .045f, .15f);
                    for (int j = -1; j <= 1; j++)
                        Box(Finish.Metal, x + j * 2.6f, .22f, z, .14f, .52f, .5f);
                    // Insulated drink chest beside each bench.
                    Box(Finish.Orange, x + 4.1f, .33f, z, .86f, .68f, .6f);
                    Box(Finish.White, x + 4.1f, .71f, z, .89f, .1f, .62f);
                    Box(Finish.White, x + 4.1f, .43f, z - side * .31f, .24f, .06f, .04f);

                    // Loose pairs beside the benches. All positions are outside
                    // the two-yard restricted area, independent of replay data.
                    float cluster = x + random.Next(-18, 17) * .1f;
                    float angle = (60f - x) * .72f;
                    Staff(cluster, 3.1f + random.Next(9) * .1f, angle + random.Next(-9, 10),
                        i % 3 == 1 ? Pose.Calling : Pose.Watching);
                    Staff(cluster + 1.23f, 4.12f + random.Next(7) * .1f, angle - random.Next(9, 30),
                        i % 2 == 0 ? Pose.Chart : Pose.Watching);
                    if (i % 3 != 0)
                        Staff(x - 1.54f, 6.46f, 0, Pose.Sitting);
                    if (i % 3 == 2)
                        Staff(x + .63f, 6.46f, 0, Pose.Sitting);
                }
                Staff(17.4f, 3.45f, 37, Pose.Camera);
                Staff(28.7f, 3.1f, 21, Pose.Camera);
                Staff(91.6f, 3.72f, -32, Pose.Camera);
                Staff(104.3f, 3.36f, -46, Pose.Camera);

                void Staff(float x, float depth, float yaw, Pose pose)
                {
                    // Keep feet planted on the same plane on both sidelines.
                    float scale = pose == Pose.Sitting ? 1f : random.Next(94, 106) * .01f;
                    var facing = Quaternion.Euler(0, (side > 0 ? 180 : 0) - side * yaw, 0);
                    var shirt = pose == Pose.Camera ? Finish.Metal :
                        random.Next(5) == 0 ? Finish.White : side > 0 ? Finish.Navy : Finish.Metal;
                    Crew(new Vector3(x, -.018f, edge + depth * side), facing, scale, pose,
                         shirt, random.Next(2) == 0 ? Finish.Brown : Finish.Tan, random.Next(2)*2-1);
                }
            }
            Bake("Team benches and pylons", field, geometry);
            Pole(-1.2f, false);
            Pole(width + 1.2f, false);
            Bake("Scrimmage poles", scrimmage, geometry);
            Pole(-1.2f, true);
            Pole(width + 1.2f, true);
            Bake("Line to gain poles", gain, geometry);
        }

        // Anatomical segments are generated once into the equipment mesh.
        // None of the sideline figures have a transform, collider or player ID.
        void Crew(Vector3 origin, Quaternion facing, float scale, Pose pose,
                  Finish shirt, Finish skin, int weightSide)
        {
            int first = vertices.Count;
            bool seated = pose == Pose.Sitting;
            bool camera = pose == Pose.Camera;
            bool coach = pose == Pose.Calling || pose == Pose.Chart;
            var pants = shirt == Finish.Metal ? Finish.Navy : Finish.Metal;
            float shift = seated || camera ? 0 : weightSide * .043f;
            var hip = new Vector3(shift, seated ? .655f : camera ? .595f : 1f, 0);
            var chest = hip + new Vector3(-shift * .42f, .568f, seated ? .159f : camera ? .098f : .035f);
            var head = chest + new Vector3(0, .202f, seated || pose == Pose.Chart ? .114f : .055f);
            Vector3 up = Vector3.up, front = Vector3.forward, across = Vector3.right;

            // A fitted waist under a looser short-sleeve top and raised collar.
            Form(pants, hip - .038f*up, hip + .095f*up, .158f, .189f, .72f);
            Form(shirt, hip + .051f*up, chest + .012f*up, .19f, .239f, .64f, 10);
            Form(skin, chest, head - .028f*up, .081f, .075f, .91f);
            Form(shirt, chest - .012f*up, chest + .055f*up, .126f, .102f, .9f);
            Form(skin, head - .11f*up, head + .098f*up, .074f, .096f, 1.16f, 9);
            Form(skin, head + front*.096f, head + front*.121f - up*.029f, .012f, .018f);
            var hat = camera ? Finish.Navy : shirt;
            Form(hat, head + .043f*up, head + .139f*up - front*.016f, .107f, .083f, 1.17f, 10);
            Form(hat, head + .051f*up + front*.077f, head + .029f*up + front*.202f, .089f, .071f, .10f);

            for (int side = -1; side <= 1; side += 2)
            {
                var outwards = side * across;
                var thigh = hip + outwards*.095f;
                var ankle = new Vector3(.212f*side, .10f, .122f*side*weightSide);
                var knee = Vector3.Lerp(thigh, ankle, .5f) + .067f*front;
                if (seated || (camera && side < 0))
                {
                    knee = thigh + outwards*.092f + .458f*front - .07f*up;
                    ankle = new Vector3(knee.x,.091f,knee.z + side*.053f);
                }
                else if (camera)
                {
                    knee = new Vector3(.155f,.107f,.037f);
                    ankle = new Vector3(.194f,.144f,-.411f);
                }
                var toe = ankle + .185f*front + .04f*outwards;
                toe.y = .054f;
                if (camera && side > 0) toe.z = ankle.z - .134f;
                Form(pants, thigh + .055f*up, knee, .117f, .084f);
                Form(pants, knee, ankle, .082f, .063f);
                Form(Finish.Navy, ankle - front*.051f - up*.014f, toe, .079f, .068f, .74f);
                Form(Finish.White, new Vector3(ankle.x,.025f,ankle.z-.055f),
                     new Vector3(toe.x,.025f,toe.z), .081f, .071f, .20f);

                var shoulder = chest + outwards*.201f;
                var elbow = shoulder + outwards*.077f - up*.323f;
                var hand = elbow - up*.273f + front*.11f;
                if (camera)
                {
                    elbow = shoulder + new Vector3(side*.015f,-.186f,.212f);
                    hand = head + new Vector3(side*.073f,side > 0 ? -.033f : -.079f,side > 0 ? .189f : .405f);
                }
                else if (seated)
                {
                    elbow = knee + .175f*up - front*.167f;
                    hand = knee + .129f*up - outwards*.11f + front*.111f;
                }
                else if (pose == Pose.Chart)
                {
                    elbow += front*.082f;
                    hand = chest + new Vector3(side*.119f,-.154f,.289f);
                }
                else if (pose == Pose.Calling && side > 0)
                {
                    elbow = shoulder + new Vector3(.102f,-.219f,.184f);
                    hand = head + across*.134f;
                }
                else if (side == weightSide)
                {
                    elbow += outwards*.109f - front*.068f;
                    hand = hip + outwards*.209f + up*.107f + front*.067f;
                }
                var cuff = Vector3.Lerp(shoulder,elbow,.61f);
                Form(shirt, shoulder, cuff, .092f, .078f);
                Form(skin, cuff, elbow, .069f, .054f);
                Form(skin, elbow, hand, .059f, .036f);
                var reach = (hand-elbow).normalized;
                Form(skin, hand - reach*.012f, hand + reach*.078f, .047f, .039f, .79f);
                if (coach)
                    Form(Finish.Navy, head + outwards*.093f, head + outwards*.131f, .057f, .049f);
            }
            if (coach)
            {
                var mic = head + new Vector3(.115f,0,.019f);
                Form(Finish.Navy, mic, head + new Vector3(.049f,-.058f,.15f), .009f,.011f);
                if (pose == Pose.Chart)
                {
                    var card = chest + new Vector3(0,-.121f,.32f);
                    Box(Finish.White,card.x,card.y,card.z,.236f,.282f,.012f);
                    Box(Finish.Navy,card.x,card.y+.119f,card.z+.009f,.145f,.021f,.01f);
                }
            }
            if (camera)
            {
                var body = head + new Vector3(0,.015f,.187f);
                Box(Finish.Navy,body.x,body.y,body.z,.194f,.142f,.104f);
                Form(Finish.White, body, body+front*.41f, .061f,.098f,1,10);
                Form(Finish.Navy, body+front*.19f, body+front*.249f,.091f,.091f,1,10);
                Form(Finish.Navy, body+front*.39f, body+front*.497f,.105f,.11f,1,10);
                var mount = body+front*.258f;
                Form(Finish.Navy,mount,new Vector3(mount.x,.014f,mount.z),.017f,.012f);
            }
            for (int i=first; i<vertices.Count; i++)
                vertices[i] = origin + facing*(vertices[i]*scale);
        }

        // Tapered sections with rounded ends. The axes follow the pose
        // so seated legs, bent elbows and cylindrical lenses have real depth.
        void Form(Finish finish, Vector3 a, Vector3 b, float ra, float rb, float depth=1f, int steps=7)
        {
            Vector3 axis = (b-a).normalized;
            Vector3 right = Mathf.Abs(axis.x)<.9f ? Vector3.right : Vector3.forward;
            Vector3 forward = Vector3.Cross(right,axis).normalized;
            right = Vector3.Cross(axis,forward);
            var indices = triangles[(int)finish];
            int start = vertices.Count;
            float cap = Mathf.Min((b-a).magnitude*.24f, Mathf.Min(ra,rb)*.52f);
            for (int j=0;j<steps;j++)
            {
                float angle = j * (2*Mathf.PI / steps);
                Vector3 rim = right*Mathf.Cos(angle)+forward*(Mathf.Sin(angle)*depth);
                vertices.Add(a + rim*(ra*.72f) - axis*cap);
                vertices.Add(a + rim*ra);
                vertices.Add(Vector3.Lerp(a,b,.43f) + rim*((ra+rb)*.535f));
                vertices.Add(b + rim*rb);
                vertices.Add(b + rim*(rb*.67f) + axis*cap);
                int u = start + 5*j, v = start + 5*((j+1)%steps);
                for(int n=0;n<4;n++)
                {
                    indices.Add(u+n); indices.Add(u+n+1); indices.Add(v+n);
                    indices.Add(v+n); indices.Add(u+n+1); indices.Add(v+n+1);
                }
                if(j>0 && j<steps-1)
                {
                    indices.Add(start); indices.Add(u); indices.Add(v);
                    indices.Add(start+4); indices.Add(v+4); indices.Add(u+4);
                }
            }
        }

        void Pole(float z, bool target)
        {
            Box(Finish.Navy, 0f, .04f, z, .44f, .1f, .38f);
            Box(Finish.Orange, 0f, 1.05f, z, .1f, 2f, .1f);
            Box(Finish.Navy, 0f, 1.25f, z, .105f, .5f, .105f);
            Box(Finish.Orange, 0f, 2.08f, z, .45f, .55f, .1f);
            Box(Finish.Navy, 0f, 2.08f, z, .34f, .44f, .12f);
            if (target) Box(Finish.Orange, 0f, 2.08f, z, .19f, .2f, .14f);
        }

        void Box(Finish finish, float x, float y, float z, float width, float height, float depth)
        {
            var center = new Vector3(x, y, z);
            var right = Vector3.right * (width * .5f);
            var up = Vector3.up * (height * .5f);
            var forward = Vector3.forward * (depth * .5f);
            Face(center + forward, right, up);
            Face(center - forward, up, right);
            Face(center + right, up, forward);
            Face(center - right, forward, up);
            Face(center + up, forward, right);
            Face(center - up, right, forward);

            void Face(Vector3 c, Vector3 a, Vector3 b)
            {
                int start = vertices.Count;
                vertices.Add(c - a - b);
                vertices.Add(c + a - b);
                vertices.Add(c + a + b);
                vertices.Add(c - a + b);
                var indices = triangles[(int)finish];
                indices.Add(start); indices.Add(start + 1); indices.Add(start + 2);
                indices.Add(start); indices.Add(start + 2); indices.Add(start + 3);
            }
        }

        void Bake(string label, Transform parent, List<Mesh> geometry)
        {
            var mesh = new Mesh { name = label };
            geometry.Add(mesh);
            if (vertices.Count > 65534) mesh.indexFormat = UnityEngine.Rendering.IndexFormat.UInt32;
            mesh.SetVertices(vertices);
            var used = new List<Material>();
            for (int i = 0; i < triangles.Length; i++)
                if (triangles[i].Count != 0) used.Add(material[i]);
            mesh.subMeshCount = used.Count;
            int subMesh = 0;
            foreach (var indices in triangles)
            {
                if (indices.Count == 0) continue;
                mesh.SetTriangles(indices, subMesh++);
                indices.Clear();
            }
            vertices.Clear();
            mesh.RecalculateNormals();
            mesh.UploadMeshData(true);
            var go = new GameObject(label);
            go.transform.SetParent(parent, false);
            go.AddComponent<MeshFilter>().sharedMesh = mesh;
            go.AddComponent<MeshRenderer>().sharedMaterials = used.ToArray();
        }
    }
}
