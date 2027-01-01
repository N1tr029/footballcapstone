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
using System.Threading;

static class JerseyOCR {
    static readonly JavaScriptSerializer Json = new JavaScriptSerializer{MaxJsonLength=24000000};
    static readonly Regex Number = new Regex(@"(?<![a-zA-Z0-9])[0-9IOlZ]{1,2}(?![a-zA-Z0-9])");
    static OcrEngine Engine;
    class Request {public string png {get;set;} public bool scoreboard {get;set;}}
    class Hit {public string s; public double x,y,w,h; public int pass;}
    // Read one packed grayscale buffer. WinRT supplies boxes without posteriors.
    static OcrResult Recognize(byte[] pixels, int width, int height) {
        if(width>OcrEngine.MaxImageDimension || height>OcrEngine.MaxImageDimension)
            throw new ArgumentOutOfRangeException("image size");
        using(var bitmap=new SoftwareBitmap(BitmapPixelFormat.Gray8,width,height))
        using(var writer=new DataWriter()){
            writer.WriteBytes(pixels);
            bitmap.CopyFromBuffer(writer.DetachBuffer());
            var op=Engine.RecognizeAsync(bitmap);
            using(var signal=new ManualResetEventSlim()){
                op.Completed=(action,status)=>signal.Set();
                signal.Wait();
            }
            try{return op.GetResults();}finally{op.Close();}
        }
    }
    class Pixels {
        public int width,height,stride;
        public byte[] bytes;
        public Pixels(Bitmap b) {
            width=b.Width;height=b.Height;
            var bits=b.LockBits(new Rectangle(0,0,width,height),ImageLockMode.ReadOnly,PixelFormat.Format32bppArgb);
            try{
                stride=bits.Stride;
                if(stride<=0)throw new ArgumentException("row order");
                bytes=new byte[stride*height];
                Marshal.Copy(bits.Scan0,bytes,0,bytes.Length);
            }finally{b.UnlockBits(bits);}
        }
        // The fixed-size torso panel contains equal RGB channels. It
        // cannot include grass, so the field stencil would always abstain.
        public bool IsGrayPanel(){
            if(width!=242||height!=200)return false;
            for(int y=0;y<height;y++)for(int x=0;x<width;x++){
                int k=y*stride+x*4;
                if(bytes[k]!=bytes[k+1]||bytes[k]!=bytes[k+2])return false;
            }
            return true;
        }
        public byte[] Luma(){
            byte[] result=new byte[width*height];
            for(int y=0;y<height;y++)for(int x=0;x<width;x++){
                int k=y*stride+x*4;
                result[y*width+x]=(byte)((bytes[k]*29+bytes[k+1]*150+bytes[k+2]*77+128)>>8);
            }
            return result;
        }
    }
    static byte[] Blank(int w,int h){
        byte[] a=new byte[w*h];
        for(int i=0;i<a.Length;i++)a[i]=255;
        return a;
    }
    // Bilinear filtering retains thin separators and narrow digit strokes.
    static void Scale(byte[] src,int sw,int sh,byte[] dst,int dw,int at,int w,int h,byte[] lut){
        int[] left=new int[w],right=new int[w],alpha=new int[w];
        for(int x=0;x<w;x++){
            double u=Math.Min(sw-1,Math.Max(0,(x+.5)*sw/w-.5));
            left[x]=(int)u;right[x]=Math.Min(sw-1,left[x]+1);
            alpha[x]=(int)Math.Round(256*(u-left[x]));
        }
        for(int y=0;y<h;y++){
            double v=Math.Min(sh-1,Math.Max(0,(y+.5)*sh/h-.5));
            int top=(int)v*sw,bottom=Math.Min(top+sw,(sh-1)*sw),beta=(int)Math.Round(256*(v-(int)v));
            for(int x=0;x<w;x++){
                int l=left[x], r=right[x], b=alpha[x],a=256-b;
                int raw=(((src[top+l]*a+src[top+r]*b)*(256-beta)+(src[bottom+l]*a+src[bottom+r]*b)*beta)+32768)>>16;
                dst[at+y*dw+x]=lut[raw];
            }
        }
    }
    static byte[] Levels(int pivot,int contrast,bool reverse){
        byte[] table=new byte[256];
        for(int v=0;v<256;v++)table[v]=(byte)Math.Max(0,Math.Min(255,128+(reverse?-1:1)*(v-pivot)*contrast));
        return table;
    }
    static double Overlap(Hit a,Hit b){
        double w=Math.Max(0,Math.Min(a.x+a.w,b.x+b.w)-Math.Max(a.x,b.x));
        double h=Math.Max(0,Math.Min(a.y+a.h,b.y+b.h)-Math.Max(a.y,b.y));
        return w*h/Math.Max(1e-8,Math.Min(a.h*a.w,b.h*b.w));
    }
    // Reconcile word boxes by location, never by token alone. A clock,
    // score and distance may legitimately repeat a number in one frame.
    static bool Covers(Hit a,Hit b){
        double dy=Math.Abs(a.y+a.h/2-b.y-b.h/2);
        return Overlap(a,b)>.55 || (dy<Math.Max(a.h,b.h)*.84 &&
            Math.Abs(a.x+a.w/2-b.x-b.w/2)<Math.Min(a.w,b.w)*.45 &&
            Math.Abs(a.h-b.h)<.4*Math.Max(a.h,b.h));
    }
    static string Captions(Pixels src) {
        var luma=src.Luma();
        bool lightText=luma.Average(b=>(double)b)<138;
        var words=new List<Hit>();
        for(int pass=0;pass<2;pass++){
            // One compact pass for large score figures and one contrast
            // pass at ordinary aspect ratio for the smaller type.
            double scale=Math.Min((pass==0?162.0:188.0)/src.height,1800.0/src.width);
            int w=(int)Math.Max(1,Math.Round(src.width*scale*(pass==0?.82:1)));
            int h=(int)Math.Max(1,Math.Round(src.height*scale)),stride=w+40;
            byte[] buf=Blank(stride,h+40);
            var lut=pass==0?Levels(127,1,lightText):Levels(lightText?163:92,3,lightText);
            Scale(luma,src.width,src.height,buf,stride,20*stride+20,w,h,lut);
            foreach(var line in Recognize(buf,stride,h+40).Lines)
                foreach(var word in line.Words){
                    var rect=word.BoundingRect;
                    double x=Math.Max(0,(rect.X-20)/w),y=Math.Max(0,(rect.Y-20)/h);
                    double r=Math.Min(1,(rect.Right-20)/w),d=Math.Min(1,(rect.Bottom-20)/h);
                    if(r>x&&d>y)words.Add(new Hit{s=word.Text,x=x,y=y,w=r-x,h=d-y,pass=pass});
                }
        }
        var results=new List<object>();
        var outputs=new List<Hit>();
        foreach(var word in words.OrderByDescending(o=>o.pass)){
            if(outputs.Any(q=>q.pass!=word.pass && Covers(q,word)))continue;
            var neighbors=words.Where(q=>q.pass!=word.pass && Covers(q,word)).ToList();
            bool agrees=neighbors.Any(q=>q.s==word.s);
            if(!agrees && neighbors.Any(q=>q.s.All(Char.IsDigit)) && Regex.IsMatch(word.s,@"^[IOlZS]+$"))continue;
            outputs.Add(word);
            results.Add(new{text=word.s,confidence=agrees?.90:.67,word.x,word.y,width=word.w,height=word.h});
        }
        return Json.Serialize(results);
    }
    sealed class Region {
        public Rectangle rect;
        public int family;
        public byte[] plane, levels;
    }
    const int CellW=108,CellH=62;
    // Find character-sized connected components and combine neighbouring
    // digits before OCR. A partial two-digit number can resemble a single.
    static IEnumerable<Region> Locate(byte[] plane,int w,int h,int family,int cut,int span){
        var seen=new bool[plane.Length];
        var queue=new int[plane.Length];
        var rects=new List<Rectangle>();
        for(int i=0;i<plane.Length;i++){
            if(seen[i]||plane[i]<=cut)continue;
            int l=i%w,r=l,t=i/w,b=t,head=0,n=1;
            queue[0]=i;seen[i]=true;
            while(head<n){
                int k=queue[head++],x=k%w,y=k/w;
                l=Math.Min(l,x);r=Math.Max(r,x);b=Math.Max(b,y);
                int xmin=Math.Max(0,x-1),xmax=Math.Min(w-1,x+1);
                for(int j=Math.Max(0,y-1);j<=Math.Min(h-1,y+1);j++)
                    for(int a=xmin;a<=xmax;a++){
                        int z=j*w+a;
                        if(!seen[z]&&plane[z]>cut){seen[z]=true;queue[n++]=z;}
                    }
            }
            var box=Rectangle.FromLTRB(l,t,r+1,b+1);
            double aspect=box.Width/(double)box.Height,fill=n/(double)(box.Width*box.Height);
            if(box.Height>=.21*h&&box.Height<.73*h&&t+box.Height*.5<.74*h&&
               aspect>.14&&aspect<2.3&&fill>.22&&fill<.97)rects.Add(box);
        }
        var levels=Levels(cut,Math.Max(1,(int)Math.Round(255.0/span)),true);
        rects.Sort((a,b)=>a.Left.CompareTo(b.Left));
        for(int i=0;i<rects.Count;i++){
            var box=rects[i];
            for(int j=i+1;j<rects.Count;j++){
                var q=rects[j];
                if(q.Left-box.Right>.40*box.Height)break;
                if(q.Left<box.Left+box.Width*.5 || q.Height<box.Height*.65 || q.Height>box.Height*1.55 ||
                   Math.Abs(box.Top+box.Height*.5-q.Top-q.Height*.5)>.30*box.Height||
                   q.Right-box.Left>box.Height*2.35)continue;
                box=Rectangle.Union(box,q);rects.RemoveAt(j);break;
            }
            if(Math.Abs((box.X+.5*box.Width)/w-.5)>.30 || box.Height<.245*h ||
               box.Width<.18*w||box.Width<.33*box.Height || box.Left<=0 || box.Right>=w)continue;
            yield return new Region{rect=box,family=family,plane=plane,levels=levels};
        }
    }
    static byte[] Extract(Region region,int stride){
        var src=region.plane;
        var a=region.rect;
        var crop=new byte[a.Width*a.Height];
        for(int j=0;j<a.Height;j++)System.Buffer.BlockCopy(src,(a.Y+j)*stride+a.X,crop,j*a.Width,a.Width);
        return crop;
    }
    // Place several differently sized, sheared or lightened variants in
    // separate cells. One WinRT request handles the entire crop.
    static void Pack(byte[] sheet,int stride,int row,int col,byte[] crop,Region area,
                     int targetHeight,double ratio,double shear,bool thin){
        int width=Math.Max(1,(int)Math.Round(Math.Min(CellW-18,targetHeight*ratio*area.rect.Width/area.rect.Height)));
        int height=targetHeight;
        int sx=col*CellW+(CellW-width)/2,sy=row*CellH+(CellH-height)/2;
        var tile=new byte[width*height];
        Scale(crop,area.rect.Width,area.rect.Height,tile,width,0,width,height,area.levels);
        for(int j=0;j<height;j++){
            int offset=(sy+j)*stride+sx+(int)Math.Round(shear*(j-.5*height));
            for(int i=0;i<width;i++){
                int k=j*width+i;
                byte val=tile[k];
                if(thin){
                    if(i==0||j==0||i+1==width||j+1==height)val=255;
                    else for(int y=k-width;y<=k+width;y+=width)
                        val=Math.Max(val,Math.Max(Math.Max(tile[y-1],tile[y]),tile[y+1]));
                }
                sheet[offset+i]=val;
            }
        }
    }
    // Veto a proposed number when the source shows more closed counters
    // than its glyphs can contain. Require the contradiction at two
    // contrasts. Blur can hide a loop, so never require a minimum count.
    // A slashed zero can have two separate enclosed spaces.
    static bool ExcessCounters(byte[] ink,int w,int h,string text){
        int limit=text.Sum(c=>(c=='8'||c=='0')?2:"469".Contains(c)?1:0);
        var seen=new bool[ink.Length];
        var queue=new int[ink.Length];
        foreach(int threshold in new[]{128,160}){
            Array.Clear(seen,0,seen.Length);
            int holes=0;
            for(int i=0;i<ink.Length;i++){
                if(seen[i]||ink[i]<threshold)continue;
                int head=0,n=1;
                bool border=false;
                queue[0]=i;seen[i]=true;
                while(head<n){
                    int k=queue[head++],x=k%w,y=k/w;
                    if(x==0||x==w-1||y==0||y==h-1)border=true;
                    for(int j=Math.Max(0,y-1);j<=Math.Min(h-1,y+1);j++)
                        for(int a=Math.Max(0,x-1);a<=Math.Min(w-1,x+1);a++){
                            int v=j*w+a;
                            if(!seen[v]&&ink[v]>=threshold){seen[v]=true;queue[n++]=v;}
                        }
                }
                if(!border&&n>=Math.Max(12,ink.Length*.005))holes++;
            }
            if(holes<=limit)return false;
        }
        return true;
    }
    // Each row probes a different contrast or slant. Columns vary aspect
    // ratio. All variants of the same crop still yield at most one vote.
    sealed class PanelRow {
        public readonly byte[] levels;
        public readonly int height;
        public readonly double shear;
        public PanelRow(int pivot,int contrast,int height=34,double shear=0){
            levels=Levels(pivot,contrast,false);
            this.height=height;
            this.shear=shear;
        }
    }
    static readonly PanelRow[] NormalRows={new PanelRow(128,1),new PanelRow(155,2),new PanelRow(200,2)};
    static readonly PanelRow[] DenseRows={
        new PanelRow(128,1,42,-.18),new PanelRow(160,3,42,-.18),new PanelRow(160,3,42)};
    static readonly PanelRow[] SeparatedRows={
        new PanelRow(160,3,34,-.16),new PanelRow(160,3,42),
        new PanelRow(200,3,28,-.16),new PanelRow(200,3,28)};

    // Last resort on a high-contrast, two-digit block panel when WinRT
    // returned no numeric votes. A counter is a fully enclosed space inside
    // a glyph. A single cut, or a gap that reaches the border, is insufficient.
    sealed class Counter {
        public double cx,cy,height;
    }
    static double Ink(byte[] gray,int width,int l,int t,int r,int b){
        int ink=0;
        for(int y=t;y<b;y++)for(int x=l;x<r;x++)if(gray[y*width+x]<145)ink++;
        return (double)ink/((b-t)*(r-l));
    }
    static int ClosedDigit(byte[] gray,int w,int h,int side,List<Counter> loops){
        int left=side*w/2, right=(side+1)*w/2, center=(left+right)/2;
        if(loops.Count<1||loops.Count>2)return -1;
        if(Ink(gray,w,left,0,right,h)<.42||Ink(gray,w,left,0,right,h)>.82)return -1;
        // Both a cap and a foot are required. A triangle from a 4, a thin
        // vertical stripe or an isolated dot is not a complete block numeral.
        if(Ink(gray,w,left,0,right,h/5)<.4||Ink(gray,w,left,4*h/5,right,h)<.4)return -1;
        Counter a=loops[0];
        if(loops.Count==2){
            Counter b=loops[1];
            if(a.cy>.18&&a.cy<.4&&b.cy>.6&&b.cy<.82&&Math.Abs(a.cx-b.cx)<.07&&
               a.height<.32&&b.height<.32&&Ink(gray,w,left,44*h/100,right,56*h/100)>.62)return 8;
            return -1;
        }
        if(a.cy>.42&&a.cy<.58&&a.height>=.40&&a.height<.78)return 0;
        if(a.height<.09||a.height>.30)return -1;
        if(a.cy>.20&&a.cy<.39&&
           Ink(gray,w,left,h/2,left+w/9,78*h/100)<.35&&
           Ink(gray,w,center,h/2,right,78*h/100)>.47)return 9;
        if(a.cy>.61&&a.cy<.80&&
           Ink(gray,w,right-w/9,22*h/100,right,h/2)<.35&&
           Ink(gray,w,left,22*h/100,center,h/2)>.47)return 6;
        return -1;
    }
    static int ClosedPair(byte[] gray,int w,int h){
        int candidate=-1, count=0;
        var seen=new byte[gray.Length];
        var queue=new int[gray.Length];
        foreach(byte cut in new byte[]{14,26,38,58}){
            var loops=new[]{new List<Counter>(),new List<Counter>()};
            for(int i=0;i<gray.Length;i++){
                if(gray[i]<255-cut||seen[i]==cut)continue;
                int head=0,n=1,l=w,t=h,r=0,b=0,sx=0,sy=0;
                queue[0]=i;seen[i]=cut;
                while(head<n){
                    int k=queue[head++],x=k%w,y=k/w;
                    l=Math.Min(x,l);r=Math.Max(x,r);t=Math.Min(y,t);b=Math.Max(y,b);
                    sx+=x;sy+=y;
                    for(int row=Math.Max(0,y-1);row<=Math.Min(h-1,y+1);row++)
                        for(int col=Math.Max(0,x-1);col<=Math.Min(w-1,x+1);col++){
                            int j=row*w+col;
                            if(seen[j]!=cut&&gray[j]>=255-cut){seen[j]=cut;queue[n++]=j;}
                        }
                }
                if(l==0||r==w-1||t==0||b==h-1||n<.008*w*h)continue;
                var a=new Counter{cx=(double)sx/(w*n),cy=(double)sy/(h*n),height=(b-t+1.0)/h};
                int side=a.cx<.5?0:1;
                if(Math.Abs(a.cx-.25-.5*side)>.145||r-l+1<.07*w||r-l+1>.32*w)continue;
                loops[side].Add(a);
            }
            int first=ClosedDigit(gray,w,h,0,loops[0]),second=ClosedDigit(gray,w,h,1,loops[1]);
            if(first<=0||second<0)continue;
            int pair=first*10+second;
            if(candidate>=0&&candidate!=pair)return -1;
            candidate=pair;count++;
        }
        return count>=3?candidate:-1;
    }

    // Isolated panels already have a quiet margin. Reject clipped digits.
    static string Panel(Pixels src,byte[] light){
        int w=src.width,h=src.height;
        int left=w,top=h,right=-1,bottom=-1,black=0;
        for(int i=0;i<light.Length;i++){
            int k=(i/w)*src.stride+(i%w)*4;
            if(src.bytes[k]!=src.bytes[k+1]||src.bytes[k]!=src.bytes[k+2])return null;
            if(light[i]>=145)continue;
            int x=i%w,y=i/w;
            if(x<w*.09||x>w*.91||y<h*.09||y>h*.91)return null;
            left=Math.Min(left,x);right=Math.Max(right,x);
            top=Math.Min(top,y);bottom=Math.Max(bottom,y);black++;
        }
        if(black==0)return "[]";
        var box=Rectangle.FromLTRB(left,top,right+1,bottom+1);
        int a=box.Width,b=box.Height;
        if(b<h*.22||a<.2*b||a>2.4*b||black<a*b*.13||black>a*b*.85)return "[]";
        var region=new Region{plane=light,rect=box};
        var crop=Extract(region,w);
        // Thick block lettering can merge when resized. Thin only broad,
        // ink-heavy panels. A low-ink column near the middle suggests two
        // separated glyphs, where narrower high-contrast renders help.
        bool dense=black>.55*a*b && a>.90*b;
        bool separated=false;
        if(dense)for(int x=a*35/100;x<a*65/100;x++){
            int sum=0;
            for(int y=0;y<b;y++)sum+=255-crop[y*a+x];
            if(sum<.4*255*b){separated=true;break;}
        }
        var rows=separated ? SeparatedRows : dense ? DenseRows : NormalRows;
        double[] aspects=separated ? new[]{.58,.68,.75,.84,.92,1.04}
                : dense ? new[]{.74,.875,1.0,1.15} : new[]{.75,.95,1.12,1.32};
        int stride=CellW*aspects.Length;
        var sheet=Blank(stride,CellH*rows.Length);
        for(int i=0;i<rows.Length;i++){
            region.levels=rows[i].levels;
            for(int j=0;j<aspects.Length;j++)
                Pack(sheet,stride,i,j,crop,region,rows[i].height,aspects[j],rows[i].shear,dense);
        }
        var votes=new Dictionary<string,HashSet<int>>();
        foreach(var line in Recognize(sheet,stride,CellH*rows.Length).Lines)
        foreach(var word in line.Words){
            var rect=word.BoundingRect;
            int row=(int)((rect.Y+rect.Height*.5)/CellH),col=(int)((rect.X+rect.Width*.5)/CellW);
            if(row>=rows.Length||col>=aspects.Length||rect.X<col*CellW||rect.Right>(col+1)*CellW||
               rect.Height<(dense?rows[row].height*.62:22)||rect.Height>CellH*.78||
               !Regex.IsMatch(word.Text,@"^[0-9]{1,2}$"))continue;
            if(dense && word.Text.Length!=2)continue; // Reject partial reads of a wide block.
            int span=(int)Math.Round(Math.Min(CellW-18,rows[row].height*aspects[col]*a/b));
            if(rect.Width<span*.65||rect.Width>span*1.25)continue;
            if(!votes.ContainsKey(word.Text))votes[word.Text]=new HashSet<int>();
            votes[word.Text].Add(row*aspects.Length+col);
        }
        if(Environment.GetEnvironmentVariable("HINDSIGHT_OCR_DEBUG")=="1")
            Console.Error.WriteLine("panel "+String.Join(" ",votes.Select(k=>k.Key+"@"+String.Join(",",k.Value))));
        if(votes.Count==0){
            if(w!=242||h!=200||!dense||a>1.6*b||black>.78*a*b)return "[]";
            int number=ClosedPair(crop,a,b);
            if(number<0||ExcessCounters(crop,a,b,number.ToString()))return "[]";
            return Json.Serialize(new[]{new{number=number,confidence=.68,source="enclosed block digits",
                    x=(double)left/w,y=(double)top/h,width=(double)a/w,height=(double)b/h}});
        }
        var winner=votes.OrderByDescending(v=>v.Value.Count).First();
        int count=winner.Value.Count, support=winner.Value.Select(k=>k/aspects.Length).Distinct().Count();
        if(count<2||count<votes.Sum(q=>q.Value.Count)*.75 || (support<2 && count<3))return "[]";
        if(ExcessCounters(crop,a,b,winner.Key))return "[]";
        return Json.Serialize(new[]{new{number=int.Parse(winner.Key),confidence=support>1?.82:.68,
                  x=(double)left/w,y=(double)top/h,width=(double)a/w,height=(double)b/h}});
    }
    static string Jerseys(Pixels src){
        int w=src.width,h=src.height;
        if(w<16||h<16||w>4*h||w>1600||h>1200)return "[]";
        var light=src.Luma();
        var panel=Panel(src,light);
        if(panel!=null)return panel;
        var color=new byte[w*h];
        var dark=new byte[w*h];
        for(int i=0;i<color.Length;i++){
            int k=(i/w)*src.stride+(i%w)*4;
            int b=src.bytes[k],g=src.bytes[k+1],r=src.bytes[k+2];
            color[i]=(byte)Math.Max(0,r-(b+g)/2);
            dark[i]=(byte)(255-light[i]);
        }
        var regions=Locate(color,w,h,0,40,85).Concat(Locate(light,w,h,1,103,70))
            .Concat(Locate(color,w,h,2,70,120)).Concat(Locate(light,w,h,3,136,90))
            .Concat(Locate(dark,w,h,4,190,80)).Take(8).ToList();
        if(regions.Count==0)return "[]";
        const int variants=6;
        int stride=CellW*variants;
        var sheet=Blank(stride,CellH*regions.Count);
        for(int i=0;i<regions.Count;i++){
            var a=regions[i];
            var crop=Extract(a,w);
            Pack(sheet,stride,i,0,crop,a,31,.87,0,true);
            Pack(sheet,stride,i,1,crop,a,30,1.10,0,true);
            Pack(sheet,stride,i,2,crop,a,28,1.40,0,true);
            Pack(sheet,stride,i,3,crop,a,35,1.50,.15,true);
            Pack(sheet,stride,i,4,crop,a,34,1.35,0,false);
            Pack(sheet,stride,i,5,crop,a,38,.86,-.20,true);
        }
        var hits=new List<Hit>();
        foreach(var line in Recognize(sheet,stride,CellH*regions.Count).Lines)
        foreach(var word in line.Words){
            var s=word.Text;
            var b=word.BoundingRect;
            int row=(int)((b.Y+b.Height*.5)/CellH),col=(int)((b.X+b.Width*.5)/CellW);
            if(row>=regions.Count||col>=variants||b.X<col*CellW||b.Right>(col+1)*CellW||
               b.Height<15||b.Height>CellH*.80||!Regex.IsMatch(s,@"^[0-9]{1,2}$"))continue;
            var box=regions[row].rect;
            if(s.Length==1 && (box.Width>box.Height*.89 || box.Top<=.035*h))continue;
            hits.Add(new Hit{s=s,pass=row*variants+col,x=box.Left/(double)w,y=box.Top/(double)h,w=box.Width/(double)w,h=box.Height/(double)h});
        }
        if(Environment.GetEnvironmentVariable("HINDSIGHT_OCR_DEBUG")=="1")
            Console.Error.WriteLine(String.Join(" ",hits.Select(v=>v.s+"@"+v.pass)));
        var groups=hits.GroupBy(v=>v.s).OrderByDescending(g=>g.Count()).ToList();
        if(groups.Count==0)return "[]";
        var best=groups[0].First();
        int count=groups[0].Where(q=>Overlap(q,best)>.65).Select(v=>v.pass).Distinct().Count();
        if(count<2 || count<hits.Count*.75 || (best.s.Length==1 && count<5))return "[]";
        // Transform consistency is a crop quality signal. The tracker
        // establishes identity using agreement across independent frames.
        return Json.Serialize(new[]{new{number=int.Parse(best.s),confidence=count>=4?.82:.70,
                    best.x,best.y,width=best.w,height=best.h}});
    }
    static string Run(string line){
        try{
            const string prefix="{\"png\": \"";
            var req=line.Length<=24000000 && line.StartsWith(prefix,StringComparison.Ordinal)
                && line.EndsWith("\"}",StringComparison.Ordinal) && line.IndexOf('"',prefix.Length)==line.Length-2
                ? new Request{png=line.Substring(prefix.Length,line.Length-prefix.Length-2)}
                : Json.Deserialize<Request>(line);
            byte[] pngBytes=Convert.FromBase64String(req.png);
            using(var stream=new MemoryStream(pngBytes))
            using(var src=new Bitmap(stream)){
                var image=new Pixels(src);
                if(!req.scoreboard && !image.IsGrayPanel()){
                    string digits=FieldStencil.Read(pngBytes);
                    if(digits!=null)return digits;
                }
                if(Engine==null){
                    Engine=OcrEngine.TryCreateFromLanguage(new Language("en-US"))??OcrEngine.TryCreateFromUserProfileLanguages();
                    if(Engine==null)return "[]";
                }
                return req.scoreboard ? Captions(image) : Jerseys(image);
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
