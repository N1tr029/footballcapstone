Shader "Hindsight/Clippings"
{
    Properties
    {
        _Age("Seconds since toe release", Float) = 0
    }
    SubShader
    {
        Tags { "RenderPipeline"="UniversalPipeline" "RenderType"="Opaque" }
        Pass
        {
            Tags { "LightMode"="UniversalForwardOnly" }
            Cull Off
            HLSLPROGRAM
            #pragma vertex Vert
            #pragma fragment Frag
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Lighting.hlsl"
            CBUFFER_START(UnityPerMaterial)
                float _Age;
            CBUFFER_END
            struct Varying { float4 pos:SV_POSITION; half3 tint:COLOR; };
            Varying Vert(float3 corner:POSITION, float4 launch:TEXCOORD0, half4 tint:COLOR)
            {
                Varying o;
                float age = _Age - launch.w;
                float3 offset = launch.xyz * age;
                offset.y -= (.5 * 9.81 / .9144) * age * age;
                offset.x += launch.x * .05;
                float s,c;
                sincos(launch.z * 6 + age * 24 * launch.x, s, c);
                corner.xy = float2(c*corner.x - s*corner.y, s*corner.x + c*corner.y);
                float size = saturate(min(age,offset.y) * 80);
                o.pos = TransformObjectToHClip(offset + corner * size);
                Light sun = GetMainLight();
                o.tint = tint.rgb * (SampleSH(half3(0,1,0)) + sun.color * saturate(sun.direction.y));
                return o;
            }
            half4 Frag(Varying i):SV_Target { return half4(i.tint,1); }
            ENDHLSL
        }
    }
}
