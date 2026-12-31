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
                // Slightly enlarge chest and back prints when viewed from
                // the pocket. Keep sleeve prints within their own panels.
                float distanceToEye=length(_WorldSpaceCameraPos-i.positionWS);
                float distant=smoothstep(7.,18.,distanceToEye);
                float printScale=1+.105*distant*(1-smoothstep(.20,.31,abs(i.rest.x)));
                uv=float2(uv.x,(uv.y-1.4215))/printScale+float2(0,1.4215);
                float column=uv.x/.146+(_Number>=10 ? 1:.5);
                float digit=(_Number>=10 && column<1) ? floor(_Number/10):fmod(_Number,10);
                float2 st=float2((digit+frac(column))*.1,(uv.y-1.295)/.253);
                float2 grad=uv*float2(.1/.146,1/.253);
                float mipScale=lerp(1.,.74,distant);
                half ink=SAMPLE_TEXTURE2D_GRAD(_Digits,sampler_Digits,st,ddx(grad)*mipScale,ddy(grad)*mipScale).r;
                ink=lerp(ink,smoothstep(.094,.58,ink),distant);
                if (column<=0 || column>=(_Number>=10 ? 2:1) || st.y<=0 || st.y>=1 || i.cloth.w<.65 || _Number<0)
                    ink=0;

                // Filter each scale of the knit separately. Mesh openings
                // remain visible after the individual threads disappear.
                float2 fabric=float2(i.rest.x+.8*i.rest.z,i.rest.y+.2*i.rest.z);
                float footprint=length(fwidth(fabric));
                float fine=1-smoothstep(.0011,.0021,footprint);
                float weave=sin(fabric.x*1560)*sin(fabric.y*1680)*fine;
                float2 cell=fabric*float2(103,123);
                float pixelWidth=length(fwidth(cell));
                cell.x+=frac(.5*floor(cell.y));
                float hole=(1-smoothstep(.095,.26,length(frac(cell)-.5)))*(1-smoothstep(.29,.66,pixelWidth));
                hole*=smoothstep(1.08,1.24,i.rest.y);
                float2 pebble=frac(uv*225)-.5;
                float grain=saturate(1-4*dot(pebble,pebble))*(1-smoothstep(.22,.58,length(fwidth(uv))*225));
                // The shell decals and helmet stripes use the team's trim
                // and white fabric swatches, but share the lacquer finish.
                bool shell=tag==5 || ((tag==1 || tag==3) && i.rest.y>1.75 && abs(i.rest.x)<.19);
                half3 color=_Jersey.rgb;
                half smoothness=.27, metal=0, coat=0;
                float height=0;
                if(tag==0)
                {
                    color=lerp(color*(1+.07*weave-.48*hole),_Ink.rgb,ink);
                    smoothness=lerp(.29-.08*hole,.34,ink);
                    height=(.00010*weave-.00029*hole)*(1-ink)+.00027*ink;
                }
                if(tag==1) { color=_Trim.rgb; smoothness=.39; }
                if(tag==2) { color=half3(.008,.011,.018); smoothness=.45; }
                if(tag==3) { color=(i.rest.y>.43 && i.rest.y<1.13 && abs(i.rest.x)<.29 ? _Pants.rgb : half3(.82,.86,.92))*(1+.05*weave); height=.00008*weave; }
                if(tag==4) { color=_Skin.rgb; smoothness=.44+.04*weave; }
                if(tag==5) color=_Helmet.rgb;
                if(shell) { smoothness=.68; metal=.075; coat=.83; height=0; }
                if(tag==6) { color=half3(.28,.31,.36); smoothness=.65; metal=.7; }
                if(tag==7) { color=half3(.009,.024,.052); smoothness=.89; metal=.42; coat=1; }
                if(tag==8) color=half3(.48,.55,.62);
                if(tag==9) color=half3(.014,.018,.026);
                if(tag==10)
                {
                    color=half3(.184,.041,.013)*(.94+.17*grain);
                    height=.00032*grain;
                    smoothness=.37;
                }
                float3 n=DetailNormal(i.positionWS,normalize(i.normal),height);
                // Fade needle-like specular highlights as curved surfaces
                // (especially the face cage) approach subpixel coverage.
                float3 nx=ddx(i.normal), ny=ddy(i.normal);
                half variance=saturate(.75*(dot(nx,nx)+dot(ny,ny)));
                SurfaceData surface=(SurfaceData)0;
                surface.albedo=color;
                surface.metallic=metal;
                surface.smoothness=smoothness*(1-.37*variance);
                surface.clearCoatMask=coat;
                surface.clearCoatSmoothness=.81-.36*variance;
                surface.occlusion=i.ao;
                surface.alpha=1;
                surface.normalTS=half3(0,0,1);
                InputData lightInput=(InputData)0;
                lightInput.positionWS=i.positionWS;
                lightInput.positionCS=i.pos;
                lightInput.normalWS=n;
                lightInput.viewDirectionWS=GetWorldSpaceNormalizeViewDir(i.positionWS);
                lightInput.normalizedScreenSpaceUV=GetNormalizedScreenSpaceUV(i.pos);
                lightInput.shadowCoord=TransformWorldToShadowCoord(i.positionWS);
                lightInput.shadowMask=half4(1,1,1,1);
                // Broad diffuse fill from the stadium and reflected grass.
                // It follows the albedo and baked occlusion, so the shaded
                // player still reads as the observed kit against the field.
                Light sun=GetMainLight();
                half day=saturate(dot(sun.color,half3(.18,.5,.07)));
                half elevationFill=saturate(.5+.5*n.y);
                half unlit=1-saturate(dot(n,sun.direction));
                half3 bounce=lerp(half3(.095,.135,.074),half3(.19,.23,.29),elevationFill);
                lightInput.bakedGI=SampleSH(n)+day*bounce*(.32+.68*unlit);
                half4 lit=UniversalFragmentPBR(lightInput,surface);
                half facing=saturate(dot(n,lightInput.viewDirectionWS));
                half edge=1-facing;
                if(tag==4)
                {
                    // Soft transmission around the edge of the helmet's
                    // shadow, plus warm diffuse return under the face cage.
                    half face=smoothstep(1.64,1.80,i.rest.y);
                    half wrap=saturate(.62+.38*dot(n,sun.direction));
                    lit.rgb+=color*half3(.33,.24,.19)*day*i.ao*wrap*(.55+face);
                }
                if(!shell && (tag==0 || tag==1 || tag==3))
                {
                    // Short fibres catch light across the shoulders and
                    // knees. Screen-printed lettering has less cloth sheen.
                    half nap=edge*edge*(.35+.65*elevationFill)*(1-.7*ink);
                    lit.rgb+=day*i.ao*nap*(.027+.11*sqrt(max(color,0)));
                    // Preserve the silhouette of soft pads against dark
                    // uniforms and separate overlapping players in shade.
                    half rim=pow(edge,3)*smoothstep(-.28,.48,n.y)*i.ao;
                    lit.rgb+=day*rim*half3(.045,.061,.084)*(1-.8*ink);
                }
                // The Studio panorama spans -10 to +35 degrees. Use it for
                // shell and visor reflections, keeping the actual stadium in 3D.
                if(shell || tag==7)
                {
                    float3 d=reflect(-lightInput.viewDirectionWS,n);
                    float elevation=degrees(asin(clamp(d.y,-1.,1.)));
                    float2 bowlUV=float2(.5+atan2(d.x,d.z)/(2.*PI),saturate((elevation+10.)/45.));
                    half mip=(shell ? 1.85 : 1.1)+4.5*variance;
                    half3 env=SAMPLE_TEXTURE2D_LOD(_Bowl,sampler_Bowl,bowlUV,mip).rgb;
                    env=lerp(env,half3(.33,.52,.78),smoothstep(18.,62.,elevation));
                    env=lerp(env,half3(.044,.14,.031),smoothstep(7.,20.,-elevation));
                    half strength=tag==7 ? lerp(.04,.27,smoothstep(1.80,1.90,i.rest.y)) : .14;
                    lit.rgb+=env*(strength+.38*edge*edge*edge)*i.ao*day;
                }
                // Roll off highlights as one RGB triplet to retain hue and
                // the wrinkles of white uniforms on an SDR replay surface.
                half peak=max(lit.r,max(lit.g,lit.b));
                half high=max(0,peak-.60);
                lit.rgb*=min(1,(.60+high/(1+2.6*high))/max(.001,peak));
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
