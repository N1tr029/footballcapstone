using Hindsight.Data;
using Hindsight.Playback;
using System;
using System.IO;
using TMPro;
using UnityEngine;
using UnityEngine.Networking;
using UnityEngine.UI;
using UnityEngine.Video;

namespace Hindsight.UI
{
    /// <summary>Native footage shares the replay clock. Only the decoded frame confirms a seek.</summary>
    public sealed class SourcePreview : MonoBehaviour
    {
        public enum Layout { Footage, Split, Replay }
        public Layout Mode { get; private set; } = Layout.Replay;
        public bool Failed => failed;
        public bool Available => !string.IsNullOrEmpty(source);
        public double PresentedTime { get; private set; } = -1;
        public double TargetTime
        {
            get
            {
                var t = playback.Timeline;
                if (original != null && playback.CanPlay) return playback.CurrentFrame / playback.FrameRate;
                if (mapping == null || t == null) return 0;
                double time = PreviewSnap + (playback.CurrentFrame - t.SnapIndex) / t.FrameRate;
                double last = reader != null ? reader.Length - 1 / Math.Max(1,reader.Rate) :
                    video.frameRate > 0 ? video.length - 1 / video.frameRate : video.length - .05;
                return Math.Clamp(time, 0, Math.Max(0, last));
            }
        }

        PlayLoader loader;
        PlaybackController playback;
        SourceVideo mapping;
        OriginalFilm original;
        string fullVideoId, directPath;
        // Only a full recording shares the teaching playlist's source clock.
        // A trimmed synchronized preview has its own origin.
        public string RecordingPath => (original != null || fullVideoId != null) ? directPath ?? localFile : null;
        double PreviewSnap => mapping.snapSeconds + (fullVideoId == null ? 0 : mapping.startSeconds);
        RectTransform panel, picture;
        public RectTransform Picture => picture;
        FilmFollow follow;
        FilmRead highlighted;
        RectTransform defender;
        internal bool HighlightVisible => defender!=null && defender.gameObject.activeInHierarchy;
        internal void Highlight(FilmRead read)
        {
            highlighted=read;
            if(defender!=null)defender.gameObject.SetActive(false);
        }
        void DrawRead()
        {
            if(highlighted==null)return;
            var read=highlighted;
            if(read.marks==null || read.fps<=0 || follow.Active || (original==null && mapping==null))
            {Highlight(null);return;}
            // Match the frame actually presented by the decoder. Never leave
            // the previous defender on screen across a seek or a missing box.
            double source=original!=null ? PresentedTime*read.fps :
                read.snapSourceFrame+(PresentedTime-PreviewSnap)*read.fps;
            var hit=Array.Find(read.marks,m=>Math.Abs(source-m.frame)<.049*read.fps);
            bool show=image.enabled && hit?.box?.Length==4 && Math.Abs(TargetTime-PresentedTime)<.08;
            if(!show)
            {
                if(defender!=null)defender.gameObject.SetActive(false);
                return;
            }
            if(defender==null)defender=FilmFollow.NewOutline(picture,"Defensive read");
            var b=hit.box;
            defender.anchorMin=new Vector2(b[0],1-b[3]);
            defender.anchorMax=new Vector2(b[2],1-b[1]);
            defender.offsetMin=defender.offsetMax=Vector2.zero;
            defender.gameObject.SetActive(true);
        }

        internal bool FilmOnly => follow.Active;
        internal bool ShowingObservation => follow.Visible;
        internal void OpenShot(string clip, int start, int stop, bool showPeople)
        {
            string url = loader.ApiBaseUrl + "/video/clips/" + UnityWebRequest.EscapeURL(clip) + "/film-tracks";
            StartCoroutine(follow.Open(url, start, stop, showPeople));
        }
        VideoPlayer video;
        LocalVideoReader reader;
        Texture2D decoded;
        // Keep only the other angle of this teaching rep. Its bounded
        // decoder sleeps once its five-frame queue fills.
        LocalVideoReader parked;
        Texture2D parkedImage;
        string parkedPath;
        double parkedTime;
        void ReleaseAngle()
        {
            parked?.Dispose();
            parked = null;
            if (parkedImage) Destroy(parkedImage);
            parkedImage = null;
            parkedPath = null;
        }
        bool decoderError;
        float readStarted;
        RawImage image;
        RenderTexture texture;
        TextMeshProUGUI message, clock, title, status;
        Button retry;
        string source, localFile;
        bool seeking, loading, failed;
        bool sampledTurf;
        float seekStarted, prepareStarted;
        int version;
        UnityWebRequest download;
        Layout preferred = Layout.Split;

        public void Init(PlayLoader l, PlaybackController p)
        {
            loader = l;
            playback = p;
            panel = ReviewUi.Panel(transform, "Original footage", 0, 0, 0, 0, new Color32(6, 13, 20, 255));
            panel.GetComponent<Image>().sprite = null;
            panel.gameObject.AddComponent<NavCell>().Clicked = () => { if (!failed) playback.TogglePlay(); };
            picture = ReviewUi.Rect(panel, "Source image", 0, 0, 0, 0);
            picture.anchorMin = picture.anchorMax = picture.pivot = Vector2.one * .5f;
            image = picture.gameObject.AddComponent<RawImage>();
            image.raycastTarget = false;
            image.enabled = false;
            title = ReviewUi.Text(panel, "<b>ORIGINAL FOOTAGE</b>", 20, 14, 226, 28, 18, ReviewUi.Mint);
            clock = ReviewUi.Text(panel, "", 0, 0, 280, 28, 18);
            clock.rectTransform.anchorMin = clock.rectTransform.anchorMax = clock.rectTransform.pivot = Vector2.one;
            clock.rectTransform.anchoredPosition = new Vector2(-20, -14);
            clock.alignment = TextAlignmentOptions.TopRight;
            status = ReviewUi.Text(panel, "", 0, 0, 0, 28, 17, UiStyle.TextMuted);
            status.rectTransform.anchorMin = status.rectTransform.pivot = Vector2.zero;
            status.rectTransform.anchorMax = Vector2.right;
            status.rectTransform.anchoredPosition = new Vector2(20, 10);
            status.rectTransform.sizeDelta = new Vector2(-40, 28);
            message = ReviewUi.Text(panel, "", 0, 0, 410, 110, 22);
            message.alignment = TextAlignmentOptions.Center;
            message.rectTransform.anchorMin = message.rectTransform.anchorMax = message.rectTransform.pivot = Vector2.one * .5f;
            retry = ReviewUi.Button(panel, "Retry footage", 0, 0, 210, 46, () => SetLayout(Mode));
            var r = (RectTransform)retry.transform;
            r.anchorMin = r.anchorMax = r.pivot = Vector2.one * .5f;
            r.anchoredPosition = new Vector2(0, -76);
            retry.gameObject.SetActive(false);

            follow = new FilmFollow(this, playback, picture, panel);
            video = gameObject.AddComponent<VideoPlayer>();
            video.playOnAwake = false;
            video.source = VideoSource.Url;
            video.renderMode = VideoRenderMode.RenderTexture;
            video.aspectRatio = VideoAspectRatio.Stretch;
            video.audioOutputMode = VideoAudioOutputMode.None;
            video.waitForFirstFrame = true;
            video.sendFrameReadyEvents = true;
            video.errorReceived += OnError;
            video.prepareCompleted += Prepared;
            video.frameReady += Presented;
            loader.PlayLoaded += OnPlay;
            panel.gameObject.SetActive(false);
        }

        public void OpenFilm(OriginalFilm film)
        {
            loader.SelectFootage();
            // The matching upload already has the full source open in split
            // view. Return to its own clock without tearing down the decoder,
            // texture and native callbacks between two adjacent rep checks.
            if (!film.AngleSwitch && !failed && !loading && !decoderError && reader==null &&
                !string.IsNullOrEmpty(film.Id) && film.Id==fullVideoId && video.isPrepared &&
                !string.IsNullOrEmpty(directPath) && directPath==film.LocalPath)
            {
                Highlight(null);
                follow.Clear();
                ReleaseAngle();
                original=film;
                mapping=null;
                fullVideoId=null;
                PresentedTime=-1;
                image.enabled=false;
                seeking=false;
                playback.OpenFilm(film);
                SetLayout(Layout.Footage,false);
                Prepared(video);
                return;
            }
            LocalVideoReader resume = null;
            Texture2D picture = null;
            double seconds = -1;
            if (film.AngleSwitch && parked != null && !parked.Failed &&
                parkedPath == film.LocalPath && File.Exists(parkedPath))
            {
                resume = parked;
                picture = parkedImage;
                seconds = parkedTime;
                parked = null;
                parkedImage = null;
            }
            ReleaseAngle();
            if (film.AngleSwitch && reader != null && !reader.Failed && !loading &&
                decoded && !string.IsNullOrEmpty(directPath) && PresentedTime >= 0)
            {
                parked = reader;
                parkedImage = decoded;
                parkedPath = directPath;
                parkedTime = PresentedTime;
                reader = null;
                decoded = null;
                image.texture = texture;
            }
            original = film;
            mapping = null;
            ResetSource(film.LocalPath ?? film.Url);
            playback.OpenFilm(film);
            if (resume != null)
            {
                reader = resume;
                decoded = picture;
                directPath = film.LocalPath;
                image.texture = decoded;
                playback.FilmPrepared(reader.Rate, (float)Math.Round(reader.Length*reader.Rate)-1);
                if (Math.Abs(seconds-TargetTime) < .51/reader.Rate)
                {
                    PresentedTime = seconds;
                    image.enabled = true;
                    message.gameObject.SetActive(false);
                }
                else
                {
                    message.gameObject.SetActive(true);
                    message.text = "Syncing footage…";
                }
            }
            SetLayout(Layout.Footage, false);
        }

        void OnPlay(PlayData play)
        {
            ReleaseAngle();
            Highlight(null);
            follow.Clear();
            mapping = play?.sourceVideo;
            if (play != null && string.IsNullOrEmpty(mapping?.url))
                mapping = loader.CurrentOriginalPlay?.sourceVideo;
            bool enteringReplay = original != null && !string.IsNullOrEmpty(original.Id) && original.Id == mapping?.videoId;
            original = null;
            string next = mapping?.url;
            // Keep the native decoder and full recording on the matching
            // handoff. A standalone replay instead uses the trimmed preview.
            if (enteringReplay && (video.isPrepared || reader != null) && !failed) fullVideoId = mapping.videoId;
            if (fullVideoId != null && fullVideoId == mapping?.videoId) seeking = false;
            else if (next != source) ResetSource(next);
            // A coaching alternative must always be visibly separate from its evidence.
            var layout = (play?.simulated == true || play?.suggested == true) && preferred == Layout.Footage
                ? Layout.Split : preferred;
            SetLayout(Available ? (enteringReplay ? Layout.Split : layout) : Layout.Replay, false);
        }

        void ResetSource(string next)
        {
            Highlight(null);
            follow.Clear();
            version++;
            download?.Abort();
            download = null;
            source = next;
            directPath = null;
            fullVideoId = null;
            sampledTurf = false;
            ReleaseReader();
            playback.GetComponent<Hindsight.Field.FieldBuilder>()?.SetFilmTurf(null);
            video.Stop();
            DeleteLocal();
            seeking = loading = failed = false;
            PresentedTime = -1;
            image.enabled = false;
        }

        public void SetLayout(Layout layout, bool remember = true)
        {
            if (original != null) { layout = Layout.Footage; remember = false; }
            if (!Available) layout = Layout.Replay;
            if (remember && Available) preferred = layout;
            Mode = layout;
            bool show = layout != Layout.Replay;
            playback.WaitingForFootage = show && (!image.enabled || failed);
            panel.gameObject.SetActive(show);
            if (!show)
            {
                if (video.isPlaying) video.Pause();
                return;
            }
            if (failed)
            {
                ReleaseReader();
                if (fullVideoId != null) { fullVideoId = null; source = mapping?.url; }
                video.Stop();
                DeleteLocal();
                failed = seeking = loading = false;
                PresentedTime = -1;
            }
            retry.gameObject.SetActive(false);
            if (reader != null) readStarted = Time.realtimeSinceStartup;
            if (!video.isPrepared && reader == null)
            {
                image.enabled = false;
                message.gameObject.SetActive(true);
                message.text = original != null ? "Opening original footage…" : "Preparing synced footage…\n<size=75%>Choose 3D replay to watch now.</size>";
            }
        }

        // The panel has the same normalized coordinates as the adjacent 3D camera.
        public void Fit(Rect rect)
        {
            if (!panel.gameObject.activeSelf) return;
            panel.anchorMin = rect.min;
            panel.anchorMax = rect.max;
            panel.offsetMin = panel.offsetMax = Vector2.zero;
            float w = panel.rect.width, h = panel.rect.height;
            float aspect = texture != null ? (float)texture.width / texture.height : 16f/9;
            bool labels = Mode == Layout.Split && h - w / aspect > 104 && w > 470;
            title.gameObject.SetActive(labels);
            clock.gameObject.SetActive(labels);
            status.gameObject.SetActive(labels);
            float width = Mathf.Min(w, h * aspect);
            picture.sizeDelta = new Vector2(width, width / aspect);
        }

        void Prepared(VideoPlayer player)
        {
            if (!Available || failed || reader != null) return;
            if (original != null)
            {
                float rate = player.frameRate > 0 ? player.frameRate : 30f;
                double count = player.frameCount > 0 && player.frameCount < int.MaxValue
                    ? player.frameCount : Math.Round(player.length * rate);
                if (count < 1 || double.IsNaN(count)) { Unavailable(); return; }
                playback.FilmPrepared(rate, (float)(count - 1));
            }
            float scale = Mathf.Min(1, 1920f / Mathf.Max(1, Mathf.Max(player.width, player.height)));
            int width = Mathf.Max(1, Mathf.RoundToInt(player.width * scale));
            int height = Mathf.Max(1, Mathf.RoundToInt(player.height * scale));
            if (texture == null || texture.width != width || texture.height != height)
            {
                ReleaseTexture();
                texture = new RenderTexture(width, height, 0) { name = "Hindsight footage" };
                texture.Create();
                video.targetTexture = texture;
                image.texture = texture;
            }
            loading = false;
            if (panel.gameObject.activeSelf) Seek();
        }

        // Reusing a loaded recording for the next teaching rep must wait
        // for the new in-frame just like opening a different recording.
        internal void SyncRep()
        {
            if (original == null || (!video.isPrepared && reader == null) || failed) return;
            playback.WaitingForFootage = true;
            seeking = false;
            if (reader == null) PresentedTime = -1;
        }

        void Seek()
        {
            seeking = true;
            seekStarted = Time.realtimeSinceStartup;
            // Decode into a held frame from just before it. Starting a paused AVFoundation
            // player at the exact timestamp can skip straight to the following frame.
            double fps = Math.Max(1, video.frameRate);
            double desired = TargetTime;
            if (!playback.IsPlaying)
            {
                if (video.canSetPlaybackSpeed) video.playbackSpeed = .25f;
                desired = Math.Max(0, (Math.Round(desired * fps) - 1.5) / fps);
            }
            video.time = desired;
            // AVFoundation can finish a paused seek without displaying the requested frame.
            if (!video.isPlaying) video.Play();
        }

        double Tolerance => playback.IsPlaying ? .105 : .56 / Math.Max(1, video.frameRate);

        void Presented(VideoPlayer v, long frame)
        {
            if (reader != null || !panel.gameObject.activeSelf || failed || !v.isPrepared) return;
            PresentedTime = v.frameRate > 0 ? frame / v.frameRate : v.time;
            if (Math.Abs(PresentedTime - TargetTime) > Tolerance) return;
            seeking = false;
            playback.WaitingForFootage = false;
            message.gameObject.SetActive(false);
            image.enabled = true;
            if (!playback.IsPlaying && v.isPlaying) v.Pause();
        }

        // Once per source, sample a tiny copy of a synchronized frame. A green
        // majority on the playing surface is required before changing the tint.
        void SampleTurf()
        {
            sampledTurf = true;
            const int w = 64, h = 36;
            var down = RenderTexture.GetTemporary(w, h, 0, RenderTextureFormat.ARGB32);
            var previous = RenderTexture.active;
            var pixels = new Texture2D(w, h, TextureFormat.RGBA32, false);
            try
            {
                Graphics.Blit(texture, down);
                RenderTexture.active = down;
                pixels.ReadPixels(new Rect(0, 0, w, h), 0, 0, false);
                int count = 0;
                Color sum = Color.clear;
                foreach (Color32 p in pixels.GetPixelData<Color32>(0))
                {
                    if (p.g < 48 || p.g > 188 || p.g <= p.r + 6 || p.g <= p.b + 15) continue;
                    count++;
                    sum += (Color)p;
                }
                if (count >= w * h / 3)
                    playback.GetComponent<Hindsight.Field.FieldBuilder>()?.SetFilmTurf(sum / count);
            }
            finally
            {
                RenderTexture.active = previous;
                RenderTexture.ReleaseTemporary(down);
                Destroy(pixels);
            }
        }

        void LateUpdate()
        {
            if (!panel.gameObject.activeSelf || failed || (original == null && playback.Timeline == null)) return;
            follow.Draw(PresentedTime);
            DrawRead();
            if (decoderError) StartReader();
            if (failed) return;
            if (reader != null) { UpdateReader(); return; }
            if (!video.isPrepared)
            {
                if (!loading) PrepareLocal();
                else if (download == null && Time.realtimeSinceStartup - prepareStarted > 5f) StartReader();
                return;
            }
            if (loading) return;
            if (original == null && !sampledTurf && image.enabled && texture && !seeking) SampleTurf();
            double time = TargetTime;
            double drift = Math.Abs(PresentedTime - time);
            if (seeking && Time.realtimeSinceStartup - seekStarted > .35f) seeking = false;
            if (playback.IsPlaying && video.canSetPlaybackSpeed && video.playbackSpeed != playback.Speed) video.playbackSpeed = playback.Speed;
            if (!seeking && (drift > Tolerance || !image.enabled)) Seek();
            else if (playback.IsPlaying && !video.isPlaying && !seeking && time < video.length - .05) video.Play();
            else if (!playback.IsPlaying && !seeking && video.isPlaying) video.Pause();
            if (!clock.gameObject.activeSelf || mapping == null) return;
            clock.text = $"{time:00.00} s   /   {video.length:00.00} s";
            double sinceSnap = time - PreviewSnap;
            string phase = !playback.Timeline.HasSnap ? "Snap unidentified" : Math.Abs(sinceSnap) < .025 ? "At snap" :
                $"{Math.Abs(sinceSnap):0.00} s {(sinceSnap < 0 ? "before" : "after")} snap";
            status.text = (drift > Tolerance ? "Syncing footage…" : phase) + $"      ·      {video.frameRate:0.##} fps";
        }

        async void PrepareLocal()
        {
            loading = true;
            int requestVersion = version;
            string directory = Path.Combine(Application.temporaryCachePath, "SourcePreviews");
            string path = null;
            try
            {
                // The user owns this path. Only our private download cache may
                // be cleaned up when a play changes or the application closes.
                if (!string.IsNullOrEmpty(original?.LocalPath) && File.Exists(original.LocalPath))
                {
                    prepareStarted = Time.realtimeSinceStartup;
                    directPath = original.LocalPath;
                    video.url = new Uri(directPath).AbsoluteUri;
                    video.Prepare();
                    return;
                }
                string endpoint = original?.Url ?? mapping?.url;
                if (string.IsNullOrEmpty(endpoint)) throw new FileNotFoundException();
                Directory.CreateDirectory(directory);
                foreach (string old in Directory.GetFiles(directory))
                    if (Guid.TryParse(Path.GetFileNameWithoutExtension(old), out _) &&
                        File.GetLastWriteTimeUtc(old) < DateTime.UtcNow.AddDays(-1)) TryDelete(old);
                string extension = Path.GetExtension(original?.Name ?? "").ToLowerInvariant();
                if (extension is not (".mp4" or ".mov" or ".m4v" or ".avi" or ".mkv" or ".webm")) extension = ".mp4";
                path = Path.Combine(directory, Guid.NewGuid() + extension);
                using (var request = UnityWebRequest.Get(loader.ApiBaseUrl + endpoint))
                {
                    request.timeout = 135;
                    request.downloadHandler = new DownloadHandlerFile(path) { removeFileOnAbort = true };
                    download = request;
                    await request.SendWebRequest();
                    if (requestVersion != version) return;
                    if (request.result != UnityWebRequest.Result.Success) throw new IOException(request.error);
                }
                download = null;
                localFile = path;
                path = null;
                prepareStarted = Time.realtimeSinceStartup;
                video.url = new Uri(localFile).AbsoluteUri;
                video.Prepare();
            }
            catch (Exception) { if (this != null && requestVersion == version) Unavailable(); }
            finally
            {
                if (requestVersion == version) download = null;
                TryDelete(path);
            }
        }

        void OnError(VideoPlayer v, string error)
        {
            if (Available && reader == null && (loading || v.isPrepared)) decoderError = true;
        }

        void StartReader()
        {
            decoderError = false;
            string path = directPath ?? localFile;
            string exe = Path.Combine(Application.dataPath,"Resources/Backend/_internal/ffmpeg");
            if (!File.Exists(path) || !File.Exists(exe)) { Unavailable(); return; }
            video.Stop();
            readStarted = Time.realtimeSinceStartup;
            message.text = "Opening footage with the local decoder…";
            loading = true;
            reader = new LocalVideoReader(exe,path);
        }

        void UpdateReader()
        {
            if (reader.Failed || Time.realtimeSinceStartup - readStarted > 15f)
            {
                ReleaseReader();
                Unavailable();
                return;
            }
            // Restore the rep as soon as the stream header is known. Showing
            // frame zero first would briefly reveal a different play.
            if (loading && reader.Rate > 0 && reader.Length > 0)
            {
                loading = false;
                if (original != null) playback.FilmPrepared(reader.Rate, (float)Math.Round(reader.Length*reader.Rate)-1);
            }
            if (loading) return;
            bool aligned = reader.Read(TargetTime, ShowDecoded);
            playback.WaitingForFootage = !aligned && (!playback.IsPlaying || PresentedTime < 0 ||
                Math.Abs(PresentedTime - TargetTime) > .105);
            if (aligned) readStarted = Time.realtimeSinceStartup;
            if (clock.gameObject.activeSelf && mapping != null)
            {
                clock.text = $"{TargetTime:00.00} s   /   {reader.Length:00.00} s";
                status.text = (playback.WaitingForFootage ? "Syncing footage…" : "Local decoder") + $"      ·      {reader.Rate:0.##} fps";
            }
        }

        void ShowDecoded(byte[] rgb, double seconds)
        {
            if (!decoded)
            {
                decoded = new Texture2D(LocalVideoReader.Width,LocalVideoReader.Height,TextureFormat.RGB24,false);
                image.texture = decoded;
            }
            decoded.LoadRawTextureData(rgb);
            decoded.Apply(false);
            PresentedTime = seconds;
            readStarted = Time.realtimeSinceStartup;
            message.gameObject.SetActive(false);
            image.enabled = true;
        }

        void ReleaseReader()
        {
            decoderError = false;
            reader?.Dispose();
            reader = null;
            if (decoded) { image.texture = texture; Destroy(decoded); decoded = null; }
        }
        void Unavailable()
        {
            playback.WaitingForFootage = original != null;
            if (original != null && playback.CanPlay) playback.Scrub(playback.CurrentFrame);
            loading = false;
            failed = true;
            message.text = original != null
                ? "This device could not play the file. Try an MP4 with H.264 video."
                : "Footage unavailable. You can still review the 3D replay.";
            message.gameObject.SetActive(true);
            image.enabled = false;
            retry.gameObject.SetActive(true);
        }
        static void TryDelete(string path)
        {
            if (path == null) return;
            try { File.Delete(path); } catch (IOException) { } catch (UnauthorizedAccessException) { }
        }
        void DeleteLocal() { TryDelete(localFile); localFile = null; }
        void ReleaseTexture()
        {
            video.targetTexture = null;
            if (texture == null) return;
            texture.Release();
            Destroy(texture);
        }
        void OnDestroy()
        {
            version++;
            ReleaseAngle();
            ReleaseReader();
            download?.Abort();
            if (video != null)
            {
                video.Stop();
                ReleaseTexture();
            }
            DeleteLocal();
            if (loader != null) loader.PlayLoaded -= OnPlay;
        }
    }
}
