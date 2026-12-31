// Interactive SID4 station. No shell, startup registration or general input channel.
// A fresh session always starts with a local choice and a pair of Save checks.
using System;
using System.Drawing;
using System.IO;
using System.Threading;
using System.Text;
using System.Windows.Forms;

sealed partial class Desktop : IMirror {
    static string jobKey;
    static int maxStep=0, maxAbsolute=0, remaining;
    static bool authorized=false, pendingClick;
    static int[] lastKnown;

    static void CheckJobLocks() {
        foreach(string dir in new string[]{root,audit}) {
            string path=Path.Combine(dir,"pending.lock");
            if(jobKey==null) Check(!File.Exists(path),"Unresolved prior job. Review SID4 locally.");
            else Check(File.Exists(path) && new FileInfo(path).Length==jobKey.Length &&
                       File.ReadAllText(path,Encoding.ASCII)==jobKey,"Job ownership changed");
        }
        Check(!File.Exists(Path.Combine(root,"STOP")) && !File.Exists(Path.Combine(audit,"STOP")),
              "Paused by STOP");
    }
    public static bool Finished {get{return remaining<=0 || !authorized;}}
    public static void BeginJob(string key) {
        Check(!Finished && jobKey==null && key.StartsWith(Receiver.Session+"-"),"No local authorization");
        jobKey=key;
        CheckJobLocks();
        Note("BEFORE "+key.Split(' ')[0]);
    }
    public static void CheckTarget(int[] current,int[] target) {
        Check(authorized && jobKey!=null && Same(lastKnown,current),"Current values changed since last verification");
        CheckLimits(current,target,maxAbsolute,maxStep);
        pendingClick=!Same(current,target);
    }
    static void CheckLimits(int[] current,int[] target,int abs,int step) {
        Check(abs>0 && abs<=17000 && step>0 && step<=250 && current.Length==52 && target.Length==52,"Invalid bounds");
        for(int i=0;i<52;i++) {
            Check(Math.Abs(current[i])<=abs && Math.Abs(target[i])<=abs,"Operator absolute limit at "+i);
            Check(Math.Abs(current[i]-target[i])<=(i<10?step:0),"Operator step or frozen channel at "+i);
        }
    }
    public static void EndJob(int[] target) {
        Check(!pendingClick,"Unresolved Apply");
        lastKnown=target;
        jobKey=null;
        remaining--;
        Note("READBACK_OK remaining="+remaining);
    }
    public void Apply() {
        Guard();
        Check(!Finished && pendingClick && jobKey!=null,"Apply is not armed");
        pendingClick=false;
        Note("APPLY_ONCE "+jobKey.Split(' ')[0]);
        PressChecked(new Point(342,303));
        Thread.Sleep(120);
        Guard();
    }
    static int ReadBound(string label,int limit) {
        Console.Write(label+" (1-"+limit+"): ");
        int value;
        Check(Int32.TryParse(Console.ReadLine(),out value) && value>0 && value<=limit,
              "No valid local limit supplied");
        return value;
    }
    static void VerifyDirectory() {
        Check(Path.GetFileName(root)=="SID4_Exchange" &&
              new DriveInfo(Path.GetPathRoot(root)).DriveType==DriveType.Fixed &&
              (File.GetAttributes(root)&FileAttributes.ReparsePoint)==0,"Use SID4_Exchange");
        Directory.CreateDirectory(audit);
        Check((File.GetAttributes(audit)&FileAttributes.ReparsePoint)==0,"Invalid audit path");
        CheckJobLocks();
    }
#if PREVIEW_FIXTURE
    static void LimitTests(int[] values) {
        CheckLimits(values,values,17000,250);
        foreach(int n in new int[]{0,10,51}) {
            int[] changed=(int[])values.Clone();
            changed[n]+=n==0?251:1;
            bool rejected=false;
            try {CheckLimits(values,changed,17000,250);}
            catch(InvalidOperationException){rejected=true;}
            Check(rejected,"Limit check missed channel "+n);
        }
        Check(Finished,"Unexpected live permission");
    }
#else
    [STAThread] public static int Main(string[] args) {
        SetProcessDPIAware();
        Console.Title="SID4 Station | Supervised | Close to stop";
        try {
            VerifyDirectory();
            using(Mutex mx=new Mutex(false,@"Local\SID4_Desktop_Executor_v1")) {
                Check(mx.WaitOne(0,false),"An executor is already running");
                Thread view=new Thread(new ThreadStart(delegate {
                    try {MirrorView.Main();} catch(Exception) {Console.WriteLine("View unavailable");}
                }));
                view.IsBackground=true;
                view.SetApartmentState(ApartmentState.MTA);
                view.Start();
                Note("START");
                Console.WriteLine("Keep SID4 Mirror Control Window visible. Do not move it or edit dialogs.");
                Console.WriteLine("Enter: check Save twice on each side, then exit.");
                Console.WriteLine("PREVIEW: also load a fixed test plan on the right and restore it. NO APPLY.");
                Console.WriteLine("Only choose PREVIEW when Load is confirmed to edit the plan without applying it.");
                Console.WriteLine("Other text: exit. Console focus will return to SID4.");
                string answer=Console.ReadLine();
                if(answer!="" && answer!="PREVIEW") {Note("CANCELLED");return 0;}
                bool preview=answer=="PREVIEW";
                Desktop device=new Desktop();
                device.Test(preview);
                Console.WriteLine("Save checks passed. No Apply.");
                if(!preview)return 0;
                Console.WriteLine("Plan restored. Current values unchanged. Press Enter to exit.");
                Console.WriteLine("For supervised runs only: first verify calibration, 52-channel map, approved limits,");
                Console.WriteLine("hardware interlocks and emergency stop locally. This program cannot read interlocks.");
                Console.WriteLine("Only if all are verified, type ARM to permit a bounded run from the Win11 dashboard.");
                if(Console.ReadLine()!="ARM")return 0;
                maxAbsolute=ReadBound("Approved maximum absolute mV",17000);
                maxStep=ReadBound("Approved maximum change per channel in mV",250);
                remaining=ReadBound("Maximum jobs (first supervised test: 1)",20);
                CheckLimits(lastKnown,lastKnown,maxAbsolute,maxStep);
                Console.WriteLine("Each verified job may change the mirror without another prompt.");
                Console.WriteLine("Keep this console open and the instrument supervised. Type ENABLE to continue.");
                if(Console.ReadLine()!="ENABLE")return 0;
                SetForegroundWindow(device.window);
                WaitUntil(delegate{return GetForegroundWindow()==device.window;},"Mirror not in front");
                device.Guard();
                Check(Same(lastKnown,device.Export("armed-left",true)),"Current changed while arming");
                authorized=true;
                Receiver.Publish(log+".limits",maxAbsolute+" "+maxStep+" "+remaining);
                Note("ARMED");
                Receiver.Serve(root,audit,Path.Combine(root,"00102.txt"),"apply",device);
                Note("END");
                return 0;
            }
        } catch(Exception error) {
            try {Note("STOP "+error.Message);} catch(Exception) {}
            Console.WriteLine("STOP - no retry. Inspect both panels. Local backup: "+folder);
            Console.WriteLine(error.Message);
            Console.WriteLine("Enter to exit.");
            Console.ReadLine();
            return 1;
        } finally {
            authorized=false;
            try {
                string ready=Path.Combine(root,"session.ready");
                if(File.Exists(ready) && File.ReadAllText(ready).StartsWith(Receiver.Session+" "))
                    File.Move(ready,ready+"."+Receiver.Session+".ended");
            } catch(Exception) {}
        }
    }
#endif
}
