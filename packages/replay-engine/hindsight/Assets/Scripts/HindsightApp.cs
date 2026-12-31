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

        UploadBenchmark uploadBenchmark;

        void Awake()
        {
            if (unlitMaterial == null || playerPrefab == null || ballPrefab == null)
            {
                Debug.LogError("[Hindsight] Missing material or prefabs. Run Hindsight > Setup Scene in the editor.");
                enabled = false;
                return;
            }

            loader = GetComponent<PlayLoader>();
            // Set the loopback endpoint before the HUD or any data source
            // captures it. A benchmark supplies its own dedicated port.
            var args = System.Environment.GetCommandLineArgs();
            int flag = System.Array.IndexOf(args, "-hindsightPort");
            if (flag >= 0 && System.Array.IndexOf(args, "-hindsightBenchmark") < 0)
            {
                if (flag+1 >= args.Length || !ushort.TryParse(args[flag+1], out var port) || port < 1024)
                {
                    Debug.LogError("[Hindsight] Expected -hindsightPort followed by a port from 1024 to 65535.");
                    enabled = false;
                    Application.Quit(2);
                    return;
                }
                loader.UseLocalService(port);
                Debug.Log($"[Hindsight] Using local service on port {port}");
            }
            uploadBenchmark = UploadBenchmark.FromCommandLine(loader);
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
#if HINDSIGHT_TEST_MEETINGS
            await Awaitable.NextFrameAsync();
            MeetingBenchmark.Run(GetComponentInChildren<ReviewWorkspace>(true), playback);
#else
            var runtime=GetComponent<DesktopRuntime>()??gameObject.AddComponent<DesktopRuntime>();
            bool connected = await runtime.EnsureAsync(loader.ApiBaseUrl);
            if (this == null || playback.Film != null || loader.Index != null || loader.IsLoading) return;
            if (connected)
            {
                await loader.SwitchSourceAsync(PlayLoader.SourceKind.Video);
                if (this != null && uploadBenchmark != null)
                    StartCoroutine(uploadBenchmark.Run(GetComponentInChildren<ReviewWorkspace>(true),
                        GetComponentInChildren<VideoUploadPanel>(true), playback, loader));
            }
            else GetComponentInChildren<ReviewWorkspace>(true)?.OpenData();
#endif
        }

        void OnDestroy()
        {
            if (loader != null) loader.PlayLoaded -= OnPlayLoaded;
        }

        void OnPlayLoaded(PlayData play)
        {
            if (play == null) { playback.Clear(); field.SetMarkers(-1,-1); return; }
            playback.SetPlay(play);
            if(FindAnyObjectByType<ReviewWorkspace>()?.IsNavigationOpen==true)playback.Scrub(playback.CurrentFrame);
            field.SetMarkers(play.lineOfScrimmage, play.firstDownLine);
            cameras.SetTarget(playback.Ball.transform);
        }
    }
}
