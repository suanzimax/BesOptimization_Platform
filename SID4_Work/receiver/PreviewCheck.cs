// One attended offline check. Fixed SID4 window, three file buttons, no job reader.
using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Runtime.InteropServices;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;
using System.Diagnostics;
using System.Collections.Generic;

sealed partial class Desktop {
    [StructLayout(LayoutKind.Sequential)] struct Bounds { public int l,t,r,b; }
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h,out Bounds r);
    [DllImport("user32.dll")] static extern IntPtr WindowFromPoint(Point pt);
    [DllImport("user32.dll")] static extern IntPtr GetAncestor(IntPtr h,uint flags);
    [DllImport("user32.dll")] static extern bool ScreenToClient(IntPtr h,ref Point pt);
    [DllImport("user32.dll")] static extern bool PrintWindow(IntPtr h,IntPtr dc,uint flags);
    [DllImport("user32.dll")] static extern IntPtr SendMessageTimeout(IntPtr h,uint msg,IntPtr w,
        IntPtr l,uint flags,uint ms,out IntPtr result);
#if !PLAN_ONLY && !LOAD_CLICK_ONLY
    const string testFile="TEST_ONLY_DO_NOT_APPLY_fixture.txt";
    const string digest="1e55f3f9bbc29fdd8a4e8ed2d4659e925211983a40f12a2881c6c6cb2c4f03de";
#endif
    static readonly string root=AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
#if PLAN_ONLY || LOAD_CLICK_ONLY
    static readonly string tag="station-"+Guid.NewGuid().ToString("N");
#elif STATION
    static readonly string tag="station-"+Receiver.Session;
#else
    static readonly string tag="preview4-"+Guid.NewGuid().ToString("N");
#endif
#if LOCAL_E2E && DIALOG_FIXTURE && TEST
    static readonly string log=Path.Combine(root,tag);
    static readonly string audit=Path.Combine(root,"test-audit");
#elif DIALOG_FIXTURE
    static readonly string audit=Path.GetTempPath();
    static readonly string log=Path.Combine(audit,tag,"dialog");
#else
    static readonly string log=Path.Combine(root,tag);
    static readonly string audit=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"SID4_Receipts");
#endif
    static readonly string folder=Path.Combine(audit,tag);
    readonly long started;
    static void Check(bool ok,string issue){Receiver.Check(ok,issue);}
    static void Note(string message) {
        File.AppendAllText(log+".log",DateTime.Now.ToString("HH:mm:ss")+" "+message+"\r\n");
    }
    bool SameProcess() {
        bool main=false;
        EnumWindows(delegate(IntPtr w,IntPtr ignored) {
            if(IsWindowVisible(w) && Pid(w)==pid) {
                string title=Title(w);
                if(title=="SID4" || title.StartsWith("SID4 - ") || title.StartsWith("SID4 v")) main=true;
            }
            return true;
        }, IntPtr.Zero);
        using(Process p=Process.GetProcessById(pid))
            return started==p.StartTime.Ticks && (main || p.ProcessName.Equals("SID4",StringComparison.OrdinalIgnoreCase));
    }
#if !DIALOG_FIXTURE
    Desktop() {
        pid=Pid(window);
        using(Process p=Process.GetProcessById(pid)) started=p.StartTime.Ticks;
        Check(pid>0 && SameProcess(),"Cannot confirm SID4 process");
#if LOAD_CLICK_ONLY
        if(IsWindowEnabled(window) && !IsIconic(window)) SetForegroundWindow(window);
#else
        SetForegroundWindow(window);
        WaitUntil(delegate{return GetForegroundWindow()==window;},"Mirror not in front");
        Thread.Sleep(320);
        Guard();
#endif
    }
#endif
    void Guard() {
        Check(Unique("Mirror Control Window")==window && Pid(window)==pid && SameProcess()
              && IsWindowEnabled(window) && !IsIconic(window) && GetForegroundWindow()==window,
              "SID4 window or focus changed");
#if PLAN_ONLY || LOAD_CLICK_ONLY
        Check(!File.Exists(Path.Combine(root,"STOP")) && !File.Exists(Path.Combine(audit,"STOP")),"Paused by STOP");
#endif
#if STATION
        CheckJobLocks();
#else
        Check(!File.Exists(Path.Combine(root,"pending.lock")) && !File.Exists(Path.Combine(audit,"pending.lock")),
              "A previous job needs review");
#endif
    }
    // Check both headers, file button legends and the fixed menu. Never use
    // position alone. Ignore changing maps, title-bar appearance and readings.
    static bool Matches(Bitmap actual) {
        if(actual.Width!=700 || actual.Height!=571) return false;
        using(Stream s=Assembly.GetExecutingAssembly().GetManifestResourceStream("reference.png"))
        using(Bitmap reference=new Bitmap(s)) {
            Rectangle[] anchors={new Rectangle(142,170,87,13),new Rectangle(476,170,44,13),
#if STATION
                new Rectangle(317,296,50,15),
#endif
                new Rectangle(179,418,45,14),new Rectangle(448,418,43,14),
                new Rectangle(498,418,51,14),new Rectangle(466,444,60,14)};
            foreach(Rectangle a in anchors) {
                int bright=0;
                for(int y=a.Top;y<a.Bottom;y++) for(int x=a.Left;x<a.Right;x++) {
                    Color p=reference.GetPixel(x,y), q=actual.GetPixel(x,y);
                    if(p.R>100) bright++;
                    if(Math.Abs(p.R-q.R)>6 || Math.Abs(p.G-q.G)>6 || Math.Abs(p.B-q.B)>6) return false;
                }
                if(bright<15) return false;
            }
        }
        return true;
    }
#if !LOAD_CLICK_ONLY
    static Point ButtonPoint(bool saving,bool left) {
        Check(saving || !left,"Unsupported file action");
        return new Point(saving?(left?201:470):523,425);
    }
    void PressFileButton(bool saving,bool left) {
        PressChecked(ButtonPoint(saving,left));
    }
#endif
    void PressChecked(Point button) {
#if LOAD_CLICK_ONLY
        Check(button.X==523 && button.Y==425,"Only the Load button is permitted");
#endif
        Bounds rect,after;
        Check(GetWindowRect(window,out rect) && rect.r-rect.l==700 && rect.b-rect.t==571,"Unexpected layout size");
        using(Bitmap image=new Bitmap(700,571,PixelFormat.Format24bppRgb)) {
            using(Graphics g=Graphics.FromImage(image)) {
                IntPtr dc=g.GetHdc();
                try {Check(PrintWindow(window,dc,0),"No window capture");}
                finally {g.ReleaseHdc(dc);}
            }
            Check(Matches(image),"Button layout differs from verified capture");
        }
        Point pt=new Point(button.X+rect.l,button.Y+rect.t);
        IntPtr h=WindowFromPoint(pt);
        Check(h!=IntPtr.Zero && Pid(h)==pid && GetAncestor(h,2)==window && IsWindowEnabled(h)
              && ScreenToClient(h,ref pt) && pt.X>=0 && pt.Y>=0,"Button obscured");
        Guard();
        Check(GetWindowRect(window,out after) && after.l==rect.l && after.t==rect.t &&
              after.r==rect.r && after.b==rect.b && Pid(h)==pid && GetAncestor(h,2)==window,"Window moved");
        IntPtr point=(IntPtr)((pt.Y<<16)|pt.X),result;
        bool down=SendMessageTimeout(h,0x201,(IntPtr)1,point,2,800,out result)!=IntPtr.Zero;
        Check(Pid(h)==pid && GetAncestor(h,2)==window,"Button no longer available");
        bool up=SendMessageTimeout(h,0x202,IntPtr.Zero,point,2,1000,out result)!=IntPtr.Zero;
        Check(down && (up || GetForegroundWindow()!=window),"Button did not respond");
    }
#if !LOAD_CLICK_ONLY
    static string PathFor(string name){return Path.Combine(folder,name+".txt");}
    int[] Export(string name,bool left) {
        Note(name+" requested");
        string file=PathFor(name);
        Check(!File.Exists(file),"Output already exists");
        Save(left,file);
        FileInfo info=new FileInfo(file);
        Check(info.Length>0 && info.Length<=4096 && (info.Attributes&FileAttributes.ReparsePoint)==0,"Bad export");
        byte[] bytes=File.ReadAllBytes(file);
        Note(name+" exported bytes="+bytes.Length+" tabs="+Array.FindAll(bytes,delegate(byte b){return b==9;}).Length);
        int[] values;
        try {values=Receiver.Parse(bytes,left,false);}
        catch(Exception) {
            string candidate=System.Text.Encoding.ASCII.GetString(bytes);
            if(System.Text.RegularExpressions.Regex.IsMatch(candidate,
                @"\A[-+0-9.\t \r\n]+(?:Applied voltages|Set-up)[\t 0-9/:APMapm\r\n]*\z"))
                File.Copy(file,log+"-"+name+".rejected",false);
            throw;
        }
        File.Copy(file,log+"-"+name+".txt",false);
        Note(name+" 52 values");
        return values;
    }
    void LoadChecked(string name,int[] expected) {
        string file=PathFor(name);
        using(FileStream hold=File.Open(file,FileMode.Open,FileAccess.Read,FileShare.Read)) {
            Check(Same(expected,Receiver.Parse(File.ReadAllBytes(file),false,false)),"Local file changed");
            Note("Right Load "+name);
            Load(file);
        }
    }
    static bool Same(int[] a,int[] b) {return System.Linq.Enumerable.SequenceEqual(a,b);}
    void Test(bool change) {
        Directory.CreateDirectory(folder);
        int[] current=Export("before-left",true);
        int[] plan=Export("before-right",false);
#if STATION || PLAN_ONLY
        Check(Same(current,Export("repeat-left",true)) && Same(plan,Export("repeat-right",false)),
              "The two Save sets differ");
        Note("SAVE_VERIFIED");
        if(!change)return;
#endif
#if STATION
        lastKnown=current;
#endif
        if(change) {
            File.Copy(Path.Combine(root,testFile),PathFor("candidate"),false);
            int[] target=Receiver.Candidate(PathFor("candidate"),digest,Path.Combine(root,"00102.txt"));
            Check(!Same(plan,target),"Already same plan. Cannot show a change.");
            LoadChecked("candidate",target);
            bool matched=Same(target,Export("candidate-right",false));
            Check(Same(current,Export("candidate-left",true)),"Current export changed. Stop.");
            if(!matched) {
                LoadChecked("before-right",plan);
                Check(Same(plan,Export("after-right",false)) && Same(current,Export("after-left",true)),
                      "Plan mismatch and restoration not confirmed");
                throw new InvalidOperationException("Plan mismatch. Original restored. No Apply.");
            }
        }
        LoadChecked("before-right",plan);
        Check(Same(plan,Export("after-right",false)),"Plan not restored. Review original backup.");
        Check(Same(current,Export("after-left",true)),"Current values changed. Stop.");
        Note(change?"CANDIDATE_AND_RESTORE_OK":"SAME_PLAN_ROUNDTRIP_OK");
    }
#if PREVIEW_FIXTURE
    public static int Main(string[] args) {
        using(Bitmap img=new Bitmap(args[0])) Check(Matches(img),"Reference not matched");
        using(Bitmap blank=new Bitmap(700,571)) Check(!Matches(blank),"Bad layout accepted");
        using(Bitmap small=new Bitmap(500,350)) Check(!Matches(small),"Wrong size accepted");
        foreach(bool side in new bool[]{true,false}) Check(ButtonPoint(true,side).Y==425,"Save row");
        Check(ButtonPoint(false,false).X==523,"Load column");
        bool rejected=false;
        try {ButtonPoint(false,true);} catch(InvalidOperationException){rejected=true;}
        Check(rejected,"Unexpected extra action");
        int[] v=Receiver.Candidate(args[1],digest,args[2]);
#if STATION
        LimitTests(v);
        using(Bitmap img=new Bitmap(args[0])) {
            using(Graphics g=Graphics.FromImage(img)) g.FillRectangle(Brushes.Black,317,296,50,15);
            Check(!Matches(img),"Missing Apply label accepted");
        }
#endif
        Check(v.Length==52,"Candidate");
        using(Bitmap img=new Bitmap(args[3])) Check(Matches(img),"Second live frame not matched");
        DialogPolicyTests();
        using(Bitmap img=new Bitmap(args[4])) Check(Matches(img),"Third live frame not matched");
        Console.WriteLine("PASS: three real captures, negative layouts, file-only actions, pinned candidate, SID4 focus policy.");
        return 0;
    }
#elif !STATION && !DIALOG_FIXTURE && !PLAN_ONLY
    [STAThread] static int Main() {
        const string title="SID4 | Preview 4 | Right panel test only";
        SetProcessDPIAware();
        try {
            Check(Path.GetFileName(root)=="SID4_Exchange" &&
                new DriveInfo(Path.GetPathRoot(root)).DriveType==DriveType.Fixed &&
                (File.GetAttributes(root)&FileAttributes.ReparsePoint)==0,"Use SID4_Exchange");
            using(Mutex mx=new Mutex(false,@"Local\SID4_Desktop_Executor_v1")) {
                Check(mx.WaitOne(0,false),"Receiver busy");
                Note("START");
                DialogResult choice=MessageBox.Show(
                    "Keep the mirror visible. If a filled voltage dialog stays open, verify the path and press OK. Do not edit it.\n\n"+
                    "YES: Save both sides, load one test TXT on the right, verify and restore the original plan.\n"+
                    "NO: Save both sides and reload the original plan only.\n"+
                    "CANCEL: Exit without testing.\n\n"+
                    "Use YES only if Load is known to be preview-only. No Apply will be clicked.\n"+
                    "On error, review the right panel before using it.",title,
                    MessageBoxButtons.YesNoCancel,MessageBoxIcon.Warning,MessageBoxDefaultButton.Button3);
                if(choice==DialogResult.Cancel) {Note("CANCELLED");return 0;}
                Note(choice==DialogResult.Yes?"TEST_AND_RESTORE":"SAME_PLAN_ONLY");
                new Desktop().Test(choice==DialogResult.Yes);
                MessageBox.Show("Exports match. Original plan verified. No Apply.",title);
            }
            return 0;
        } catch(Exception ex) {
            try {Note("STOP "+ex.Message);} catch(IOException){} catch(UnauthorizedAccessException){}
            MessageBox.Show("Stopped. No retry. Check the right panel before use.\n"+ex.Message+
                "\nBackup directory (if saved): "+folder,title,MessageBoxButtons.OK,MessageBoxIcon.Warning);
            return 1;
        }
    }
#endif
#endif
}
