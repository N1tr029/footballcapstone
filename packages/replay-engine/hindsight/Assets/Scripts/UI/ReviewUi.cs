using TMPro;
using UnityEngine;
using UnityEngine.UI;

namespace Hindsight.UI
{
    public static class ReviewUi
    {
        public static readonly Color Ink=new Color32(12,16,20,255),Surface=new Color32(24,30,36,255),Mint=new Color32(196,244,119,255);
        public static RectTransform Rect(Transform parent,string name,float x,float y,float w,float h)
        {
            var r=new GameObject(name,typeof(RectTransform)).GetComponent<RectTransform>();r.SetParent(parent,false);
            r.anchorMin=r.anchorMax=r.pivot=new Vector2(0,1);r.anchoredPosition=new Vector2(x,-y);r.sizeDelta=new Vector2(w,h);return r;
        }
        public static RectTransform Panel(Transform parent,string name,float x,float y,float w,float h,Color? color=null)
        {
            var r=Rect(parent,name,x,y,w,h);var image=r.gameObject.AddComponent<Image>();image.sprite=UiStyle.Rounded(8);
            image.type=Image.Type.Sliced;image.color=color??Surface;return r;
        }
        public static TextMeshProUGUI Text(Transform parent,string value,float x,float y,float w,float h,float size=22,Color? color=null)
        {
            var r=Rect(parent,value,x,y,w,h);var text=r.gameObject.AddComponent<TextMeshProUGUI>();
            text.text=value;text.fontSize=size;text.color=color??UiStyle.Text;text.raycastTarget=false;
            text.textWrappingMode=TextWrappingModes.Normal;text.overflowMode=TextOverflowModes.Truncate;return text;
        }
        public static Button Button(Transform parent,string value,float x,float y,float w,float h,UnityEngine.Events.UnityAction action,bool primary=false)
        {
            var r=Panel(parent,value,x,y,w,h,primary?Mint:new Color32(42,50,57,255));
            var button=r.gameObject.AddComponent<Button>();button.targetGraphic=r.GetComponent<Image>();button.onClick.AddListener(action);
            button.navigation=new Navigation{mode=Navigation.Mode.None};
            var text=Text(r,value,8,0,w-16,h,20,primary?Ink:UiStyle.Text);text.alignment=TextAlignmentOptions.Center;
            var colors=button.colors;colors.highlightedColor=new Color(1.23f,1.23f,1.23f);colors.colorMultiplier=1;colors.fadeDuration=.08f;colors.disabledColor=new Color(.5f,.5f,.5f,.5f);button.colors=colors;return button;
        }
        public static string Safe(string value)=>(value??"").Replace("<","‹").Replace(">","›");
    }
}
