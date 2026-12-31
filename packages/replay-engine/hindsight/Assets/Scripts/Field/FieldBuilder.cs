using System.Collections.Generic;
using Hindsight.Playback;
using TMPro;
using UnityEngine;

namespace Hindsight.Field
{
    /// <summary>
    /// Builds the playing surface in yards. The field spans
    /// x 0..120 (end zones 0..10 and 110..120) and z 0..53.33 (data y).
    /// Grass and paint share the same world UVs and receive stadium shadows.
    /// The virtual lines of scrimmage and gain stay visible in shade.
    /// </summary>
    public class FieldBuilder : MonoBehaviour
    {
        public const float Length = 120f;
        public const float Width = 160f / 3f;   // 53.33 yards
        public const float GoalLineLeft = 10f;
        public const float GoalLineRight = 110f;
        /// <summary>Inner edge of NFL hash marks, 70'9" from each sideline.</summary>
        public const float HashFromSideline = 70.75f / 3f;

        const float LineWidth = 4f / 36f;       // 4 inches
        const float BorderWidth = 0.6f;
        const float TickLength = 2f / 3f;       // 2 feet
        const float NumberCenterFromSideline = 8f; // tops of 2 yd numbers sit 9 yd in

        // Draw heights (stacked to avoid z-fighting).
        const float SurroundY = -0.02f;
        const float GrassY = 0f;
        const float EndZoneY = 0.003f;
        const float LineY = 0.01f;
        const float MarkerY = 0.015f;
        const float NumberY = 0.012f;

        [SerializeField] Color surroundColor = new Color32(0x2C, 0x5A, 0x35, 0xFF);
        [SerializeField] Color grassColor = new Color32(0x3B, 0x7D, 0x40, 0xFF);
        [SerializeField] Color endZoneColor = new Color32(0x2A, 0x66, 0x52, 0xFF);
        [SerializeField] Color lineColor = new Color32(0xF2, 0xF2, 0xF2, 0xFF);
        [SerializeField] Color scrimmageColor = new Color32(0x3D, 0x8B, 0xFF, 0xFF);
        [SerializeField] Color firstDownColor = new Color32(0xFF, 0xD4, 0x1F, 0xFF);
        [SerializeField] Material turfMaterial;

        Material baseMaterial;
        Transform scrimmageLine;
        Transform firstDownLine;
        PlaybackController playback;
        readonly TextMeshPro[] names = new TextMeshPro[2];
        readonly Material[] paint = new Material[2];
        readonly List<Mesh> geometry = new();
        readonly List<Material> materials = new();
        Texture2D turf;
        Material turfPaint, stripePaint;
        Shader turfShader;

        /// <param name="goalPost">Optional. Uprights' plane at its origin, base behind it toward -x;
        /// one is placed on each end line with its base outside the field.</param>
        public void Build(Material unlit, GameObject goalPost = null)
        {
            baseMaterial = unlit;
            turfShader = Resources.Load<Shader>("Hindsight/Turf");
            if (turfShader && turfShader.isSupported) turf = BuildGrain();
            else if (turfMaterial != null) turf = MakeTurf();

            var surround = new QuadMeshBuilder();
            surround.Rect(-70f, -85f, Length + 70f, Width + 85f, SurroundY);
            AddMesh("Surround", surround, surroundColor);

            var grass = new QuadMeshBuilder();
            var stripe = new QuadMeshBuilder();
            for (int x = 10; x < 110; x += 5)
                (x % 10 == 0 ? grass : stripe).Rect(x, 0f, x + 5f, Width, GrassY);
            turfPaint = AddMesh("Grass", grass, grassColor).GetComponent<MeshRenderer>().sharedMaterial;
            stripePaint = AddMesh("Grass stripes", stripe, grassColor * .91f).GetComponent<MeshRenderer>().sharedMaterial;

            BuildEndZone(0, 0f, -90f);
            BuildEndZone(1, GoalLineRight, 90f);
            playback = GetComponent<PlaybackController>();
            if (playback != null) playback.PlayChanged += SetEndZones;
            SetEndZones(null);

            AddMesh("Lines", BuildLines(), lineColor);
            BuildNumbers();

            scrimmageLine = AddMesh("LineOfScrimmage", VerticalStripe(.18f), scrimmageColor, true).transform;
            firstDownLine = AddMesh("FirstDownLine", VerticalStripe(.21f), firstDownColor, true).transform;
            SetMarkers(-1f, -1f);
            var details = new SidelineEquipment(turfMaterial != null ? turfMaterial : unlit);
            details.Build(transform, scrimmageLine, firstDownLine, geometry, materials);

            if (goalPost != null)
            {
                AddGoalPost(goalPost, 0f, 0f);
                AddGoalPost(goalPost, Length, 180f);
            }
        }

        void BuildEndZone(int index, float x, float yaw)
        {
            var endZone = new QuadMeshBuilder();
            endZone.Rect(x, 0f, x + GoalLineLeft, Width, EndZoneY);
            var panel = AddMesh("End zone", endZone, endZoneColor);
            paint[index] = panel.GetComponent<MeshRenderer>().sharedMaterial;
            var label = new GameObject("End zone lettering").AddComponent<TextMeshPro>();
            label.transform.SetParent(panel.transform, false);
            label.transform.SetLocalPositionAndRotation(new Vector3(x + 5f, NumberY, Width * .5f),
                Quaternion.Euler(90f, yaw, 0f));
            label.richText = false;
            label.fontStyle = FontStyles.Bold | FontStyles.Italic;
            label.alignment = TextAlignmentOptions.Center;
            label.color = lineColor;
            label.rectTransform.sizeDelta = new Vector2(44f, 8f);
            label.textWrappingMode = TextWrappingModes.NoWrap;
            label.enableAutoSizing = true;
            label.fontSizeMin = 28f;
            label.fontSizeMax = 74f;
            names[index] = label;
        }

        /// <summary>Show neutral end zones when a video lacks reliable team identities.</summary>
        void SetEndZones(PlayTimeline timeline)
        {
            if (paint[0] == null) return;
            var play = timeline?.Play;
            // Unknown video identities carry no club or field-direction claim.
            bool known = play != null && !play.IsFilm &&
                         !string.IsNullOrWhiteSpace(play.possessionTeam) && !string.IsNullOrWhiteSpace(play.defensiveTeam);
            for (int i = 0; i < 2; i++)
            {
                string club = known ? (i == 0 ? play.possessionTeam : play.defensiveTeam) : null;
                Color ground = club == null ? endZoneColor : TeamColors.For(club, true).Jersey;
                paint[i].color = Color.Lerp(ground, new Color32(9, 23, 46, 255), .34f);
                names[i].characterSpacing = club == null ? 14f : 32f;
                names[i].text = club == null ? "HINDSIGHT" : club.ToUpperInvariant();
            }
        }

        void AddGoalPost(GameObject prefab, float x, float yaw)
        {
            GameObject post = Instantiate(prefab, transform);
            post.name = $"GoalPost {x:0}";
            post.transform.SetLocalPositionAndRotation(new Vector3(x, 0f, Width / 2f), Quaternion.Euler(0f, yaw, 0f));
        }

        /// <summary>Zero is the missing-value sentinel used by video and the empty workspace.</summary>
        public void SetMarkers(float lineOfScrimmage, float firstDown)
        {
            PlaceMarker(scrimmageLine, lineOfScrimmage);
            PlaceMarker(firstDownLine, firstDown);
        }

        static void PlaceMarker(Transform marker, float x)
        {
            if (marker == null) return;
            marker.gameObject.SetActive(x > 0f && x < Length);
            marker.localPosition = new Vector3(x, 0f, 0f);
        }

        QuadMeshBuilder BuildLines()
        {
            var b = new QuadMeshBuilder();
            float h = LineWidth / 2f;

            // Border around the whole field, drawn just outside the playing surface.
            b.Rect(-BorderWidth, -BorderWidth, Length + BorderWidth, 0f, LineY);
            b.Rect(-BorderWidth, Width, Length + BorderWidth, Width + BorderWidth, LineY);
            b.Rect(-BorderWidth, 0f, 0f, Width, LineY);
            b.Rect(Length, 0f, Length + BorderWidth, Width, LineY);

            // Restricted sideline and coaching areas.
            for (int x = 0; x < Length; x += 2)
            {
                b.Rect(x, -2.1f, x + 1f, -2f, LineY);
                b.Rect(x, Width + 2f, x + 1f, Width + 2.1f, LineY);
            }
            b.Rect(30f, -4.1f, 90f, -4f, LineY);
            b.Rect(30f, Width + 4f, 90f, Width + 4.1f, LineY);
            foreach (float x in new[] { 30f, 90f })
            {
                b.Rect(x - h, -4f, x + h, -2f, LineY);
                b.Rect(x - h, Width + 2f, x + h, Width + 4f, LineY);
            }

            // Yard lines every 5 yards, goal line to goal line. Goal lines are 8 inches wide.
            for (int x = (int)GoalLineLeft; x <= (int)GoalLineRight; x += 5)
            {
                float w = x == (int)GoalLineLeft || x == (int)GoalLineRight ? LineWidth : h;
                b.Rect(x - w, 0f, x + w, Width, LineY);
                if (x > GoalLineLeft && x < GoalLineRight)
                {
                    b.Rect(x - .32f, HashFromSideline - h, x + .32f, HashFromSideline + h, LineY);
                    b.Rect(x - .32f, Width - HashFromSideline - h, x + .32f, Width - HashFromSideline + h, LineY);
                }
                if (x % 10 == 0 && x != 60 && x > GoalLineLeft && x < GoalLineRight)
                {
                    float direction = x < 60 ? -1f : 1f;
                    b.Arrow(x + 2.05f * direction, NumberCenterFromSideline, direction);
                    b.Arrow(x + 2.05f * direction, Width - NumberCenterFromSideline, direction);
                }
            }

            // One-yard ticks: along both sidelines and at both hash rows.
            float nearHash = HashFromSideline;
            float farHash = Width - HashFromSideline;
            for (int x = (int)GoalLineLeft + 1; x < (int)GoalLineRight; x++)
            {
                if (x % 5 == 0) continue;
                b.Rect(x - h, 0.11f, x + h, 0.11f + TickLength, LineY);
                b.Rect(x - h, Width - 0.11f - TickLength, x + h, Width - 0.11f, LineY);
                b.Rect(x - h, nearHash - TickLength, x + h, nearHash, LineY);
                b.Rect(x - h, farHash, x + h, farHash + TickLength, LineY);
            }
            return b;
        }

        // Two-yard block stencils share the turf material, pile, sun and
        // contact shadows. Keep a clean gap over each painted stripe.
        void BuildNumbers()
        {
            var mesh = new QuadMeshBuilder();
            for (int x=20;x<=100;x+=10)
            {
                int tens = (x<=60 ? x-10 : 110-x)/10;
                foreach (float face in new[] { 1f, -1f })
                {
                    float z = face>0 ? NumberCenterFromSideline : Width-NumberCenterFromSideline;
                    mesh.Numeral(tens, x-.94f*face, z, face);
                    mesh.Numeral(0, x+.94f*face, z, face);
                }
            }
            AddMesh("YardNumbers",mesh,lineColor);
        }

        static QuadMeshBuilder VerticalStripe(float width)
        {
            var b = new QuadMeshBuilder();
            b.Rect(-width / 2f, 0f, width / 2f, Width, MarkerY);
            return b;
        }

        // Repeat one deterministic linear tile at several scales. Mipmaps average
        // away the blades as the camera pulls back, without hashing every pixel.
        static Texture2D BuildGrain()
        {
            const int size = 256;
            var texture = new Texture2D(size, size, TextureFormat.RGBA32, true, true)
            {
                name = "Turf grain", wrapMode = TextureWrapMode.Repeat,
                filterMode = FilterMode.Trilinear, anisoLevel = 4
            };
            var samples = new byte[size * size * 4];
            new System.Random(732).NextBytes(samples);
            texture.SetPixelData(samples, 0);
            texture.Apply(true, true);
            return texture;
        }

        // Seeded, mipmapped pile with fine fibres and broader wear variation.
        // Tile both axes exactly to avoid seams in long, low follow shots.
        static Texture2D MakeTurf()
        {
            const int size = 512;
            var map = new Texture2D(size, size, TextureFormat.RGB24, true)
                { name = "Field pile", wrapMode = TextureWrapMode.Repeat, filterMode = FilterMode.Trilinear, anisoLevel = 4 };
            var pixels = new Color32[size * size];
            var random = new System.Random(3817);
            var wear = new float[128, 128];
            for (int i = 0; i < 128; i++)
            for (int j = 0; j < 128; j++)
                wear[i, j] = (float)random.NextDouble() * 2f - 1f;

            float Noise(int x, int y, int period)
            {
                float u = x * (period / (float)size);
                float v = y * (period / (float)size);
                int i = (int)u, j = (int)v;
                int nextI = (i + 1) % period, nextJ = (j + 1) % period;
                float a = Mathf.LerpUnclamped(wear[i, j], wear[nextI, j], u - i);
                float b = Mathf.LerpUnclamped(wear[i, nextJ], wear[nextI, nextJ], u - i);
                return Mathf.LerpUnclamped(a, b, v - j);
            }

            for (int y = 0; y < size; y++)
            for (int x = 0; x < size; x++)
            {
                float patch = 7f * Noise(x, y, 8) + 6f * Noise(x, y, 29) + 8f * Noise(x, y, 128);
                int blade = random.Next(-33, 34) + (int)patch;
                byte level = (byte)Mathf.Min(255, 216 + blade);
                pixels[y * size + x] = new Color32(level, level, level, 255);
            }
            map.SetPixels32(pixels);
            map.Apply(true, true);
            return map;
        }

        GameObject AddMesh(string meshName, QuadMeshBuilder builder, Color color, bool overlay = false)
        {
            var go = new GameObject(meshName);
            go.transform.SetParent(transform, false);
            Mesh mesh = builder.ToMesh(meshName);
            geometry.Add(mesh);
            go.AddComponent<MeshFilter>().sharedMesh = mesh;
            var renderer = go.AddComponent<MeshRenderer>();
            bool textured = !overlay && turfShader && turfShader.isSupported;
            bool lit = !overlay && (textured || turfMaterial != null);
            var material = textured ? new Material(turfShader) : new Material(lit ? turfMaterial : baseMaterial);
            material.name = meshName;
            material.color = color;
            if (textured)
            {
                material.SetTexture("_Grain",turf);
                material.SetFloat("_Paint",color == lineColor ? 1f : 0f);
                // The desktop field already alternates its five-yard strips.
                material.SetFloat("_Mown",0);
            }
            else if (lit)
            {
                material.mainTexture = turf;
                material.SetColor("_EmissionColor", color * (color == lineColor ? .17f : .08f));
            }
            materials.Add(material);
            renderer.sharedMaterial = material;
            renderer.shadowCastingMode = UnityEngine.Rendering.ShadowCastingMode.Off;
            renderer.receiveShadows = lit;
            return go;
        }

        public void SetFilmTurf(Color? sample)
        {
            if (!turfPaint || !stripePaint) return;
            // The broadcast already includes sunlight and the stadium's
            // white balance. Retain its hue without baking that light into
            // the albedo a second time under the replay's directional sun.
            Color tint = grassColor;
            if (sample.HasValue)
            {
                Color.RGBToHSV(sample.Value, out float hue, out float saturation, out float value);
                Color surface = Color.HSVToRGB(hue, Mathf.Clamp(saturation,.42f,.74f),
                    Mathf.Clamp(value,.43f,.57f));
                tint = Color.Lerp(grassColor, surface, .46f);
            }
            turfPaint.color = tint;
            stripePaint.color = tint * .907f;
            if (!turfPaint.HasProperty("_EmissionColor")) return;
            turfPaint.SetColor("_EmissionColor", tint * .08f);
            stripePaint.SetColor("_EmissionColor", tint * .074f);
        }

        void OnDestroy()
        {
            if (playback != null) playback.PlayChanged -= SetEndZones;
            foreach (var m in materials) Destroy(m);
            foreach (var mesh in geometry) Destroy(mesh);
            if (turf != null) Destroy(turf);
        }

        /// <summary>Accumulates flat, upward-facing rectangles into one mesh.</summary>
        class QuadMeshBuilder
        {
            readonly List<Vector3> vertices = new();
            readonly List<int> triangles = new();

            public void Numeral(int digit, float x, float z, float face)
            {
                // A beveled slab-serif alphabet for the painted field. End
                // caps meet at the corners without transparent decal seams.
                void Stroke(float x0,float y0,float x1,float y1,float chamfer=0)
                {
                    int first=vertices.Count;
                    void Add(float u,float v)=>vertices.Add(new Vector3(x+face*u,NumberY,z+face*v));
                    Add(x0,y0+chamfer); Add(x0,y1-chamfer);
                    Add(x0+chamfer,y1); Add(x1-chamfer,y1);
                    Add(x1,y1-chamfer); Add(x1,y0+chamfer);
                    Add(x1-chamfer,y0); Add(x0+chamfer,y0);
                    for(int i=1;i<7;i++)
                    {
                        triangles.Add(first); triangles.Add(first+i); triangles.Add(first+i+1);
                    }
                }
                if (digit==1)
                {
                    Stroke(-.17f,-.78f,.19f,1);
                    Stroke(-.46f,.68f,0,1,.035f);
                    Stroke(-.48f,-1,.48f,-.71f,.035f);
                    return;
                }
                if (digit!=4) Stroke(-.63f,.68f,.63f,1,.10f);
                if (digit!=4) Stroke(-.63f,-1,.63f,-.68f,.10f);
                if (digit!=0) Stroke(digit==3?-.38f:-.63f,-.16f,.63f,.16f,.05f);
                if (digit!=2 && digit!=4) Stroke(.305f,-.92f,.63f,.03f,.06f);
                if (digit!=5 && digit!=4) Stroke(.305f,-.03f,.63f,.92f,.06f);
                if (digit is 4 or 5 or 0) Stroke(-.63f,-.02f,-.305f,.92f,.06f);
                if (digit is 2 or 0) Stroke(-.63f,-.92f,-.305f,.02f,.06f);
                if (digit==4) Stroke(.305f,-1,.63f,1,.05f);
            }

            public void Arrow(float x, float z, float direction)
            {
                int i = vertices.Count;
                vertices.Add(new Vector3(x, LineY, z - .3f * direction));
                vertices.Add(new Vector3(x, LineY, z + .3f * direction));
                vertices.Add(new Vector3(x + .6f * direction, LineY, z));
                triangles.AddRange(new[] { i, i + 1, i + 2 });
            }

            /// <summary>Axis-aligned rectangle in field coordinates (x, data y -> z).</summary>
            public void Rect(float x0, float z0, float x1, float z1, float height)
            {
                int i = vertices.Count;
                vertices.Add(new Vector3(x0, height, z0));
                vertices.Add(new Vector3(x0, height, z1));
                vertices.Add(new Vector3(x1, height, z1));
                vertices.Add(new Vector3(x1, height, z0));
                triangles.AddRange(new[] { i, i + 1, i + 2, i, i + 2, i + 3 });
            }

            public Mesh ToMesh(string meshName)
            {
                var mesh = new Mesh { name = meshName };
                if (vertices.Count > 65000) mesh.indexFormat = UnityEngine.Rendering.IndexFormat.UInt32;
                mesh.SetVertices(vertices);
                mesh.SetTriangles(triangles, 0);
                var normals = new Vector3[vertices.Count];
                var uv = new Vector2[vertices.Count];
                for (int n = 0; n < normals.Length; n++)
                {
                    normals[n] = Vector3.up;
                    uv[n] = new Vector2(vertices[n].x, vertices[n].z) / 9f;
                }
                mesh.uv = uv;
                mesh.normals = normals;
                mesh.RecalculateBounds();
                return mesh;
            }
        }
    }
}
