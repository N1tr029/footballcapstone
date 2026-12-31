using UnityEngine;

namespace Hindsight.Playback
{
    /// <summary>
    /// Front, back and sleeve panels on AmericanFootballPlayer.fbx's shirt UVs.
    /// Painted into the existing skinned fabric, so there are no separate floating
    /// meshes or z-fighting when the player leans, twists or goes down.
    /// </summary>
    sealed class PlayerUniform
    {
        // Rows of a five-column collegiate block typeface, from top to bottom.
        static readonly byte[,] Digits =
        {
            { 14, 27, 27, 27, 27, 27, 14 },
            {  6, 14,  6,  6,  6,  6, 15 },
            { 30,  3,  3, 14, 24, 24, 31 },
            { 30,  3,  3, 14,  3,  3, 30 },
            { 27, 27, 27, 31,  3,  3,  3 },
            { 31, 24, 24, 30,  3,  3, 30 },
            { 14, 24, 24, 30, 27, 27, 14 },
            { 31,  3,  3,  6,  6, 12, 12 },
            { 14, 27, 27, 14, 27, 27, 14 },
            { 14, 27, 27, 15,  3,  3, 14 },
        };
        static readonly int BaseMap = Shader.PropertyToID("_BaseMap");
        static readonly int BaseColor = Shader.PropertyToID("_BaseColor");
        static readonly int Smoothness = Shader.PropertyToID("_Smoothness");
        const int Width = 512, Height = 256;
        readonly MaterialPropertyBlock properties = new();
        readonly Texture2D fabric = new(Width, Height, TextureFormat.RGBA32, true)
        {
            name = "Hindsight jersey", anisoLevel = 4, mipMapBias = -.45f
        };

        public void Dispose()
        {
            if (Application.isPlaying) Object.Destroy(fabric);
            else Object.DestroyImmediate(fabric);
        }

        public void Dress(Renderer shirt, Renderer[] parts, TeamColors.Kit kit, int number, FieldHelmet helmet)
        {
            Color32 jersey = kit.Jersey, ink = kit.Number, trim = kit.Trim;
            var pixels = fabric.GetPixelData<Color32>(0);
            for (int i = 0; i < pixels.Length; i++) pixels[i] = jersey;

            // Both sleeves occupy the left 43% of the texture. A thin welt
            // follows each stripe where it meets the base fabric.
            Color32 shadow = Color.Lerp(kit.Jersey, Color.black, .16f);
            Color32 seam = Color.Lerp(kit.Trim, Color.white, .16f);
            for (int y = 176; y <= 192; y++)
            {
                if (y > 181 && y < 186) continue;
                Color32 band = y == 176 || y == 186 ? shadow : y == 181 || y == 192 ? seam : trim;
                for (int x = 0; x < 219; x++) pixels[y * Width + x] = band;
            }
            // A contrasting keyline keeps the front and back numbers legible
            // under stadium lighting without changing the sampled team colors.
            Color32 edge = Mathf.Abs(kit.Trim.grayscale - kit.Number.grayscale) > .30f ? kit.Trim :
                kit.Number.grayscale > .50f ? Color.Lerp(kit.Jersey, Color.black, .60f) :
                Color.Lerp(kit.Jersey, Color.white, .66f);

            // Track IDs and missing numbers are never substituted for jersey numbers.
            if (number >= 0 && number <= 99)
            {
                Panel(.583f, .357f, .680f, .058f);
                Panel(.845f, .363f, .757f, .054f);
            }

            fabric.Apply(true, false);
            shirt.GetPropertyBlock(properties);
            properties.SetTexture(BaseMap, fabric);
            properties.SetColor(BaseColor, Color.white);
            properties.SetFloat(Smoothness, .21f);
            shirt.SetPropertyBlock(properties);

            helmet?.Tint(kit.Helmet);
            foreach (Renderer part in parts)
            {
                if (part.name == "helmet_1")
                {
                    // The original shell uses a fixed gold paint on both teams.
                    // Keep the cage, visor, padding and chin cup on their own materials.
                    part.sharedMaterial = shirt.sharedMaterial;
                    properties.Clear();
                    properties.SetFloat(Smoothness, .57f);
                    properties.SetColor(BaseColor, kit.Helmet);
                    part.SetPropertyBlock(properties);
                }
                if (part.name == "Body_3_2" && part.sharedMaterial != null)
                {
                    // Submesh 0 is the pants. Keep the independent belt and buckle.
                    properties.Clear();
                    properties.SetColor(BaseColor, kit.Pants);
                    part.SetPropertyBlock(properties, 0);
                }
            }

            void Panel(float center, float bottom, float top, float width)
            {
                if (number < 10) Stamp(number, center);
                else
                {
                    Stamp(number / 10, center - .58f * width);
                    Stamp(number % 10, center + .58f * width);
                }

                void Stamp(int digit, float xCenter)
                {
                    int left = Mathf.RoundToInt((xCenter - .5f * width) * Width);
                    int w = Mathf.RoundToInt(width * Width), h = Mathf.RoundToInt((top - bottom) * Height);
                    int first = Mathf.RoundToInt(bottom * Height);
                    bool Filled(int x, int y) => x >= 0 && y >= 0 && x < w && y < h &&
                        (Digits[digit, 6 - y * 7 / h] & (16 >> (x * 5 / w))) != 0;
                    for (int y = -1; y <= h; y++)
                    for (int x = -1; x <= w; x++)
                    {
                        int index = (y + first) * Width + left + x;
                        if (Filled(x, y)) pixels[index] = ink;
                        else if (Filled(x - 1, y) || Filled(x + 1, y) || Filled(x, y - 1) || Filled(x, y + 1))
                            pixels[index] = edge;
                    }
                }
            }
        }
    }
}
