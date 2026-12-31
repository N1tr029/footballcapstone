// Offline recognition of white yard numerals on grass, after field-line rectification.
// Ignore unreadable or unsupported pairs. The calibration solver still checks
// repeated readings across frames, stripe spacing, field extent and paint fit.
using System;
using System.IO;
using System.Drawing;
using System.Drawing.Imaging;
using System.Drawing.Text;
using System.Runtime.InteropServices;
using System.Collections.Generic;
using System.Globalization;

internal static class FieldStencil
{
    const int N=18;
    static readonly List<float[]>[] refs = new List<float[]>[6];
    static bool[,] Mask(Bitmap image, bool field, out double green)
    {
        int w=image.Width,h=image.Height;
        var data=image.LockBits(new Rectangle(0,0,w,h),ImageLockMode.ReadOnly,PixelFormat.Format24bppRgb);
        var bytes=new byte[data.Stride*h];
        try { Marshal.Copy(data.Scan0,bytes,0,bytes.Length); } finally {image.UnlockBits(data);}
        int turf=0;
        var ink=new bool[h,w];
        for(int y=0;y<h;y++) for(int x=0;x<w;x++){
            int i=y*data.Stride+x*3,b=bytes[i],g=bytes[i+1],r=bytes[i+2];
            if(g>b+12 && g>=r-10 && g>37 && g<193) turf++;
            int lo=Math.Min(b,Math.Min(g,r)),hi=Math.Max(b,Math.Max(g,r));
            ink[y,x]=field ? lo>=114 && hi-lo<59 && r+15>=g : g>128;
        }
        green=turf/(double)(w*h);
        return ink;
    }

    static float[] Normalize(bool[,] a, int l,int t,int r,int b,double skew=0)
    {
        var d=new float[N*N];
        for(int y=0;y<N;y++) for(int x=0;x<N;x++){
            int on=0;
            for(int j=0;j<3;j++) for(int i=0;i<3;i++){
                double v=(y+(j+.5)/3)/N,u=(x+(i+.5)/3)/N+skew*(v-.5);
                int px=l+(int)Math.Floor((r-l+1)*u),py=t+(int)((b-t+1)*v);
                if(px>=l&&px<=r&&a[py,px])on++;
            }
            d[y*N+x]=on/9f;
        }
        return d;
    }

    static void Init()
    {
        if(refs[0]!=null)return;
        for(int i=0;i<6;i++)refs[i]=new List<float[]>();
        // Use fonts already on the local system; no font files or glyph data shipped.
        foreach(string family in new[]{"Times New Roman","Georgia","Cambria","Arial Black","Arial","Impact"}){
            using(var font=new Font(family,105,FontStyle.Bold,GraphicsUnit.Pixel))
            using(var bmp=new Bitmap(165,165,PixelFormat.Format24bppRgb))
            using(var g=Graphics.FromImage(bmp)){
                g.TextRenderingHint=TextRenderingHint.AntiAliasGridFit;
                for(int k=0;k<=5;k++){
                    g.Clear(Color.Black);
                    g.DrawString(k.ToString(),font,Brushes.White,8f,8f);
                    double dummy;
                    var mask=Mask(bmp,false,out dummy);
                    int l=165,r=0,t=165,b=0;
                    for(int y=0;y<165;y++)for(int x=0;x<165;x++)if(mask[y,x]){
                        l=Math.Min(l,x);r=Math.Max(r,x);t=Math.Min(t,y);b=Math.Max(b,y);
                    }
                    if(l<r)refs[k].Add(Normalize(mask,l,t,r,b));
                }
            }
        }
    }

    static int Classify(bool[,] mask,Rectangle box,out double score,out double margin)
    {
        Init();
        int best=-1;
        double[] fit=new double[6];
        foreach(double shear in new[]{-.14,-.07,0,.07,.14}){
            var observed=Normalize(mask,box.Left,box.Top,box.Right-1,box.Bottom-1,shear);
            for(int k=0;k<=5;k++)foreach(var target in refs[k]){
                double overlap=0,energy=0;
                for(int i=0;i<target.Length;i++){
                    double u=observed[i],v=target[i];
                    overlap+=2*u*v; energy+=u*u+v*v;
                }
                fit[k]=Math.Max(fit[k],overlap/Math.Max(1,energy));
            }
        }
        for(int k=0;k<fit.Length;k++)if(best<0||fit[k]>fit[best])best=k;
        score=fit[best];fit[best]=0; margin=score-Math.Max(fit[0],Math.Max(fit[1],Math.Max(fit[2],Math.Max(fit[3],Math.Max(fit[4],fit[5])))));
        return best;
    }
    static Rectangle Bounds(bool[,] mask,int left,int right)
    {
        int h=mask.GetLength(0);
        int[] rows=new int[h],cols=new int[right-left];
        for(int y=0;y<h;y++) for(int x=left;x<right;x++)
            if(mask[y,x]){rows[y]++;cols[x-left]++;}
        int l=Array.FindIndex(cols,x=>x>h*.05),r=Array.FindLastIndex(cols,x=>x>h*.05);
        int t=Array.FindIndex(rows,x=>x>(right-left)*.075),b=Array.FindLastIndex(rows,x=>x>(right-left)*.075);
        if(l<0||t<0||r-l<.29*(right-left)||b-t<.30*h)return Rectangle.Empty;
        return Rectangle.FromLTRB(left+l,t,left+r+1,b+1);
    }
    public static string Read(byte[] png)
    {
        using(var stream=new MemoryStream(png))
        using(var image=new Bitmap(stream)){
            int w=image.Width,h=image.Height;
            if(w<80||h<48||w>3.5*h||w<h*.51||w>1600||h>1200)return null;
            double turf;
            var mask=Mask(image,true,out turf);
            if(turf<.31)return null;
            // Centered pairs have one painted digit on either side of a stripe.
            // Exclude the crop edges where the direction arrow and hash marks fall.
            var tens=Bounds(mask,(int)(w*.08),(int)(w*.49));
            var units=Bounds(mask,(int)(w*.51),(int)(w*.94));
            if(tens.IsEmpty||units.IsEmpty||Math.Abs(tens.Height-units.Height)>.35*units.Height||
                Math.Abs(tens.Top-units.Top)>.35*units.Height)return null;
            double a,b,ma,mb;
            int left=Classify(mask,tens,out a,out ma),right=Classify(mask,units,out b,out mb);
#if DIAG
            Console.Error.Write(" {0} {1:F2} +{2:F2} | {3} {4:F2} +{5:F2} ",left,a,ma,right,b,mb);
#endif
            if(right!=0||left==0||a<.72||b<.75||ma<.038||mb<.075)return null;
            double confidence=Math.Min(.98,.5+.5*Math.Min(a,b)+.1*Math.Min(ma,mb));
            var area=Rectangle.Union(tens,units);
            return String.Format(CultureInfo.InvariantCulture,
                "[{{\"number\":{0},\"confidence\":{1:F3},\"x\":{2:F4},\"y\":{3:F4},\"width\":{4:F4},\"height\":{5:F4} }}]",
                left*10,confidence,area.X/(double)w,area.Y/(double)h,area.Width/(double)w,area.Height/(double)h);
        }
    }
}
