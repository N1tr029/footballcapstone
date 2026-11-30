using System.IO;
using UnityEditor;
using UnityEngine;
using Hindsight.Field;

namespace Hindsight.EditorTools
{
    public static class StadiumSetup
    {
        const string Root="Assets/Art/Environment/FootballStadium";
        const string Prefab="Assets/Prefabs/Stadium.prefab";
        public static GameObject LoadOrBuild()
        {
            var existing=AssetDatabase.LoadAssetAtPath<GameObject>(Prefab);
            if(existing!=null)return existing;
            var model=AssetDatabase.LoadAssetAtPath<GameObject>(Root+"/Stadium.obj");
            if(model==null)throw new FileNotFoundException("Run scripts/prepare_stadium.py before building the application.");
            var root=new GameObject("Football stadium");
            var structure=Object.Instantiate(model,root.transform);
            var renderers=structure.GetComponentsInChildren<Renderer>();
            var bounds=renderers[0].bounds;foreach(var renderer in renderers)bounds.Encapsulate(renderer.bounds);
            structure.transform.position+=new Vector3(60-bounds.center.x,-bounds.min.y,160f/6-bounds.center.z);
            Debug.Log("[Hindsight] Imported stadium bounds: "+bounds+"; centering offset "+structure.transform.position);
            string folder=Root+"/Materials";HindsightSetup.EnsureFolder(folder);
            foreach(var renderer in root.GetComponentsInChildren<Renderer>())
            {
                var originals=renderer.sharedMaterials;var materials=new Material[originals.Length];
                for(int i=0;i<originals.Length;i++)
                {
                    var original=originals[i];string name=original!=null?original.name:"Concrete";
                    string path=folder+"/"+name.Replace('/','_')+".mat";
                    var material=AssetDatabase.LoadAssetAtPath<Material>(path);
                    if(material==null)
                    {
                        material=new Material(Shader.Find("Universal Render Pipeline/Lit")){name=name};
                        if(original!=null){material.mainTexture=original.mainTexture;material.color=original.color;}
                        material.SetFloat("_Smoothness",name.ToLowerInvariant().Contains("glass") ? .65f : .15f);
                        AssetDatabase.CreateAsset(material,path);
                    }
                    materials[i]=material;
                }
                renderer.sharedMaterials=materials;renderer.receiveShadows=true;
            }
            var sky=new Material(Shader.Find("Skybox/Procedural")){name="Afternoon sky"};
            sky.SetFloat("_SunSize",.035f);sky.SetFloat("_AtmosphereThickness",.8f);
            AssetDatabase.CreateAsset(sky,Root+"/AfternoonSky.mat");
            var environment=root.AddComponent<StadiumEnvironment>();var serialized=new SerializedObject(environment);
            serialized.FindProperty("sky").objectReferenceValue=sky;serialized.ApplyModifiedPropertiesWithoutUndo();
            return HindsightSetup.SavePrefab(root,Prefab);
        }

        public static Material Turf()
        {
            string path=Root+"/Turf.mat";var material=AssetDatabase.LoadAssetAtPath<Material>(path);
            if(material!=null){material.EnableKeyword("_EMISSION");material.SetColor("_EmissionColor",new Color(.35f,.35f,.35f));return material;}
            var texture=new Texture2D(128,128,TextureFormat.RGB24,true){name="Procedural grass",wrapMode=TextureWrapMode.Repeat};
            var random=new System.Random(615);var pixels=new Color[128*128];
            for(int y=0;y<128;y++)for(int x=0;x<128;x++)
            {
                float blade=(float)random.NextDouble()*.13f+Mathf.PerlinNoise(x*.6f,y*.13f)*.15f+.72f;
                pixels[y*128+x]=new Color(blade,blade,blade);
            }
            texture.SetPixels(pixels);texture.Apply(true,true);AssetDatabase.CreateAsset(texture,Root+"/ProceduralGrass.asset");
            material=new Material(Shader.Find("Universal Render Pipeline/Lit")){name="Football turf",mainTexture=texture,color=Color.white};
            material.EnableKeyword("_EMISSION");material.SetColor("_EmissionColor",new Color(.35f,.35f,.35f));
            material.SetFloat("_Smoothness",.05f);AssetDatabase.CreateAsset(material,path);return material;
        }
    }
}
