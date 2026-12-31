Shader "Hindsight/Footprint"
{
    SubShader
    {
        Tags { "RenderPipeline"="UniversalPipeline" "Queue"="Transparent-10" "RenderType"="Transparent" }
        Pass
        {
            ZWrite Off
            Blend SrcAlpha OneMinusSrcAlpha
            Cull Off
            HLSLPROGRAM
            #pragma vertex Vert
            #pragma fragment Frag
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"
            CBUFFER_START(UnityPerMaterial)
                float4 _LeftSole, _RightSole;
            CBUFFER_END
            struct Varying { float4 pos:SV_POSITION; float2 ground:TEXCOORD0; };
            Varying Vert(float3 p:POSITION)
            {
                Varying o;
                o.pos=TransformObjectToHClip(p);
                o.ground=p.xz;
                return o;
            }
            float Contact(float2 uv,float3 sole)
            {
                float2 d=(uv-sole.xz-float2(0,.06))*float2(7,4);
                return exp2(-dot(d,d))*saturate(1.31-sole.y*3.8);
            }
            half4 Frag(Varying i):SV_Target
            {
                float2 d=i.ground*float2(2.7,2);
                float a=.29*exp2(-dot(d,d))+.53*max(Contact(i.ground,_LeftSole.xyz),Contact(i.ground,_RightSole.xyz));
                return half4(.007,.012,.021,a);
            }
            ENDHLSL
        }
    }
}
