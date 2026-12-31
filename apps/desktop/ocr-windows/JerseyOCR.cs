using System;
using System.IO;
using System.Linq;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Drawing;
using System.Drawing.Imaging;
using System.Web.Script.Serialization;
using Windows.Media.Ocr;
using Windows.Globalization;
using Windows.Graphics.Imaging;
using Windows.Storage.Streams;

static class JerseyOCR {
    static readonly JavaScriptSerializer Json = new JavaScriptSerializer{MaxJsonLength=24000000};
    static readonly Regex Number = new Regex(@"(?<![a-zA-Z0-9])[0-9IOlZ]{1,2}(?![a-zA-Z0-9])");
    static OcrEngine Engine;
    class Request {public string png {get;set;} public bool scoreboard {get;set;}}
    class Hit {public string s; public double x,y,w,h; public int pass;}
    static IEnumerable<Hit> Read(Bitmap src, int pass, bool captions) {
        double scale=Math.Min(1.6, (captions?700:new[]{56.0,48.0,64.0}[pass])/src.Height);
        scale=Math.Min(scale, (OcrEngine.MaxImageDimension-50.0)/Math.Max(src.Width,src.Height));
        int w=Math.Max(1,(int)Math.Round(scale*src.Width*(captions?1:new[]{1.0,.83,1.10}[pass]))),h=Math.Max(1,(int)Math.Round(scale*src.Height));
        const int pad=20;
        int W=w+2*pad,H=h+2*pad;
        var gray=new byte[W*H];
        using(var b=new Bitmap(w,h,PixelFormat.Format32bppArgb)){
            using(var g=Graphics.FromImage(b))g.DrawImage(src,new Rectangle(0,0,w,h));
            var d=b.LockBits(new Rectangle(0,0,w,h),ImageLockMode.ReadOnly,PixelFormat.Format32bppArgb);
            var pix=new byte[d.Stride*h];
            Marshal.Copy(d.Scan0,pix,0,pix.Length);
            b.UnlockBits(d);
            for(int i=0;i<gray.Length;i++)gray[i]=255;
            int sum=0;
            for(int y=0;y<h;y++)for(int x=0;x<w;x++){
                int i=y*d.Stride+x*4;
                int v=(pix[i]*29+pix[i+1]*150+pix[i+2]*77)>>8;
                sum+=v;
                gray[(y+pad)*W+x+pad]=(byte)v;
            }
            int mean=sum/(w*h);
            for(int y=pad;y<h+pad;y++)for(int x=pad;x<w+pad;x++){
                int i=y*W+x; int v=gray[i];
                if (pass==0) gray[i]=(byte)(mean<128?255-v:v);
                else if(pass==1)gray[i]=(byte)(mean<128?(v>Math.Min(210,mean+48)?0:255):(v<mean-48?0:255));
                else gray[i]=(byte)Math.Max(0,Math.Min(255,(mean<128 ? (mean+42-v) : (v-mean+42))*4+128));
            }
        }
        using(var b=new SoftwareBitmap(BitmapPixelFormat.Gray8,W,H))
        using(var writer=new DataWriter()){
            writer.WriteBytes(gray);
            using(var reader=DataReader.FromBuffer(writer.DetachBuffer())) b.CopyFromBuffer(reader.ReadBuffer((uint)gray.Length));
            var op=Engine.RecognizeAsync(b);
            while(op.Status==Windows.Foundation.AsyncStatus.Started)System.Threading.Thread.Sleep(1);
            var result=op.GetResults();
            foreach(var line in result.Lines){
                if(Environment.GetEnvironmentVariable("HINDSIGHT_OCR_DEBUG")=="1")Console.Error.WriteLine(pass+" "+line.Text);
                var words=line.Words.ToList();
                for(int k=0;k<words.Count;k++){
                    var word=words[k];
                    var rect=word.BoundingRect;
                    string s=word.Text;
                    double x=rect.X,y=rect.Y,r=rect.Right,bot=rect.Bottom;
                    if(captions){
                        s=line.Text;
                        foreach(var q in words){var qr=q.BoundingRect;x=Math.Min(qr.X,x);r=Math.Max(qr.Right,r);y=Math.Min(qr.Y,y);bot=Math.Max(bot,qr.Bottom);}
                        k=words.Count;
                    }else{
                        if(k+1<words.Count && s.Length==1 && words[k+1].Text.Length==1){
                            var next=words[k+1].BoundingRect;
                            if(next.X-r<Math.Max(rect.Height,next.Height) && Math.Abs(y-next.Y)<rect.Height*.45 && Number.IsMatch(s+words[k+1].Text)){
                                s+=words[++k].Text;r=next.Right;bot=Math.Max(bot,next.Bottom);
                            }
                        }
                        var m=Number.Match(s);
                        if(!m.Success || !m.Value.Any(char.IsDigit))continue;
                        s=m.Value.Replace('O','0').Replace('I','1').Replace('l','1').Replace('Z','2');
                    }
                    x=Math.Max(0,(x-pad)/w);y=Math.Max(0,(y-pad)/h);
                    r=Math.Min(1,(r-pad)/w);bot=Math.Min(1,(bot-pad)/h);
                    if(r>x&&bot>y)yield return new Hit{s=s,x=x,y=y,w=r-x,h=bot-y,pass=pass};
                }
            }
        }
    }
    static string Run(string line){
        try{
            var req=Json.Deserialize<Request>(line);
            byte[] pngBytes=Convert.FromBase64String(req.png);
            if(!req.scoreboard){
                string digits=FieldStencil.Read(pngBytes);
                if(digits!=null)return digits;
            }
            if(Engine==null){
                Engine=OcrEngine.TryCreateFromLanguage(new Language("en-US"))??OcrEngine.TryCreateFromUserProfileLanguages();
                if(Engine==null)return "[]";
            }
            using(var stream=new MemoryStream(pngBytes))
            using(var src=new Bitmap(stream)){
                var results=new List<object>();
                var found=new List<Hit>();
                for(int p=0;p<3;p++){
                    found.AddRange(Read(src,p,req.scoreboard));
                    if(found.GroupBy(a=>a.s).Any(g=>g.Select(v=>v.pass).Distinct().Count()>1))break;
                }
                // Windows provides no calibrated confidence. Encode support across contrast passes.
                foreach(var g in found.GroupBy(a=>a.s)){
                    var a=g.First();
                    double confidence=g.Select(q=>q.pass).Distinct().Count()>1?.90:.67;
                    if(req.scoreboard)results.Add(new{text=a.s,confidence,a.x,a.y,width=a.w,height=a.h});
                    else results.Add(new{number=int.Parse(a.s),confidence,a.x,a.y,width=a.w,height=a.h});
                }
                return Json.Serialize(results);
            }
        }catch(Exception e){Console.Error.WriteLine(e.Message);return "[]";}
    }
    [MTAThread] public static int Main(string[] args){
        Console.OutputEncoding=new UTF8Encoding(false);Console.Out.NewLine="\n";
        if(args.Contains("--stream")){
            Console.WriteLine("jersey-ocr-v1");
            string line;
            while((line=Console.ReadLine())!=null)Console.WriteLine(Run(line));
        }else Console.Write(Run(Console.In.ReadToEnd()));
        return 0;
    }
}
