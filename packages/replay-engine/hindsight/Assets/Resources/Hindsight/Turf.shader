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
                // Rotate the largest scale away from the grid so the broad
                // variation never looks like additional painted boundaries.
                float2 diagonal = float2(.8*uv.x+.6*uv.y,.8*uv.y-.6*uv.x);
                half4 fieldTone = SAMPLE_TEXTURE2D(_Grain,sampler_Grain,diagonal*.43)*2-1;
                half4 broad = SAMPLE_TEXTURE2D(_Grain,sampler_Grain,uv*float2(2.7,1.35))*2-1;
                half4 tuft = SAMPLE_TEXTURE2D(_Grain,sampler_Grain,diagonal*16.7)*2-1;
                half4 blade = SAMPLE_TEXTURE2D(_Grain,sampler_Grain,uv*float2(151,76))*2-1;
                half grain = .081*fieldTone.b + .107*broad.r + .16*tuft.g + .32*blade.b;
                half band = _Mown*Mowing(i.positionWS.x);
                // Map the serialized display colors to diffuse fescue and chalk.
                half3 tint = lerp(half3(.86,.69,.63), half3(.56,.59,.52), _Paint);
                half3 albedo = _BaseColor.rgb * tint * (1+.085*band);
                half wear = saturate((.8*fieldTone.a+.62*broad.b+.36*tuft.r)-.28);
                // Dry blade tips and scattered flecks of grass showing
                // through line paint remain registered as the camera moves.
                albedo *= 1 + (grain + blade.a*half3(.13,.02,-.06))*lerp(1,.43,_Paint);
                // Repeated traffic wears two irregular paths inside the
                // hashes. Keep the surface continuous across yard bands.
                float lateral = abs(i.positionWS.z - 26.667 + .54*fieldTone.r);
                half traffic = saturate(1-abs(lateral-3.2)*.28);
                half load = .32+.46*traffic+.22*saturate(.5+broad.a);
                albedo *= 1 + wear*lerp(half3(.38,.043,-.13)*load,half3(-.12,-.07,-.14),_Paint);
                albedo *= 1 + (tuft.b*.085 + broad.g*.048)*load*(1-_Paint);
                half2 lean = .31*blade.rg + .12*tuft.ba + .032*broad.ga;
                half3 normal = normalize(half3(lean.x,1,lean.y));

                // The playing surface is matte. Use the scene sun and diffuse sky
                // without running a reflection-probe loop across the whole field.
                Light sun = GetMainLight(TransformWorldToShadowCoord(i.positionWS),
                                         i.positionWS, half4(1,1,1,1));
                AmbientOcclusionFactor ao = GetScreenSpaceAmbientOcclusion(GetNormalizedScreenSpaceUV(i.pos));
                half3 sunColor = sun.color * sun.distanceAttenuation * sun.shadowAttenuation * ao.directAmbientOcclusion;
                half3 direct = LightingLambert(sunColor, sun.direction, normal);
                half3 lit = albedo * (direct + i.sky * ao.indirectAmbientOcclusion);
                // The tips brighten when viewed along the grass towards
                // the light. An overhead review has almost no grazing sheen.
                half3 view = GetWorldSpaceNormalizeViewDir(i.positionWS);
                half grazing = 1-saturate(dot(view,normal));
                half intoSun = saturate(.5-.5*dot(view,sun.direction));
                half3 glint = lerp(half3(.005,.008,.004),half3(.036,.042,.024),intoSun*intoSun);
                lit += sunColor * glint * (grazing*grazing) * (1-_Paint) * (1+.42*tuft.r+.29*blade.g);
                half peak=max(lit.r,max(lit.g,lit.b));
                half high=max(0,peak-.80);
                lit*=min(1,(.80+high/(1+5*high))/max(.001,peak));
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
