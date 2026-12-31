// Windows 7 / .NET 3.5. No shell, network listener, global mouse or key events.
using System;
using System.Text;
using System.Threading;
using System.Runtime.InteropServices;
using System.IO;
using System.Windows.Automation;
using System.Diagnostics;
using System.Collections.Generic;
using System.Windows.Forms;
using UI = System.Windows.Automation;

#if PREVIEWCHECK
sealed partial class Desktop {
#else
sealed class Desktop : IMirror {
#endif
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern IntPtr GetWindow(IntPtr h,int code);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] static extern bool IsWindowEnabled(IntPtr h);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr h);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr h,StringBuilder b,int n);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr h,StringBuilder b,int n);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h,out int pid);
    delegate bool Each(IntPtr h,IntPtr data);
    [DllImport("user32.dll")] static extern bool EnumWindows(Each cb,IntPtr data);
    static int Pid(IntPtr h){int p; GetWindowThreadProcessId(h,out p);return p;}
    static string Title(IntPtr h){StringBuilder b=new StringBuilder(256);GetWindowText(h,b,256);return b.ToString();}
    static IntPtr Unique(string title) {
        List<IntPtr> found=new List<IntPtr>();
        EnumWindows(delegate(IntPtr h,IntPtr unused) {
            if(IsWindowVisible(h) && Title(h)==title) found.Add(h);
            return true;
        },IntPtr.Zero);
        Receiver.Check(found.Count==1,"Expected one visible "+title);
        return found[0];
    }
#if DIALOG_FIXTURE
    readonly IntPtr window;
#else
    readonly IntPtr window=Unique("Mirror Control Window");
#endif
    readonly int pid;
#if !PREVIEWCHECK
    readonly string executable;
    public Desktop() {
        pid=Pid(window);
        Receiver.Check(pid==Pid(Unique("SID4")), "SID4 and Mirror Control Window process mismatch");
        executable=Process.GetProcessById(pid).MainModule.FileName;
        Console.WriteLine("SID4 PID "+pid+"  "+executable);
    }
    void Guard() {
        Receiver.Check(window==Unique("Mirror Control Window") && pid==Pid(window)
          && pid==Pid(Unique("SID4")) && Process.GetProcessById(pid).MainModule.FileName==executable
          && IsWindowEnabled(window) && !IsIconic(window) && GetForegroundWindow()==window,
          "Mirror Control Window must be foreground, enabled and unobstructed");
    }
#endif
#if !LOAD_CLICK_ONLY
    static string Label(AutomationElement el) {
        return el.Current.Name.Trim(' ', '&', '<','>','.').ToLowerInvariant();
    }
    static AutomationElementCollection Buttons(IntPtr h) {
        return AutomationElement.FromHandle(h).FindAll(TreeScope.Descendants,
            new PropertyCondition(AutomationElement.ControlTypeProperty,UI.ControlType.Button));
    }
#if !PREVIEWCHECK
    AutomationElement Button(string action,bool left) {
        AutomationElement panel=AutomationElement.FromHandle(window);
        System.Windows.Rect frame=panel.Current.BoundingRectangle;
        AutomationElement found=null;
        foreach(AutomationElement el in Buttons(window)) {
            if (Label(el)!=action || el.Current.ProcessId!=pid || el.Current.IsOffscreen) continue;
            System.Windows.Rect rect=el.Current.BoundingRectangle;
            if (rect.IsEmpty || !frame.Contains(rect)) continue;
            double x=(rect.X+rect.Width*.5-frame.X)/frame.Width;
            if(action!="apply" && (left ? x>=.48 : x<=.52)) continue;
            Receiver.Check(found==null,"Ambiguous "+action);
            found=el;
        }
        Receiver.Check(found!=null && found.Current.IsEnabled,
            "No accessible "+(action=="apply"?"":left?"left ":"right ")+action+" button");
        return found;
    }
#endif
    static InvokePattern InvokeOf(AutomationElement b) {
        object pattern;
        Receiver.Check(b.TryGetCurrentPattern(InvokePattern.Pattern,out pattern),"No InvokePattern");
        return (InvokePattern)pattern;
    }
#if !PREVIEWCHECK
    public void Inspect() {
        Console.WriteLine("Read-only check: mirror buttons");
        foreach(AutomationElement b in Buttons(window))
            Console.WriteLine(b.Current.Name+"   "+b.Current.BoundingRectangle+"  enabled="+b.Current.IsEnabled);
        InvokeOf(Button("save",true)); InvokeOf(Button("save",false)); InvokeOf(Button("load",false));
        Console.WriteLine("Both Save buttons and right Load are accessible.");
    }
#endif
    void EnsureDialog(IntPtr dialog,bool saving) {
        StringBuilder cls=new StringBuilder(100);
        GetClassName(dialog,cls,100);
        IntPtr owner=dialog;
        for(int n=0;n<6 && owner!=window && owner!=IntPtr.Zero;n++) owner=GetWindow(owner,4);
        string title=Title(dialog).ToLowerInvariant();
        bool expected=saving ? title.Contains("save") : title=="select a voltage file to load";
        Receiver.Check(dialog==GetForegroundWindow() && IsWindowEnabled(dialog) && Pid(dialog)==pid &&
            owner==window && cls.ToString()=="#32770" && expected, "Unexpected dialog; stopped");
    }
#endif
    static void WaitUntil(Func<bool> test,string error) {
        Stopwatch t=Stopwatch.StartNew();
        while(!test()) {
            Receiver.Check(t.ElapsedMilliseconds<4500,error);
            Thread.Sleep(45);
        }
    }
#if !LOAD_CLICK_ONLY
    void FileAction(bool saving,bool left,string path) {
        Guard();
#if PREVIEWCHECK
        HashSet<IntPtr> previous=VisibleSid4();
        PressFileButton(saving,left);
        CompletePreviewDialog(previous,saving,path);
#else
        InvokePattern action=InvokeOf(Button(saving?"save":"load",left));
        Guard();
        action.Invoke();
        WaitUntil(delegate{return GetForegroundWindow()!=window;},"File dialog not found");
        Thread.Sleep(140);
        IntPtr dlg=GetForegroundWindow();
        EnsureDialog(dlg,saving);
        AutomationElement root=AutomationElement.FromHandle(dlg);
        AutomationElement field=null,ok=null;
        foreach(AutomationElement el in root.FindAll(TreeScope.Descendants,
                new PropertyCondition(AutomationElement.ControlTypeProperty,UI.ControlType.Edit))) {
            if (el.Current.ProcessId!=pid || el.Current.IsOffscreen) continue;
            string label=Label(el);
            if (label!="file name:" && label!="file name" && el.Current.AutomationId!="1152") continue;
            Receiver.Check(field==null,"Ambiguous filename field");
            field=el;
        }
        foreach(AutomationElement b in Buttons(dlg)) {
            if (b.Current.AutomationId!="1" || b.Current.ProcessId!=pid || b.Current.IsOffscreen) continue;
            string label=Label(b);
            if(label!="ok" && label!=(saving?"save":"open")) continue;
            Receiver.Check(ok==null,"Ambiguous dialog action");
            ok=b;
        }
        Receiver.Check(field!=null && ok!=null,"Unsupported SID4 file dialog");
        ValuePattern value=(ValuePattern)field.GetCurrentPattern(ValuePattern.Pattern);
        EnsureDialog(dlg,saving);
        value.SetValue(path);
        Thread.Sleep(80);
        Receiver.Check(value.Current.Value==path && File.Exists(path)!=saving,"File path mismatch");
        EnsureDialog(dlg,saving);
        InvokeOf(ok).Invoke();
#endif
        WaitUntil(delegate{return GetForegroundWindow()==window && IsWindowEnabled(window);},
                  "Unexpected prompt or SID4 did not return");
        Guard();
        if(saving) {
            WaitUntil(delegate{
                try {using(FileStream f=File.Open(path,FileMode.Open,FileAccess.Read,FileShare.None))return f.Length>0;}
                catch(IOException){return false;}
            },"No fresh readback");
        }
        Thread.Sleep(95);
    }
    public void Save(bool left,string file){FileAction(true,left,file);}
    public void Load(string file){FileAction(false,false,file);}
#if !PREVIEWCHECK
    public void Apply(){
        Guard();
        InvokePattern apply=InvokeOf(Button("apply",false));
        Guard();
        apply.Invoke();
    }

    [STAThread] static int Main() {
        try {
            using(Mutex mutex=new Mutex(false,@"Local\SID4_Desktop_Executor_v1")) {
                Receiver.Check(mutex.WaitOne(0,false),"An executor is already active");
                Desktop d=new Desktop();
                d.Inspect();
                Console.WriteLine("Enter = exit inspection | PREVIEW = Load only | APPLY = allow one Apply per verified task");
                Console.WriteLine("Verify executable above, mirror limits, 52-channel mapping and local interlocks first.");
                string input=Console.ReadLine();
                if(input!="PREVIEW" && input!="APPLY") return 0;
                string folder;
                using(FolderBrowserDialog picker=new FolderBrowserDialog()){
                    picker.Description="Select the local SID4_Exchange directory";
                    picker.ShowNewFolderButton=false;
                    if(picker.ShowDialog()!=DialogResult.OK) return 0;
                    folder=picker.SelectedPath;
                }
                Receiver.Check(Path.GetFileName(folder)=="SID4_Exchange" &&
                      new DriveInfo(Path.GetPathRoot(folder)).DriveType==DriveType.Fixed,
                      "Select a local fixed-disk SID4_Exchange directory");
                string audit=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                           "SID4_Receipts");
                Console.WriteLine("Keep Mirror Control Window in front. Close this console to end the session.");
                Receiver.Serve(folder,audit,Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"00102.txt"),
                               input.ToLowerInvariant(),d);
            }
            return 0;
        } catch(Exception e) {
            Console.WriteLine("STOP: "+e.Message);
            Console.WriteLine("Please review SID4 locally. Press Enter to exit.");
            Console.ReadLine();
            return 1;
        }
    }
#endif
#endif
}
