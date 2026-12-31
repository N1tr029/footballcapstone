Shader "Hindsight/Turf"
{
    Properties
    {
        [MainColor] _BaseColor("Field color", Color) = (1,1,1,1)
        [NoScaleOffset] _Grain("Turf grain", 2D) = "gray" {}
        _Paint("Line paint", Float) = 0
        _Mown("Mown in five-yard bands", Float) = 0
    }
    SubShader
    {
        Tags { "RenderPipeline"="UniversalPipeline" "RenderType"="Opaque" }
        HLSLINCLUDE
        #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"
        CBUFFER_START(UnityPerMaterial)
            half4 _BaseColor;
            half _Paint, _Mown;
        CBUFFER_END
        ENDHLSL
        Pass
        {
            Name "Sunlit turf"
            Tags { "LightMode"="UniversalForwardOnly" }
            HLSLPROGRAM
            #pragma target 3.5
            #pragma vertex Vert
            #pragma fragment Frag
            #pragma multi_compile _ _MAIN_LIGHT_SHADOWS _MAIN_LIGHT_SHADOWS_CASCADE _MAIN_LIGHT_SHADOWS_SCREEN
            #pragma multi_compile _ _CLUSTER_LIGHT_LOOP
            #pragma multi_compile_fragment _ _SHADOWS_SOFT _SHADOWS_SOFT_LOW _SHADOWS_SOFT_MEDIUM _SHADOWS_SOFT_HIGH
            #pragma multi_compile_fragment _ _SCREEN_SPACE_OCCLUSION
            #pragma multi_compile_fog
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Lighting.hlsl"
            TEXTURE2D(_Grain);
            SAMPLER(sampler_Grain);

            struct FieldSample
            {
                float4 pos : SV_POSITION;
                float3 positionWS : TEXCOORD0;
                half fog : TEXCOORD1;
                half3 sky : TEXCOORD2;
            };
            FieldSample Vert(float3 positionOS : POSITION)
            {
                FieldSample o;
                o.positionWS = TransformObjectToWorld(positionOS);
                o.pos = TransformWorldToHClip(o.positionWS);
                o.fog = ComputeFogFactor(o.pos.z);
                o.sky = SampleSH(half3(0,1,0));
                return o;
            }

            // The slope of this triangle wave alternates every five yards.
            // Average it over the pixel footprint to soften distant stripe edges.
            float Mowing(float x)
            {
                float width = max(fwidth(x), .06);
                float2 edge = abs(frac((x + float2(-.5,.5)*width)*.1) - .5);
                return (edge.y - edge.x)*10/width;
            }

            half4 Frag(FieldSample i) : SV_Target
            {
                // World-space yards keep the grain continuous through the paint.
                // Separate channels give independent tint and blade lean.
                float2 uv = i.positionWS.xz / 256.0;
                half broad = SAMPLE_TEXTURE2D(_Grain,sampler_Grain,uv*1.7).r*2-1;
                half tuft = SAMPLE_TEXTURE2D(_Grain,sampler_Grain,uv*17).g*2-1;
                half4 blade = SAMPLE_TEXTURE2D(_Grain,sampler_Grain,uv*float2(165,89))*2-1;
                half grain = .094*broad + .105*tuft + .37*blade.b;
                half band = _Mown*Mowing(i.positionWS.x);
                // Map the serialized display colors to diffuse fescue and chalk.
                half3 tint = lerp(half3(.92,.64,.67), half3(.56,.59,.52), _Paint);
                half3 albedo = _BaseColor.rgb * tint * (1+.085*band);
                albedo *= 1 + (grain + blade.a*half3(.13,.02,-.06))*lerp(1,.55,_Paint);
                half3 normal = normalize(half3(.26*blade.r, 1, .26*blade.g));

                // The playing surface is matte. Use the scene sun and diffuse sky
                // without running a reflection-probe loop across the whole field.
                Light sun = GetMainLight(TransformWorldToShadowCoord(i.positionWS),
                                         i.positionWS, half4(1,1,1,1));
                AmbientOcclusionFactor ao = GetScreenSpaceAmbientOcclusion(GetNormalizedScreenSpaceUV(i.pos));
                half3 direct = LightingLambert(sun.color, sun.direction, normal);
                direct *= sun.distanceAttenuation * sun.shadowAttenuation * ao.directAmbientOcclusion;
                half3 lit = albedo * (direct + i.sky * ao.indirectAmbientOcclusion);
                return half4(MixFog(lit, i.fog), 1);
            }
            ENDHLSL
        }
        Pass
        {
            Name "DepthOnly"
            Tags { "LightMode"="DepthOnly" }
            ColorMask R
            ZWrite On
            HLSLPROGRAM
            #pragma vertex DepthOnlyVertex
            #pragma fragment DepthOnlyFragment
            #include "Packages/com.unity.render-pipelines.universal/Shaders/DepthOnlyPass.hlsl"
            ENDHLSL
        }
        Pass
        {
            Name "DepthNormals"
            Tags { "LightMode"="DepthNormalsOnly" }
            ZWrite On
            HLSLPROGRAM
            #pragma vertex DepthNormalsVertex
            #pragma fragment DepthNormalsFragment
            #pragma multi_compile_fragment _ _GBUFFER_NORMALS_OCT
            #include "Packages/com.unity.render-pipelines.universal/Shaders/DepthNormalsPass.hlsl"
            ENDHLSL
        }
    }
}
