using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.Universal;

namespace Hindsight.Field
{
    public class StadiumEnvironment : MonoBehaviour
    {
        [SerializeField] Material sky;

        StandCrowd crowd;
        UniversalRenderPipelineAsset pipeline;
        float previousDistance;
        int previousSamples;

        void Awake()
        {
            RenderSettings.skybox = sky;
            RenderSettings.ambientMode = AmbientMode.Trilight;
            RenderSettings.ambientSkyColor = new Color(.66f, .75f, .88f);
            RenderSettings.ambientEquatorColor = new Color(.52f, .57f, .63f);
            RenderSettings.ambientGroundColor = new Color(.34f, .39f, .31f);
            // Gentle atmospheric separation across the bowl. Keep the
            // playing surface and close-up cameras clear.
            RenderSettings.fogMode = FogMode.Linear;
            RenderSettings.fogColor = new Color(.61f,.71f,.84f);
            RenderSettings.fogStartDistance = 55f;
            RenderSettings.fogEndDistance = 560f;
            RenderSettings.fog = true;

            // URP uses the active pipeline asset's cutoff. At the default 50 yards
            // shadows vanished at the opposite sideline and in the overhead view.
            pipeline = GraphicsSettings.currentRenderPipeline as UniversalRenderPipelineAsset;
            if (pipeline != null)
            {
                previousDistance = pipeline.shadowDistance;
                pipeline.shadowDistance = Mathf.Max(previousDistance, 82f);
                // Smooth the field paint without depending on stripped post-process passes.
                previousSamples = pipeline.msaaSampleCount;
                pipeline.msaaSampleCount = Mathf.Max(previousSamples, 4);
            }
            var sun = new GameObject("Afternoon sunlight").AddComponent<Light>();
            sun.transform.SetParent(transform, false);
            sun.transform.rotation = Quaternion.Euler(45f, -54f, 0f);
            sun.type = LightType.Directional;
            sun.intensity = 1.55f;
            sun.color = new Color(1f, .96f, .9f);
            sun.shadows = LightShadows.Soft;
            sun.shadowStrength = .91f;
            sun.shadowBias = .04f;
            sun.shadowNormalBias = .15f;
            RenderSettings.sun = sun;
            DynamicGI.UpdateEnvironment();

            var stands = GetComponentInChildren<MeshRenderer>();
            if (stands == null || stands.sharedMaterial == null) return;
            // The generic stadium roof doesn't exist in the source camera.
            // Keep its shadow off the action while athletes cast their own.
            foreach (var section in GetComponentsInChildren<MeshRenderer>())
                section.shadowCastingMode = ShadowCastingMode.Off;
            crowd = new StandCrowd();
            crowd.Build(transform, stands.sharedMaterial);
        }

        void OnDestroy()
        {
            if (pipeline != null)
            {
                pipeline.shadowDistance = previousDistance;
                pipeline.msaaSampleCount = previousSamples;
            }
            crowd?.Release();
        }
    }
}
