using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using Hindsight.Data;
using TMPro;
using UnityEngine;
using UnityEngine.Networking;
using UnityEngine.UI;

namespace Hindsight.UI
{
    /// <summary>Upload footage, follow its automatic analysis, and open the resulting replay.</summary>
    public class VideoUploadPanel : MonoBehaviour
    {
        PlayLoader loader;
        GameObject panel;
        TextMeshProUGUI message;
        Button choose;
        public bool IsBusy { get; private set; }
        public string Status { get; private set; }
        bool destroyed;

#if UNITY_STANDALONE_OSX && !UNITY_EDITOR
        [DllImport("HindsightFilePicker")] static extern IntPtr HindsightChooseVideo();
        [DllImport("HindsightFilePicker")] static extern void HindsightFreePath(IntPtr path);
#endif

        public void Init(PlayLoader playLoader)
        {
            loader = playLoader;
            Build();
            panel.SetActive(false);
        }

        public void Toggle()
        {
            panel.SetActive(!panel.activeSelf);
            if (panel.activeSelf) transform.SetAsLastSibling();
        }

        void OnDestroy() => destroyed = true;

        void PickVideo()
        {
            string path = null;
#if UNITY_EDITOR
            path = UnityEditor.EditorUtility.OpenFilePanelWithFilters("Upload football footage", "", new[] { "Video", "mp4,mov,m4v,avi,mkv" });
#elif UNITY_STANDALONE_OSX
            IntPtr result = HindsightChooseVideo();
            if (result != IntPtr.Zero)
            {
                path = Marshal.PtrToStringUTF8(result);
                HindsightFreePath(result);
            }
#else
            SetStatus("Upload from the Mac desktop app. Film examples remain available on this platform.");
#endif
            if (!string.IsNullOrEmpty(path)) Upload(path);
        }

        async void Upload(string path)
        {
            if (IsBusy) return;
            IsBusy = true;
            choose.interactable = false;
            try
            {
                SetStatus("Reading selected video…");
                byte[] bytes;
                using (var read = UnityWebRequest.Get(new Uri(path).AbsoluteUri))
                {
                    await read.SendWebRequest();
                    Check(read);
                    bytes = read.downloadHandler.data;
                }
                var form = new List<IMultipartFormSection>
                {
                    new MultipartFormFileSection("file", bytes, System.IO.Path.GetFileName(path), "application/octet-stream"),
                    new MultipartFormDataSection("autoAnalyze", "true"),
                };
                SetStatus("Uploading video…");
                string ticket;
                using (var request = UnityWebRequest.Post(loader.ApiBaseUrl + "/video/uploads", form))
                {
                    var operation = request.SendWebRequest();
                    while (!operation.isDone && !destroyed)
                    {
                        SetStatus($"Uploading video… {Mathf.Max(0f, request.uploadProgress):P0}");
                        await Awaitable.NextFrameAsync(destroyCancellationToken);
                    }
                    Check(request);
                    ticket = JsonUtility.FromJson<UploadResponse>(request.downloadHandler.text)?.analysisJobId;
                }
                bytes = null;
                if (string.IsNullOrEmpty(ticket)) throw new Exception("The API returned no automatic-analysis job.");
                SetStatus("Finding plays and starting automatic tracking… You can hide this window while it runs.");
                await Poll(ticket);
            }
            catch (OperationCanceledException) { }
            catch (Exception error) { if (!destroyed) SetStatus("Could not finish: " + error.Message); }
            finally
            {
                IsBusy = false;
                if (!destroyed) choose.interactable = true;
            }
        }

        async Awaitable Poll(string ticket)
        {
            while (!destroyed)
            {
                Job job;
                using (var request = UnityWebRequest.Get(loader.ApiBaseUrl + "/video/jobs/" + UnityWebRequest.EscapeURL(ticket)))
                {
                    await request.SendWebRequest();
                    Check(request);
                    job = JsonUtility.FromJson<Job>(request.downloadHandler.text);
                }
                if (job == null) throw new Exception("The API returned an empty job.");
                if (job.state == "failed") throw new Exception(job.error ?? "Automatic analysis failed.");
                if (job.state == "done")
                {
                    ResultPlay playable = Array.Find(job.result?.plays ?? Array.Empty<ResultPlay>(), p => p.hasTrack);
                    if (playable == null)
                    {
                        var reasons = new List<string>();
                        foreach (var play in job.result?.plays ?? Array.Empty<ResultPlay>())
                            reasons.AddRange(play.problems ?? Array.Empty<string>());
                        throw new Exception(reasons.Count > 0 ? string.Join("; ", reasons) : "No field shot could be tracked from this video.");
                    }
                    await loader.OpenUploadedClipAsync(playable.clip);
                    SetStatus(playable.analysisReady
                        ? "Replay ready. Choose Suggested to run the model review."
                        : "Replay ready. The clip lacks enough evidence for a model review; the replay lists the reasons.");
                    return;
                }
                SetStatus(job.progress?.message ?? "Analysis queued or running…");
                await Awaitable.WaitForSecondsAsync(2f, destroyCancellationToken);
            }
        }

        static void Check(UnityWebRequest request)
        {
            if (request.result != UnityWebRequest.Result.Success)
                throw new Exception($"{request.error}. {request.downloadHandler?.text}");
        }

        void SetStatus(string value)
        {
            Status = value;
            message.text = value;
        }

        void Build()
        {
            panel = new GameObject("Upload video", typeof(RectTransform));
            panel.transform.SetParent(transform, false);
            var rect = (RectTransform)panel.transform;
            rect.anchorMin = Vector2.zero; rect.anchorMax = Vector2.one;
            rect.offsetMin = rect.offsetMax = Vector2.zero;
            panel.AddComponent<Image>().color = UiStyle.Scrim;
            var box = new GameObject("Panel", typeof(RectTransform)).GetComponent<RectTransform>();
            box.SetParent(rect, false);
            box.anchorMin = box.anchorMax = new Vector2(.5f, .5f);
            box.sizeDelta = new Vector2(640f, 320f);
            box.gameObject.AddComponent<Image>().color = UiStyle.ModalPanel;
            Label(box, "Upload football video", 26, new Vector2(24, -20), new Vector2(592, 44));
            message = Label(box, "Choose a short field-view clip. Tracking and backward recovery run automatically.\n\n" +
                "Close views and obstructed footage may lack usable field coordinates or pass evidence.",
                21, new Vector2(24, -76), new Vector2(592, 150));
            choose = Button(box, "Choose video…", new Vector2(24, -258), PickVideo);
            Button(box, "Hide", new Vector2(436, -258), Toggle);
        }

        static TextMeshProUGUI Label(Transform parent, string value, float size, Vector2 at, Vector2 dimensions)
        {
            var go = new GameObject(value, typeof(RectTransform)); go.transform.SetParent(parent, false);
            var r = (RectTransform)go.transform; r.anchorMin = r.anchorMax = r.pivot = new Vector2(0, 1);
            r.anchoredPosition = at; r.sizeDelta = dimensions;
            var text = go.AddComponent<TextMeshProUGUI>(); text.text = value; text.fontSize = size;
            text.color = UiStyle.Text; text.raycastTarget = false;
            return text;
        }

        static Button Button(Transform parent, string title, Vector2 at, UnityEngine.Events.UnityAction action)
        {
            var go = new GameObject(title, typeof(RectTransform)); go.transform.SetParent(parent, false);
            var r = (RectTransform)go.transform; r.anchorMin = r.anchorMax = r.pivot = new Vector2(0, 1);
            r.anchoredPosition = at; r.sizeDelta = new Vector2(180, 42);
            go.AddComponent<Image>().color = UiStyle.ActiveFill;
            var button = go.AddComponent<Button>(); button.onClick.AddListener(action);
            var text = Label(go.transform, title, 21, Vector2.zero, r.sizeDelta);
            text.alignment = TextAlignmentOptions.Center;
            return button;
        }

        [Serializable] class UploadResponse { public string analysisJobId; }
        [Serializable] class Job { public string state; public string error; public Progress progress; public Result result; }
        [Serializable] class Progress { public string stage; public string message; }
        [Serializable] class Result { public ResultPlay[] plays; }
        [Serializable] class ResultPlay { public string clip; public bool hasTrack; public bool analysisReady; public string[] problems; }
    }
}
