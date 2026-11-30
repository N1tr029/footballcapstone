using UnityEngine;
using UnityEngine.Rendering;

namespace Hindsight.Field
{
    public class StadiumEnvironment : MonoBehaviour
    {
        [SerializeField] Material sky;
        void Awake()
        {
            RenderSettings.skybox=sky;
            RenderSettings.ambientMode=AmbientMode.Trilight;
            RenderSettings.ambientSkyColor=new Color(.55f,.64f,.77f);
            RenderSettings.ambientEquatorColor=new Color(.4f,.45f,.49f);
            RenderSettings.ambientGroundColor=new Color(.22f,.27f,.21f);
            RenderSettings.fog=true;RenderSettings.fogMode=FogMode.ExponentialSquared;
            RenderSettings.fogColor=new Color(.53f,.64f,.72f);RenderSettings.fogDensity=.0018f;
            QualitySettings.shadows=ShadowQuality.All;
            QualitySettings.shadowDistance=150f;
            var light=new GameObject("Afternoon sunlight").AddComponent<Light>();
            light.transform.SetParent(transform,false);light.transform.rotation=Quaternion.Euler(48,-32,0);
            light.type=LightType.Directional;light.intensity=1.65f;light.color=new Color(1,.95f,.86f);
            light.shadows=LightShadows.Soft;light.shadowBias=.04f;light.shadowNormalBias=.15f;
            RenderSettings.sun=light;
            DynamicGI.UpdateEnvironment();
        }
    }
}
