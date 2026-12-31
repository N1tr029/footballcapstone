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
        enum Finish { Orange, Navy, Metal, White, Mint }
        static readonly Color32[] Palette =
        {
            new(255, 86, 18, 255), new(15, 34, 57, 255), new(126, 146, 159, 255),
            new(225, 235, 239, 255), new(86, 215, 184, 255)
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
