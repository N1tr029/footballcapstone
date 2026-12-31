Shader "Hindsight/Athlete"
{
    Properties
    {
        _Jersey("Jersey",Color)=(0,0.1,0.6,1)
        _Trim("Trim",Color)=(1,1,1,1)
        _Ink("Number ink",Color)=(1,1,1,1)
        _Helmet("Helmet shell",Color)=(0,0.1,0.6,1)
        _Pants("Pants",Color)=(1,1,1,1)
        _Skin("Skin",Color)=(.51,.29,.20,1)
        _Number("Jersey number",Float)=0
        [NoScaleOffset] _Bowl("Stadium reflections",2D)="black"{}
        _Digits("Varsity numerals",2D)="black"{}
    }
    SubShader
    {
        Tags { "RenderPipeline"="UniversalPipeline" "RenderType"="Opaque" }
        HLSLINCLUDE
        #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"
        CBUFFER_START(UnityPerMaterial)
            half4 _Jersey, _Trim, _Skin, _Ink, _Helmet, _Pants;
            float _Number;
        CBUFFER_END
        ENDHLSL
        Pass
        {
            Name "Uniform"
            Tags { "LightMode"="UniversalForwardOnly" }
            HLSLPROGRAM
            #pragma target 3.5
            #pragma vertex Vert
            #pragma fragment Frag
            #pragma multi_compile _ _MAIN_LIGHT_SHADOWS _MAIN_LIGHT_SHADOWS_CASCADE _MAIN_LIGHT_SHADOWS_SCREEN
            #pragma multi_compile _ _CLUSTER_LIGHT_LOOP
            #pragma multi_compile _ _ADDITIONAL_LIGHTS
            #pragma multi_compile_fragment _ _ADDITIONAL_LIGHT_SHADOWS
            #pragma multi_compile_fragment _ _SHADOWS_SOFT _SHADOWS_SOFT_LOW _SHADOWS_SOFT_MEDIUM _SHADOWS_SOFT_HIGH
            #pragma multi_compile_fragment _ _SCREEN_SPACE_OCCLUSION
            #pragma multi_compile_fragment _ _REFLECTION_PROBE_ATLAS
            #pragma multi_compile_fog
            #define _CLEARCOAT 1
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Lighting.hlsl"
            TEXTURE2D(_Bowl);
            SAMPLER(sampler_Bowl);
            TEXTURE2D(_Digits);
            SAMPLER(sampler_Digits);
            struct KitVertex
            {
                float4 pos:POSITION;
                float3 n:NORMAL;
                float2 uv:TEXCOORD0;
                float2 palette:TEXCOORD1;
                float3 rest:TEXCOORD2;
                half4 cavity:COLOR;
            };
            struct KitSample
            {
                float4 pos:SV_POSITION;
                float3 positionWS:TEXCOORD0;
                half3 normal:TEXCOORD1;
                float4 cloth:TEXCOORD2;
                half ao:TEXCOORD3;
                float3 rest:TEXCOORD4;
                half fog:TEXCOORD5;
            };
            KitSample Vert(KitVertex v)
            {
                KitSample o;
                o.positionWS=TransformObjectToWorld(v.pos.xyz);
                o.pos=TransformWorldToHClip(o.positionWS);
                o.normal=TransformObjectToWorldNormal(v.n);
                o.ao=v.cavity.r;
                o.rest=v.rest;
                o.cloth=float4(v.uv,v.palette);
                o.fog=ComputeFogFactor(o.pos.z);
                return o;
            }

            // Derive the local slope from a height field. Bind coordinates
            // keep the knit and grain attached to the skin as joints flex.
            float3 DetailNormal(float3 p,float3 n,float height)
            {
                float3 dx=ddx(p),dy=ddy(p);
                float3 cx=cross(dy,n),cy=cross(n,dx);
                float det=dot(dx,cx);
                float3 slope=ddx(height)*cx+ddy(height)*cy;
                return normalize(n-sign(det)*slope/max(abs(det),1e-9));
            }
            half4 Frag(KitSample i):SV_Target
            {
                int tag=(int)round(i.cloth.z);
                float2 uv=i.cloth.xy;
                float column=uv.x/.146+(_Number>=10 ? 1:.5);
                float digit=(_Number>=10 && column<1) ? floor(_Number/10):fmod(_Number,10);
                float2 st=float2((digit+frac(column))*.1,(uv.y-1.295)/.253);
                float2 grad=uv*float2(.1/.146,1/.253);
                half ink=SAMPLE_TEXTURE2D_GRAD(_Digits,sampler_Digits,st,ddx(grad),ddy(grad)).r;
                if (column<=0 || column>=(_Number>=10 ? 2:1) || st.y<=0 || st.y>=1 || i.cloth.w<.65 || _Number<0)
                    ink=0;

                // Filter the millimetre-scale detail as it passes below a pixel.
                float2 fabric=float2(i.rest.x+.8*i.rest.z,i.rest.y+.2*i.rest.z);
                float fine=saturate(1-length(fwidth(i.rest))*360);
                float weave=sin(fabric.x*1560)*sin(fabric.y*1680)*fine;
                float2 cell=fabric*float2(135,154);
                float pixelWidth=length(fwidth(cell));
                cell.x+=frac(.5*floor(cell.y));
                float hole=(1-smoothstep(.105,.24,length(frac(cell)-.5)))*(1-smoothstep(.28,.82,pixelWidth));
                hole*=smoothstep(1.08,1.24,i.rest.y);
                float2 pebble=frac(uv*310)-.5;
                float grain=saturate(1-4*dot(pebble,pebble))*fine;
                half3 color=_Jersey.rgb;
                half smoothness=.27, metal=0, coat=0;
                float height=0;
                if(tag==0)
                {
                    color=lerp(color*(1+.09*weave-.43*hole),_Ink.rgb,ink);
                    smoothness=lerp(.25,.42,ink);
                    height=(.00013*weave-.00036*hole)*(1-ink)+.00036*ink;
                }
                if(tag==1) { color=_Trim.rgb; smoothness=.39; }
                if(tag==2) { color=half3(.008,.011,.018); smoothness=.45; }
                if(tag==3) { color=(i.rest.y>.43 && i.rest.y<1.13 && abs(i.rest.x)<.29 ? _Pants.rgb : half3(.82,.86,.92))*(1+.05*weave); height=.00008*weave; }
                if(tag==4) { color=_Skin.rgb; smoothness=.49+.06*weave; }
                if(tag==5) { color=_Helmet.rgb; smoothness=.77; metal=.18; coat=.92; }
                if(tag==6) { color=half3(.28,.31,.36); smoothness=.73; metal=.82; }
                if(tag==7) { color=half3(.009,.024,.052); smoothness=.89; metal=.42; coat=1; }
                if(tag==8) color=half3(.48,.55,.62);
                if(tag==9) color=half3(.014,.018,.026);
                if(tag==10)
                {
                    color=half3(.184,.041,.013)*(.94+.17*grain);
                    height=.00032*grain;
                    smoothness=.37;
                }
                SurfaceData surface=(SurfaceData)0;
                surface.albedo=color;
                surface.metallic=metal;
                surface.smoothness=smoothness;
                surface.clearCoatMask=coat;
                surface.clearCoatSmoothness=.85;
                surface.occlusion=i.ao;
                surface.alpha=1;
                surface.normalTS=half3(0,0,1);
                InputData lightInput=(InputData)0;
                lightInput.positionWS=i.positionWS;
                lightInput.positionCS=i.pos;
                lightInput.normalWS=DetailNormal(i.positionWS,normalize(i.normal),height);
                lightInput.viewDirectionWS=GetWorldSpaceNormalizeViewDir(i.positionWS);
                lightInput.normalizedScreenSpaceUV=GetNormalizedScreenSpaceUV(i.pos);
                lightInput.shadowCoord=TransformWorldToShadowCoord(i.positionWS);
                lightInput.shadowMask=half4(1,1,1,1);
                lightInput.bakedGI=SampleSH(lightInput.normalWS);
                half4 lit=UniversalFragmentPBR(lightInput,surface);
                // The Studio panorama spans -10 to +35 degrees. Use it for
                // shell and visor reflections, keeping the actual stadium in 3D.
                if(tag==5 || tag==7)
                {
                    float3 d=reflect(-lightInput.viewDirectionWS,lightInput.normalWS);
                    float elevation=degrees(asin(clamp(d.y,-1.,1.)));
                    float2 bowlUV=float2(.5+atan2(d.x,d.z)/(2.*PI),saturate((elevation+10.)/45.));
                    half3 env=SAMPLE_TEXTURE2D_LOD(_Bowl,sampler_Bowl,bowlUV,tag==5 ? 2.0:1.0).rgb;
                    env=lerp(env,half3(.23,.42,.7),smoothstep(18.,72.,elevation));
                    env=lerp(env,half3(.044,.14,.031),smoothstep(7.,20.,-elevation));
                    half edge=1-saturate(dot(lightInput.normalWS,lightInput.viewDirectionWS));
                    half strength=tag==7 ? lerp(.04,.34,smoothstep(1.80,1.90,i.rest.y)) : .065;
                    lit.rgb+=env*(strength+.31*edge*edge*edge)*i.ao;
                }
                lit.rgb=MixFog(lit.rgb,i.fog);
                return lit;
            }
            ENDHLSL
        }
        Pass
        {
            Name "ShadowCaster"
            Tags { "LightMode"="ShadowCaster" }
            ColorMask 0
            ZWrite On
            HLSLPROGRAM
            #pragma vertex ShadowPassVertex
            #pragma fragment ShadowPassFragment
            #pragma multi_compile_vertex _ _CASTING_PUNCTUAL_LIGHT_SHADOW
            #include "Packages/com.unity.render-pipelines.universal/Shaders/ShadowCasterPass.hlsl"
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
