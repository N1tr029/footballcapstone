using System.Collections.Generic;
using UnityEngine;
using UnityEngine.Rendering;

namespace Hindsight.Field
{
    /// <summary>
    /// Static spectators for the two seating decks of FootballStadium/Stadium.obj.
    /// One opaque, cullable mesh per straight or corner. No per-seat objects,
    /// transparent cards, animation updates, or extra shadow casters.
    /// </summary>
    sealed class StandCrowd
    {
        // Colors 0–11 are clothing, 12–15 skin, 16–18 hair and the fascia.
        static readonly Color32[] Colors =
        {
            new(26, 42, 65, 255), new(40, 74, 125, 255), new(51, 84, 139, 255), new(24, 53, 86, 255),
            new(45, 107, 118, 255), new(37, 117, 156, 255), new(174, 177, 173, 255), new(217, 221, 207, 255),
            new(171, 50, 55, 255), new(212, 150, 50, 255), new(76, 83, 83, 255), new(102, 115, 127, 255),
            new(110, 70, 48, 255), new(165, 106, 77, 255), new(202, 150, 111, 255), new(228, 178, 144, 255),
            new(35, 32, 35, 255), new(13, 31, 50, 255), new(119, 236, 202, 255),
            new(29, 73, 96, 255), new(222, 241, 246, 255)
        };

        readonly List<Vector3> vertices = new(180000);
        readonly List<int>[] faces = new List<int>[Colors.Length];
        readonly System.Random random = new(1021);
        readonly List<Mesh> sectors = new();
        readonly Material[] colors = new Material[Colors.Length];

        public void Build(Transform parent, Material source)
        {
            // Shared opaque colors avoid subpixel UV sampling artifacts in the
            // stands, and keep the whole section eligible for the SRP batcher.
            for (int i = 0; i < Colors.Length; i++)
            {
                colors[i] = new Material(source.shader) { name = "Stand color " + i, color = Colors[i] };
                colors[i].SetFloat("_Smoothness", .04f);
                faces[i] = new List<int>();
            }

            // The model uses a rounded rectangle with radii increasing by .88 yd
            // per row. Each row rises a little more than the previous one.
            for (int section = 0; section < 8; section++)
            {
                for (int deck = 0; deck < 2; deck++)
                {
                    int rows = deck == 0 ? 24 : 20;
                    float rise = deck == 0 ? .33f : .528f;
                    float increment = deck == 0 ? .009f : .0085556f;
                    float radius = deck == 0 ? 10.4f : 33.5f;
                    float baseY = deck == 0 ? 1.54f : 18.227f;
                    int spans = section % 2 == 0 ? 1 : 8;
                    for (int span = 0; span < spans; span++)
                    {
                        Vector3 a = Point(section, span, radius - .27f, baseY);
                        Vector3 b = Point(section, span + 1, radius - .27f, baseY);
                        Band(a, b, 1.18f, 17);
                        Band(a, b, .1f, 18);
                        if (deck == 1)
                            Ribbon(Point(section, span, radius-1.6f,baseY-.55f),
                                   Point(section, span+1, radius-1.6f,baseY-.55f));
                        for (int row = 0; row < rows; row++)
                        {
                            float y = baseY + row * rise + row * (row - 1) * increment * .5f;
                            float r = radius + row * .88f + .39f;
                            SeatRow(Point(section, span, r, y), Point(section, span + 1, r, y), row);
                        }
                    }
                }
                Bake(parent, section);
            }
            // CPU staging data is only needed while building the sections.
            vertices.Capacity = 0;
            foreach (var indices in faces) indices.Capacity = 0;
        }

        static Vector3 Point(int section, int span, float radius, float y)
        {
            int corner = section / 2;
            float angle = corner * 90f;
            if (section % 2 != 0) angle += span * 11.25f;
            else if (span == 0) corner = (corner + 3) % 4;
            float x = corner == 0 || corner == 3 ? FieldBuilder.Length : 0f;
            float z = FieldBuilder.Width * .5f + (corner < 2 ? 38f : -38f);
            return new Vector3(x + Mathf.Cos(angle * Mathf.Deg2Rad) * radius, y,
                               z + Mathf.Sin(angle * Mathf.Deg2Rad) * radius);
        }

        void SeatRow(Vector3 a, Vector3 b, int row)
        {
            Vector3 along = (b - a).normalized;
            Vector3 front = Vector3.Cross(along, Vector3.up);
            int count = Mathf.RoundToInt((b - a).magnitude / .55f);
            for (int i = 0; i < count; i++)
            {
                if ((count > 24 && i % 31 < 2) || random.Next(100) < 5) continue;
                float t = (i + .32f + .36f * (row % 2) + random.Next(-9, 10) * .01f) / count;
                var center = Vector3.Lerp(a, b, t) + front * (random.Next(-11, 12) * .01f);
                float shoulder = .96f + random.Next(-14, 14) * .01f;
                if (random.Next(100) < 8) shoulder += .34f;
                float width = .266f + random.Next(-3, 4) * .01f;
                int shirt = random.Next(12);
                int skin = 12 + random.Next(4);
                Vector3 top = center + Vector3.up * shoulder;
                Vector3 right = along * width;
                // Sloped shoulders and a forward chest give a readable silhouette
                // in oblique corner shots. Lower bodies disappear into the rows.
                int v = vertices.Count;
                vertices.Add(center - right * .76f);
                vertices.Add(center + right * .76f);
                vertices.Add(top - right - Vector3.up * .14f);
                vertices.Add(top + right - Vector3.up * .14f);
                vertices.Add(top - right * .6f);
                vertices.Add(top + right * .6f);
                vertices.Add(top + front * .16f - Vector3.up * .25f);
                Triangle(shirt, v, 0, 2, 6);
                Triangle(shirt, v, 2, 4, 6);
                Triangle(shirt, v, 4, 5, 6);
                Triangle(shirt, v, 5, 3, 6);
                Triangle(shirt, v, 3, 1, 6);
                Triangle(shirt, v, 1, 0, 6);
                Vector3 head = top + front * .06f + Vector3.up * .12f + along * (random.Next(-5, 6) * .01f);
                vertices.Add(head - Vector3.up * .15f);
                vertices.Add(head - along * .11f);
                vertices.Add(head + along * .11f);
                Triangle(skin, v, 7, 8, 9);
                int cap = random.Next(4) == 0 ? shirt : 16;
                vertices.Add(head - along * .11f);
                vertices.Add(head + Vector3.up * .14f - front * .04f);
                vertices.Add(head + along * .11f);
                Triangle(cap, v, 10, 11, 12);
            }
        }

        // A continuous fascia with diagonal light panels running along the
        // actual curve of the upper deck. Batched with the stand geometry.
        void Ribbon(Vector3 a,Vector3 b)
        {
            Vector3 axis=(b-a).normalized;
            Vector3 offset=Vector3.Cross(axis,Vector3.up)*.06f;
            int spans=Mathf.Max(1,Mathf.RoundToInt(Vector3.Distance(a,b)/16f));
            Band(a,b,3.8f,17);
            Band(a+offset,b+offset,.11f,20);
            Band(a+offset-Vector3.up*3.66f,b+offset-Vector3.up*3.66f,.12f,18);
            for(int n=0;n<spans;n++)
            {
                var middle=Vector3.Lerp(a,b,(n+.5f)/spans)+offset-Vector3.up*1.9f;
                for(int i=0;i<3;i++)
                {
                    Vector3 left=middle+axis*(i-1)*1.16f;
                    for(int side=-1;side<=1;side+=2)
                    {
                        int first=vertices.Count;
                        Vector3 end=left+Vector3.up*(side*1.27f)-axis*.85f;
                        vertices.Add(left);vertices.Add(left+.68f*axis);
                        vertices.Add(end+.68f*axis);vertices.Add(end);
                        int color=i==0?19:i==1?18:20;
                        Triangle(color,first,0,side>0?2:1,side>0?1:2);
                        Triangle(color,first,0,side>0?3:2,side>0?2:3);
                    }
                }
            }
        }

        void Band(Vector3 a, Vector3 b, float height, int color)
        {
            // Fans sit just behind the fascia. The bright edge projects slightly
            // forward to keep the two surfaces separated in distant views.
            Vector3 offset = color == 18 ? Vector3.Cross((b - a).normalized, Vector3.up) * .035f : Vector3.zero;
            int v = vertices.Count;
            vertices.Add(a + offset);
            vertices.Add(b + offset);
            vertices.Add(b + offset - Vector3.up * height);
            vertices.Add(a + offset - Vector3.up * height);
            Triangle(color, v, 0, 1, 2);
            Triangle(color, v, 0, 2, 3);
        }

        void Triangle(int color, int start, int a, int b, int c)
        {
            var indices = faces[color];
            indices.Add(start + a);
            indices.Add(start + c);
            indices.Add(start + b);
        }

        void Bake(Transform parent, int section)
        {
            var mesh = new Mesh { name = "Stands " + section, indexFormat = IndexFormat.UInt32 };
            sectors.Add(mesh);
            mesh.SetVertices(vertices);
            mesh.subMeshCount = colors.Length;
            for (int i = 0; i < colors.Length; i++)
            {
                mesh.SetTriangles(faces[i], i, false);
                faces[i].Clear();
            }
            mesh.RecalculateBounds();
            mesh.RecalculateNormals();
            mesh.UploadMeshData(true);
            var go = new GameObject(mesh.name);
            go.transform.SetParent(parent, false);
            go.AddComponent<MeshFilter>().sharedMesh = mesh;
            var renderer = go.AddComponent<MeshRenderer>();
            renderer.sharedMaterials = colors;
            renderer.shadowCastingMode = ShadowCastingMode.Off;
            vertices.Clear();
        }

        public void Release()
        {
            foreach (var mesh in sectors) Object.Destroy(mesh);
            foreach (var color in colors) Object.Destroy(color);
        }
    }
}
