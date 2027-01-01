using System;
using System.IO;
using UnityEngine;
using UnityEngine.Networking;

namespace Hindsight.Data
{
    [Serializable] public class DesktopStatus
    {
        public string version,setupMessage,runtimeDownloadUrl,provider;
        public bool backendReady,analysisReady,visionRuntimeReady,visionReady,detectorReady,identityReady,videoReady;
        public long freeBytes;
    }

    public class DesktopRuntime : MonoBehaviour
    {
        public DesktopStatus Status {get;private set;}
        public string Message {get;private set;}="Connecting to local analysis…";
        public event Action Changed;
        string api;
        System.Threading.Tasks.Task<bool> startup;
        public bool IsStarting {get;private set;}
        public async Awaitable<bool> EnsureAsync(string apiBaseUrl)
        {
            if(startup==null || (startup.IsCompleted && Status?.backendReady!=true))
                startup=StartAsync(apiBaseUrl);
            return await startup;
        }
        async System.Threading.Tasks.Task<bool> StartAsync(string apiBaseUrl)
        {
            api=apiBaseUrl;
            if(await RefreshAsync())return true;
            if(!Uri.TryCreate(api,UriKind.Absolute,out var uri)||!uri.IsLoopback)return false;
            // A benchmark has its own isolated service. A delayed health check
            // must never start a second backend on the default user library.
            if(Array.IndexOf(Environment.GetCommandLineArgs(),"-hindsightBenchmark")>=0)
            {
                for(int n=0;n<8;n++)
                {
                    await Awaitable.WaitForSecondsAsync(.5f,destroyCancellationToken);
                    if(await RefreshAsync())return true;
                }
                return false;
            }
            string root=Application.platform==RuntimePlatform.OSXPlayer
                ? Path.Combine(Application.dataPath,"Resources/Backend")
                : Path.Combine(Application.dataPath,"Backend");
            string executable=Path.Combine(root,Application.platform==RuntimePlatform.WindowsPlayer?"HindsightBackend.exe":"HindsightBackend");
            if(!File.Exists(executable)){Message="Explore samples while the analysis service is offline.";Changed?.Invoke();return false;}
            try
            {
                Directory.CreateDirectory(Application.persistentDataPath);
                var info=new System.Diagnostics.ProcessStartInfo(executable){UseShellExecute=false,CreateNoWindow=true,
                    WorkingDirectory=Application.persistentDataPath,
                    Arguments="--data-dir \""+Application.persistentDataPath.Replace("\"","\\\"")+"\" --port "+uri.Port+
                    " --log-file \""+Path.Combine(Application.persistentDataPath,"backend.log").Replace("\"","\\\"")+"\""};
                // The Windows player can also update an installed service in
                // place with its native reader, without a machine-wide setting.
                string reader = Path.Combine(root,"_internal","jersey-ocr.exe");
                if (Application.platform == RuntimePlatform.WindowsPlayer && File.Exists(reader))
                    info.EnvironmentVariables["HINDSIGHT_JERSEY_OCR"] = reader;
                using var process=System.Diagnostics.Process.Start(info);
                IsStarting=true;
                Message="Starting local analysis…";Changed?.Invoke();
                // On a first launch the OS can spend tens of seconds checking the bundled libraries.
                var timer=System.Diagnostics.Stopwatch.StartNew();
                while(timer.Elapsed.TotalSeconds<120)
                {
                    await Awaitable.WaitForSecondsAsync(1,destroyCancellationToken);
                    if(await RefreshAsync())return true;
                    if(process.HasExited)
                    {
                        Debug.LogWarning($"[Hindsight] Local analysis exited with code {process.ExitCode}. See backend.log.");
                        break;
                    }
                }
            }
            catch(OperationCanceledException){return false;}
            catch(Exception e){Debug.LogWarning("[Hindsight] Backend start: "+e.Message);}
            finally{IsStarting=false;}
            Message="Analysis service could not start. Samples remain available.";Changed?.Invoke();return false;
        }

        void Offline()
        {
            Status=null;
            if(IsStarting)return;
            Message="Analysis service is offline. Reconnect or use samples.";Changed?.Invoke();
        }

        public async Awaitable<bool> RefreshAsync()
        {
            if(string.IsNullOrEmpty(api))return false;
            using var request=UnityWebRequest.Get(api+"/desktop/status");request.timeout=3;
            try
            {
                await request.SendWebRequest();
                if(request.result!=UnityWebRequest.Result.Success){Offline();return false;}
                Status=JsonUtility.FromJson<DesktopStatus>(request.downloadHandler.text);
                if(Status?.backendReady!=true)return false;
                Message=Status.setupMessage;Changed?.Invoke();return true;
            }
            catch(Exception){Offline();return false;}
        }
    }
}
