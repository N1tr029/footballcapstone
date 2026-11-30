using Hindsight.Data;
using Hindsight.Playback;
using TMPro;
using UnityEngine;
using UnityEngine.UI;
using UnityEngine.Video;

namespace Hindsight.UI
{
    public class SourcePreview : MonoBehaviour
    {
        PlayLoader loader;PlaybackController playback;RectTransform panel;VideoPlayer video;RenderTexture texture;
        RawImage image;TextMeshProUGUI message;string source;bool seeking;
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
            video.errorReceived+=(v,error)=>{message.text="Source preview is unavailable. Open the browser review desk to inspect this footage.";message.gameObject.SetActive(true);image.enabled=false;};
            video.seekCompleted+=v=>seeking=false;
            video.prepareCompleted+=v=>{message.gameObject.SetActive(false);image.enabled=true;};
            loader.PlayLoaded+=OnPlay;panel.gameObject.SetActive(false);
        }
        void OnPlay(PlayData play)
        {
            string next=play.sourceVideo?.url;
            if(next==source)return;
            source=next;seeking=false;video.Stop();panel.gameObject.SetActive(false);
        }
        public void Toggle()
        {
            if(string.IsNullOrEmpty(source))return;
            panel.gameObject.SetActive(!panel.gameObject.activeSelf);
            if(panel.gameObject.activeSelf)
            {
                transform.SetAsLastSibling();
                if(!video.isPrepared){message.gameObject.SetActive(true);message.text="Loading source footage…";video.url=loader.ApiBaseUrl+source;video.Prepare();}
            }
            else video.Pause();
        }
        void Update()
        {
            if(video==null||!video.isPrepared||!panel.gameObject.activeSelf)return;
            var timeline=playback.Timeline;var mapping=timeline?.Play.sourceVideo;if(mapping==null)return;
            double time=mapping.snapSeconds+(playback.CurrentFrame-timeline.SnapIndex)/timeline.FrameRate;
            time=System.Math.Clamp(time,0,System.Math.Max(0,video.length-.02));
            if(!seeking && System.Math.Abs(video.time-time)>.2){seeking=true;video.time=time;}
            video.playbackSpeed=playback.Speed;
            if(playback.IsPlaying&&!video.isPlaying)video.Play();else if(!playback.IsPlaying&&video.isPlaying)video.Pause();
        }
        void OnDestroy(){if(loader!=null)loader.PlayLoaded-=OnPlay;if(texture!=null){texture.Release();Destroy(texture);}}
    }
}
