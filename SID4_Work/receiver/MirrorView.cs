// Read-only optical instrument viewer. No socket, input injection, job or shell.
using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Automation;
using System.Collections.Generic;

sealed class MirrorView {
    [StructLayout(LayoutKind.Sequential)] struct Bounds { public int left,top,right,bottom; }
    delegate bool Each(IntPtr h,IntPtr arg);
    [DllImport("user32.dll")] static extern bool EnumWindows(Each cb,IntPtr arg);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] static extern bool IsWindowEnabled(IntPtr h);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr h);
    [DllImport("user32.dll")] static extern bool IsHungAppWindow(IntPtr h);
    [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h,out Bounds rect);
    [DllImport("user32.dll")] static extern bool PrintWindow(IntPtr h,IntPtr dc,uint flags);
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h,out int pid);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr h,StringBuilder buf,int n);
    static readonly string session=Guid.NewGuid().ToString("N");
    static int seq;
    static string output;
    static string last;
    static IntPtr inspected;
    static string buttons="-";
    const string Mirror="Mirror Control Window";
    static string Title(IntPtr h) {
        StringBuilder b=new StringBuilder(256); GetWindowText(h,b,b.Capacity);return b.ToString().Trim();
    }
    static int Pid(IntPtr h) { int p; GetWindowThreadProcessId(h,out p); return p; }
    static string Identify(out IntPtr window) {
        List<IntPtr> candidates=new List<IntPtr>();
        List<int> main=new List<int>();
        EnumWindows(delegate(IntPtr h,IntPtr arg) {
#if VIEW_TEST
            if(Pid(h)!=Process.GetCurrentProcess().Id) return true;
#endif
            if(!IsWindowVisible(h)) return true;
            string t=Title(h);
            if(t==Mirror) candidates.Add(h);
            if(t=="SID4" || t.StartsWith("SID4 - ") || t.StartsWith("SID4 v")) main.Add(Pid(h));
            return true;
        },IntPtr.Zero);
        window=IntPtr.Zero;
        if(candidates.Count==0) return main.Count==0 ? "NO_SID4" : "NO_MIRROR";
        if(candidates.Count!=1) return "AMBIGUOUS";
        IntPtr w=candidates[0]; int pid=Pid(w);
        if(pid<=0) return "UNCONFIRMED";
        if(!main.Contains(pid)) {
            using(Process p=Process.GetProcessById(pid))
                if(!String.Equals(p.ProcessName,"SID4",StringComparison.OrdinalIgnoreCase)) return "UNCONFIRMED";
        }
        if(IsIconic(w)) return "MINIMIZED";
        if(IsHungAppWindow(w)) return "BUSY";
        window=w;
        return IsWindowEnabled(w) ? "WINDOW" : "DIALOG";
    }
    static string Inspect(IntPtr h) {
        try {
            int save=0,load=0,apply=0;
            AutomationElement pane=AutomationElement.FromHandle(h);
            foreach(AutomationElement el in pane.FindAll(TreeScope.Descendants,
                    new PropertyCondition(AutomationElement.ControlTypeProperty,ControlType.Button))) {
                object pattern;
                if(el.Current.ProcessId!=Pid(h) || el.Current.IsOffscreen ||
                    !el.TryGetCurrentPattern(InvokePattern.Pattern,out pattern)) continue;
                string label=el.Current.Name.Trim(' ','&','<','>','.').ToLowerInvariant();
                if(label=="save") save++;
                if(label=="load") load++;
                if(label=="apply") apply++;
            }
            return save+","+load+","+apply;
        } catch(Exception) { return "-"; }
    }
    static byte[] Capture(IntPtr h) {
        Bounds r;
        int pid=Pid(h);
        if(h==IntPtr.Zero || pid<=0 || Title(h)!=Mirror || !GetWindowRect(h,out r)) return null;
        int w=r.right-r.left, height=r.bottom-r.top;
        if(w<240 || height<160 || w>2560 || height>1600) return null;
        using(Bitmap b=new Bitmap(w,height,PixelFormat.Format24bppRgb)) {
            using(Graphics g=Graphics.FromImage(b)) {
                IntPtr dc=g.GetHdc();
                try { if(!PrintWindow(h,dc,0)) return null; }
                finally { g.ReleaseHdc(dc); }
            }
            IntPtr check; Identify(out check);
            if(check!=h || Pid(h)!=pid) return null;
            int low=255,high=0;
            for(int y=height/6;y<height*5/6;y+=7)
                for(int x=w/8;x<w*7/8;x+=7) {
                    Color p=b.GetPixel(x,y); int v=(p.R+p.G+p.B)/3;
                    low=Math.Min(low,v); high=Math.Max(high,v);
                }
            if(high-low<20) return null;
            using(MemoryStream s=new MemoryStream()) {
                b.Save(s,ImageFormat.Png);
                return s.Length<=4194304?s.ToArray():null;
            }
        }
    }
    static void Publish(string state,byte[] data) {
        if(state!=last) {Console.WriteLine(DateTime.Now.ToString("T")+"  "+state); last=state;}
        string header="SID4VIEW1 "+session+" "+(++seq)+" "+state+" "+(data==null?"-":buttons)+"\n";
        string part=output+"."+session+".part";
        try {
            using(FileStream f=new FileStream(part,FileMode.Create,FileAccess.Write,FileShare.None)) {
                byte[] h=Encoding.ASCII.GetBytes(header); f.Write(h,0,h.Length);
                if(data!=null) f.Write(data,0,data.Length);
            }
            if(File.Exists(output)) File.Replace(part,output,null);
            else File.Move(part,output);
        } catch(IOException) {Console.WriteLine("Exchange busy. Retrying next frame.");}
    }
    public static void Sample() {
        IntPtr h;
        string state=Identify(out h);
        if(h==IntPtr.Zero) { inspected=IntPtr.Zero; Publish(state,null);return; }
        byte[] data=Capture(h);
        if(data==null) {Publish("NO_PIXELS",null);return;}
        Publish(state,data);
        if(state=="WINDOW" && inspected!=h) {
            inspected=h; buttons=Inspect(h);
        }
    }
    [MTAThread] public static int Main() {
        try {
            SetProcessDPIAware();
            string folder=AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
            if(Path.GetFileName(folder)!="SID4_Exchange" ||
               new DriveInfo(Path.GetPathRoot(folder)).DriveType!=DriveType.Fixed ||
               (File.GetAttributes(folder)&FileAttributes.ReparsePoint)!=0)
                throw new IOException("Use a local SID4_Exchange directory.");
            output=Path.Combine(folder,"mirror.view");
            using(Mutex mutex=new Mutex(false,@"Local\SID4_Mirror_View_v1")) {
                if(!mutex.WaitOne(0,false)) return 1;
#if !PLAN_ONLY && !STATION
                Console.Title="SID4 | Mirror window sharing | READ ONLY";
#endif
                Console.WriteLine("Sharing only the SID4 Mirror Control Window to SID4_Exchange.");
                Console.WriteLine("No input or Apply. Close to stop. Automatic stop after 2 hours.");
                Stopwatch life=Stopwatch.StartNew();
                while(life.Elapsed.TotalHours<2) {
                    try { Sample(); }
                    catch(Exception e) {Console.WriteLine(e.GetType().Name);Publish("ERROR",null);}
                    Thread.Sleep(1000);
                }
                Publish("END",null);
            }
            return 0;
        } catch(Exception ex) {
            Console.WriteLine(ex.Message);Console.ReadLine();return 1;
        }
    }
}
