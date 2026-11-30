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
    public class SourcePreview : MonoBehaviour
    {
        PlayLoader loader;PlaybackController playback;RectTransform panel;VideoPlayer video;RenderTexture texture;
        RawImage image;TextMeshProUGUI message;string source,localFile;
        bool seeking,needsFrame,loading,failed;float seekStarted;double presentedTime=-1;int version;UnityWebRequest download;
        public void Init(PlayLoader l,PlaybackController p)
        {
            loader=l;playback=p;panel=ReviewUi.Panel(transform,"Original footage",20,165,510,382);
            ReviewUi.Text(panel,"ORIGINAL FOOTAGE",18,14,380,28,17,ReviewUi.Mint);
            ReviewUi.Button(panel,"Close",424,8,70,32,()=>{panel.gameObject.SetActive(false);video.Pause();});
            ReviewUi.Button(panel,"Open footage in browser",18,338,470,32,()=>Application.OpenURL(loader.ApiBaseUrl+source));
            var area=ReviewUi.Rect(panel,"Source image",10,50,490,276);image=area.gameObject.AddComponent<RawImage>();
            texture=new RenderTexture(960,540,0);image.texture=texture;
            video=gameObject.AddComponent<VideoPlayer>();video.renderMode=VideoRenderMode.RenderTexture;video.targetTexture=texture;
            video.audioOutputMode=VideoAudioOutputMode.None;video.playOnAwake=false;video.waitForFirstFrame=true;
            message=ReviewUi.Text(panel,"Loading source footage…",18,90,470,140,20);
            video.errorReceived+=(v,error)=>Unavailable();
            video.sendFrameReadyEvents=true;
            video.frameReady+=(v,frame)=>{
                if(!panel.gameObject.activeSelf)return;
                presentedTime=v.frameRate>0?frame/v.frameRate:v.time;
                bool matched=Math.Abs(presentedTime-TargetTime())<=Tolerance();
                needsFrame=!matched;
                if(!matched)return;
                seeking=false;message.gameObject.SetActive(false);image.enabled=true;
                if(!playback.IsPlaying&&v.isPlaying)v.Pause();
            };
            // AVFoundation may finish a seek without presenting its decoded frame
            // while paused. Run the decoder until frameReady, then pause again.
            // Only frameReady acknowledges a seek: an older decoded frame can
            // arrive after seekCompleted, and pausing on that frame cancels it.
            video.prepareCompleted+=v=>{loading=false;seeking=false;needsFrame=true;if(panel.gameObject.activeSelf)v.Play();};
            loader.PlayLoaded+=OnPlay;panel.gameObject.SetActive(false);
        }
        void OnPlay(PlayData play)
        {
            string next=play?.sourceVideo?.url;
            if(next==source)return;
            version++;download?.Abort();download=null;source=next;seeking=needsFrame=loading=failed=false;presentedTime=-1;
            video.Stop();DeleteLocal();panel.gameObject.SetActive(false);
        }
        public void Toggle()
        {
            if(string.IsNullOrEmpty(source))return;
            panel.gameObject.SetActive(!panel.gameObject.activeSelf);
            if(panel.gameObject.activeSelf)
            {
                transform.SetAsLastSibling();
                if(failed){video.Stop();DeleteLocal();loading=needsFrame=seeking=false;presentedTime=-1;}
                failed=false;
                if(!video.isPrepared){message.gameObject.SetActive(true);message.text="Loading source footage…";}
            }
            else video.Pause();
        }
        void Update()
        {
            if(video==null||!panel.gameObject.activeSelf||failed)return;
            if(!video.isPrepared){if(!loading)PrepareLocal();return;}
            double time=TargetTime();
            if(seeking && Time.realtimeSinceStartup-seekStarted>1f)seeking=false;
            if(presentedTime>=0 && !seeking && Math.Abs(presentedTime-time)>Tolerance())
            {seeking=needsFrame=true;seekStarted=Time.realtimeSinceStartup;video.time=time;}
            video.playbackSpeed=playback.Speed;
            if((playback.IsPlaying||needsFrame)&&!video.isPlaying)video.Play();
            else if(!playback.IsPlaying&&!needsFrame&&video.isPlaying)video.Pause();
        }
        double Tolerance()=>playback.IsPlaying ? .2 : Math.Max(.04,video.frameRate>0?2/video.frameRate:.04);
        double TargetTime()
        {
            var timeline=playback.Timeline;var mapping=timeline?.Play.sourceVideo;if(mapping==null)return 0;
            double time=mapping.snapSeconds+(playback.CurrentFrame-timeline.SnapIndex)/timeline.FrameRate;
            double lastFrame=video.frameRate>0?System.Math.Max(0,video.length-1/video.frameRate):System.Math.Max(0,video.length-.05);
            return Math.Clamp(time,0,lastFrame);
        }
        async void PrepareLocal()
        {
            loading=true;int requestVersion=version;
            string directory=Path.Combine(Application.temporaryCachePath,"SourcePreviews");
            string path=null;
            try
            {
                Directory.CreateDirectory(directory);
                foreach(string old in Directory.GetFiles(directory,"*.mp4"))
                    if(File.GetLastWriteTimeUtc(old)<DateTime.UtcNow.AddDays(-1))try{File.Delete(old);}catch(IOException){}
                path=Path.Combine(directory,Guid.NewGuid()+".mp4");
                using(var request=UnityWebRequest.Get(loader.ApiBaseUrl+source))
                {
                    request.downloadHandler=new DownloadHandlerFile(path){removeFileOnAbort=true};
                    download=request;await request.SendWebRequest();
                    if(requestVersion!=version)return;
                    if(request.result!=UnityWebRequest.Result.Success)throw new IOException(request.error);
                }
                download=null;localFile=path;path=null;
                video.url=new Uri(localFile).AbsoluteUri;video.Prepare();
            }
            catch(Exception){if(this!=null&&requestVersion==version)Unavailable();}
            finally
            {
                if(requestVersion==version)download=null;
                if(path!=null)try{File.Delete(path);}catch(IOException){}
            }
        }
        void Unavailable(){loading=false;failed=true;message.text="Source preview is unavailable. Open the footage in the browser to inspect it.";message.gameObject.SetActive(true);image.enabled=false;}
        void DeleteLocal(){if(localFile==null)return;try{File.Delete(localFile);}catch(IOException){}localFile=null;}
        void OnDestroy(){version++;download?.Abort();if(video!=null)video.Stop();DeleteLocal();if(loader!=null)loader.PlayLoaded-=OnPlay;if(texture!=null){texture.Release();Destroy(texture);}}
    }
}
