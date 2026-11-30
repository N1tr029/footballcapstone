using Hindsight.Cameras;
using Hindsight.Data;
using Hindsight.Field;
using Hindsight.Playback;
using Hindsight.UI;
using UnityEngine;

namespace Hindsight
{
    /// <summary>
    /// Composition root. Put this on one GameObject in the scene (Hindsight > Setup Scene
    /// does it for you); it builds the field, cameras, HUD, and wires playback to the loader.
    /// </summary>
    [RequireComponent(typeof(PlayLoader), typeof(PlaybackController), typeof(FieldBuilder))]
    [RequireComponent(typeof(CameraRig), typeof(PlaybackInput), typeof(PlaybackHud))]
    public class HindsightApp : MonoBehaviour
    {
        [Tooltip("URP Unlit material; field colors are instanced from it.")]
        [SerializeField] Material unlitMaterial;
        [SerializeField] PlayerView playerPrefab;
        [SerializeField] BallView ballPrefab;
        [Tooltip("Optional: placed on both end lines.")]
        [SerializeField] GameObject goalPostPrefab;
        [SerializeField] GameObject stadiumPrefab;

        PlayLoader loader;
        PlaybackController playback;
        FieldBuilder field;
        CameraRig cameras;

        void Awake()
        {
            if (unlitMaterial == null || playerPrefab == null || ballPrefab == null)
            {
                Debug.LogError("[Hindsight] Missing material or prefabs. Run Hindsight > Setup Scene in the editor.");
                enabled = false;
                return;
            }

            loader = GetComponent<PlayLoader>();
            playback = GetComponent<PlaybackController>();
            field = GetComponent<FieldBuilder>();
            cameras = GetComponent<CameraRig>();

            Application.targetFrameRate=60;
            if(stadiumPrefab!=null)Instantiate(stadiumPrefab,transform);

            field.Build(unlitMaterial, goalPostPrefab);
            cameras.Build(playback);
            playback.Configure(playerPrefab, ballPrefab);
            GetComponent<PlaybackInput>().Init(playback, loader, cameras);
            GetComponent<PlaybackHud>().Init(playback, loader, cameras);

            loader.PlayLoaded += OnPlayLoaded;
        }

        async void Start()
        {
            if (!enabled) return;
            var runtime=GetComponent<DesktopRuntime>()??gameObject.AddComponent<DesktopRuntime>();
            if(await runtime.EnsureAsync(loader.ApiBaseUrl))
                if(loader.Index==null&&!loader.IsLoading)await loader.SwitchSourceAsync(PlayLoader.SourceKind.Video);
        }

        void OnDestroy()
        {
            if (loader != null) loader.PlayLoaded -= OnPlayLoaded;
        }

        void OnPlayLoaded(PlayData play)
        {
            if (play == null) { playback.Clear(); field.SetMarkers(0,0); return; }
            playback.SetPlay(play);
            if(FindAnyObjectByType<ReviewWorkspace>()?.IsNavigationOpen==true)playback.Scrub(playback.CurrentFrame);
            field.SetMarkers(play.lineOfScrimmage, play.firstDownLine);
            cameras.SetTarget(playback.Ball.transform);

        }
    }
}
