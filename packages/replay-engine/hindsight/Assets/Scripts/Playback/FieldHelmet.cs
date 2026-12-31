using System.Collections.Generic;
using UnityEngine;

namespace Hindsight.Playback
{
    /// <summary>
    /// The stock helmet and mask have more than 350k triangles. Use their original
    /// detail only in close-up. One lightweight shell and cage is shared by every
    /// field-distance player, attached to the same head bone as the originals.
    /// </summary>
    sealed class FieldHelmet
    {
        static Mesh shared;
        static int users;
        readonly MeshRenderer renderer;
        readonly MaterialPropertyBlock block = new();

        public static FieldHelmet Attach(Transform head, Material paint)
        {
            var shell = head.Find("helmet_1");
            var cage = head.Find("covers");
            if (!shell || !cage || !paint || head.GetComponent<LODGroup>()) return null;
            return new FieldHelmet(head, paint, shell.GetComponent<Renderer>(), cage.GetComponent<Renderer>());
        }

        FieldHelmet(Transform head, Material paint, Renderer shell, Renderer cage)
        {
            if (!shared) shared = Build();
            users++;
            var go = new GameObject("Field helmet") { layer = shell.gameObject.layer };
            go.transform.SetParent(head, false);
            go.AddComponent<MeshFilter>().sharedMesh = shared;
            renderer = go.AddComponent<MeshRenderer>();
            renderer.sharedMaterials = new[] { paint, paint };
            block.SetColor("_BaseColor", new Color32(33, 39, 46, 255));
            block.SetFloat("_Smoothness", .45f);
            renderer.SetPropertyBlock(block, 1);

            var group = head.gameObject.AddComponent<LODGroup>();
            group.SetLODs(new[]
            {
                new LOD(.105f, new[] { shell, cage }),
                new LOD(0f, new Renderer[] { renderer })
            });
            group.localReferencePoint = new Vector3(.045f, .36f, .2f);
            group.size = .96f;
        }

        public void Tint(Color paint)
        {
            block.SetColor("_BaseColor", paint);
            block.SetFloat("_Smoothness", .57f);
            renderer.SetPropertyBlock(block, 0);
        }

        public void Dispose()
        {
            if (--users != 0 || !shared) return;
            if (Application.isPlaying) Object.Destroy(shared);
            else Object.DestroyImmediate(shared);
            shared = null;
        }

        static Mesh Build()
        {
            var vertices = new List<Vector3>();
            var triangles = new List<int>();
            var mesh = new Mesh { name = "Hindsight field helmet" };
            // Dimensions are in the Jumpman rig's unscaled head coordinates.
            // Circular sections taper into the skirt, with a raised brow and low ear guards.
            const int count = 24;
            (float y, float xRadius, float zRadius)[] profile =
            {
                (.837f, 0, 0), (.817f, .13f, .14f), (.76f, .22f, .24f),
                (.68f, .28f, .31f), (.59f, .32f, .36f), (.49f, .34f, .38f),
                (.40f, .355f, .38f), (.04f, .315f, .38f)
            };
            for (int ring = 0; ring < profile.Length; ring++)
            {
                var row = profile[ring];
                for (int i = 0; i < count; i++)
                {
                    float a = 2f * Mathf.PI * i / count, f = Mathf.Cos(a);
                    float y = ring == profile.Length - 1
                        ? row.y + .19f * Mathf.Max(0, -f) + .356f * Mathf.InverseLerp(.32f, .61f, f)
                        : row.y;
                    vertices.Add(new Vector3(.045f + Mathf.Sin(a) * row.xRadius, y, .14f + f * row.zRadius));
                }
                if (ring > 0) Join(count);
            }
            var shell = triangles.ToArray();
            triangles.Clear();

            // Curved steel rails and the two short vertical supports at the nose.
            Rail(.405f, .575f);
            Rail(.22f, .65f);
            Rail(.04f, .605f);
            foreach (float side in new[] { -1f, 1f })
            {
                float x = .045f + side * .17f;
                Tube(new Vector3(x, .405f, .545f), Vector3.right, Vector3.back);
                Tube(new Vector3(x, .22f, .61f), Vector3.right, Vector3.back);
                Join(6);
                Tube(new Vector3(x, .04f, .57f), Vector3.right, Vector3.back);
                Join(6);
            }
            mesh.SetVertices(vertices);
            mesh.subMeshCount = 2;
            mesh.SetTriangles(shell, 0);
            mesh.SetTriangles(triangles, 1);
            mesh.RecalculateNormals();
            mesh.UploadMeshData(true);
            return mesh;

            void Rail(float height, float depth)
            {
                for (int i = 0; i <= 12; i++)
                {
                    float a = (i - 6) * Mathf.PI / 12f;
                    var center = new Vector3(.045f + .335f * Mathf.Sin(a), height,
                        .235f + (depth - .235f) * Mathf.Cos(a));
                    Tube(center, new Vector3(Mathf.Sin(a), 0, Mathf.Cos(a)), Vector3.up);
                    if (i > 0) Join(6);
                }
            }

            void Tube(Vector3 center, Vector3 normal, Vector3 tangent)
            {
                for (int i = 0; i < 6; i++)
                {
                    float a = i * Mathf.PI / 3f;
                    vertices.Add(center + .018f * (normal * Mathf.Cos(a) + tangent * Mathf.Sin(a)));
                }
            }

            void Join(int sides)
            {
                int start = vertices.Count - 2 * sides;
                for (int i = 0; i < sides; i++)
                {
                    int a = start + i, b = start + (i + 1) % sides;
                    triangles.Add(a); triangles.Add(a + sides); triangles.Add(b);
                    triangles.Add(b); triangles.Add(a + sides); triangles.Add(b + sides);
                }
            }
        }
    }
}
