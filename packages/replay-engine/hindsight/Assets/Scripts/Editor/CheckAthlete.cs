using System.IO;
using Hindsight.Data;
using Hindsight.Playback;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace Hindsight.EditorTools
{
    // Runs the production roster, contact and ball paths without touching
    // the user's open scene. Suitable for -executeMethod in batch mode.
    public static class CheckAthlete
    {
        [MenuItem("Hindsight/Validate player assets")]
        public static void Run()
        {
            foreach (string resource in new[] {"Athlete","Footprint","Turf","Clippings"})
            {
                var shader=Resources.Load<Shader>("Hindsight/"+resource);
                if (!shader || !shader.isSupported || ShaderUtil.ShaderHasError(shader))
                    throw new InvalidDataException("Failed shader import for "+resource);
            }
            if (!Resources.Load<Texture2D>("Hindsight/Digits"))
                throw new InvalidDataException("Missing jersey atlas");
            var player=AssetDatabase.LoadAssetAtPath<GameObject>("Assets/Prefabs/PlayerAnimated.prefab").GetComponent<PlayerView>();
            var ball=AssetDatabase.LoadAssetAtPath<GameObject>("Assets/Prefabs/BallModel.prefab").GetComponent<BallView>();
            var preview=EditorSceneManager.NewPreviewScene();
            var baked=new Mesh();
            try
            {
                var root=new GameObject("Hindsight asset validation");
                SceneManager.MoveGameObjectToScene(root,preview);
                var controller=root.AddComponent<PlaybackController>();
                controller.Configure(player,ball);
                foreach (var id in new[]{"2022090800_1009","2022090800_1030"})
                {
                    var file=Path.Combine(Application.streamingAssetsPath,"plays",id+".json");
                    controller.SetPlay(JsonUtility.FromJson<PlayData>(File.ReadAllText(file)));
                    var timeline=controller.Timeline;
                    if(controller.Players.Count!=22) throw new InvalidDataException("Expected 22 players");
                    foreach(float frame in new[]{0f,timeline.SnapIndex,timeline.SnapIndex+9.5f,
                                timeline.Throw.Start,timeline.Throw.End,timeline.LastFrame})
                    {
                        controller.SeekFrame(frame);
                        var leather=controller.Ball.transform.Find("Four panel football");
                        if(!leather || leather.GetComponent<MeshFilter>().sharedMesh.vertexCount<1000 ||
                            !(Vector3.Distance(leather.position,controller.Ball.transform.position)<3))
                            throw new InvalidDataException($"Invalid ball on {id} at {frame}");
                        foreach(var view in controller.Players)
                        {
                            var skin=view.GetComponentInChildren<SkinnedMeshRenderer>();
                            if(!skin || skin.bones.Length!=21 || !skin.sharedMaterial)
                                throw new InvalidDataException("Incomplete athlete rig");
                            skin.BakeMesh(baked);
                            baked.RecalculateBounds();
                            if(baked.vertexCount<8000 || !(baked.bounds.size.y>(view.IsFallen ? .32f : 1f) && baked.bounds.size.y<3))
                                throw new InvalidDataException($"Invalid skin for {view.name} on {id} at {frame}");
                        }
                    }
                }
                Debug.Log("Validated the player and field shaders, the football and two full rosters.");
            }
            finally
            {
                EditorSceneManager.ClosePreviewScene(preview);
                Object.DestroyImmediate(baked);
            }
        }
    }
}
