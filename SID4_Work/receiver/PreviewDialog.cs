// File-dialog validation for the attended SID4 preview only.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Automation;
using UI = System.Windows.Automation;

sealed partial class Desktop {
    const string SaveCaption="Select a voltage file to save to disk";
    const string LoadCaption="Select a voltage file to load";
    [DllImport("user32.dll")] static extern IntPtr GetDlgItem(IntPtr h,int id);
    [DllImport("user32.dll")] static extern bool IsWindow(IntPtr h);

    HashSet<IntPtr> VisibleSid4() {
        HashSet<IntPtr> result=new HashSet<IntPtr>();
        EnumWindows(delegate(IntPtr h,IntPtr unused) {
            if(IsWindowVisible(h) && Pid(h)==pid) result.Add(h);
            return true;
        },IntPtr.Zero);
        return result;
    }
    static string ClassOf(IntPtr h) {
        StringBuilder text=new StringBuilder(96);
        GetClassName(h,text,text.Capacity);
        return text.ToString();
    }
    static bool AllowedTitle(string title,bool saving,string button) {
        string t=title.ToLowerInvariant().Trim();
        if(t.Contains("overwrite") || t.Contains("replace") || t.Contains("confirm") ||
            t.Contains("error") || t.Contains("delete")) return false;
        if(!saving) return (button=="open" || button=="ok") &&
            (t=="select a voltage file to load" || (t.Contains("voltage") && t.Contains("load"))
             || (t=="open" && button=="open"));
        if(t.Contains("open") || t.Contains("load")) return false;
        if(button!="save" && button!="ok") return false;
        return t.Contains("save") || (t.Contains("voltage") && (t.Contains("write") || t.Contains("export")))
            || (button=="save" && (t.Contains("file") || t.Contains("voltage")));
    }
    bool Related(IntPtr h) {
        int unused;
        IntPtr owner=GetWindow(h,4);
        for(int i=0;i<8 && owner!=IntPtr.Zero;i++) {
            if(owner==window) return true;
            if(Pid(owner)!=pid) return false;
            string t=Title(owner);
            if(t=="SID4" || t.StartsWith("SID4 - ") || t.StartsWith("SID4 v")) return true;
            owner=GetWindow(owner,4);
        }
        return !IsWindowEnabled(window) &&
            GetWindowThreadProcessId(h,out unused)==GetWindowThreadProcessId(window,out unused);
    }
    bool MatchDialog(IntPtr h,HashSet<IntPtr> previous,bool saving) {
        return h!=IntPtr.Zero && h!=window && Pid(h)==pid
            && !previous.Contains(h) && IsWindowVisible(h) && IsWindowEnabled(h)
            && ClassOf(h)=="#32770" && CaptionMatches(Title(h),saving)
            && Related(h) && Pid(window)==pid && SameProcess();
    }
    static bool CaptionMatches(string caption,bool saving) {
        return String.Equals(caption.Trim(),saving?SaveCaption:LoadCaption,StringComparison.OrdinalIgnoreCase);
    }
    static bool MainFrame(string cls,string title) {
        return cls=="LVFrame" && (title=="SID4" || title.StartsWith("SID4 - ") || title.StartsWith("SID4 v"));
    }
    bool IsMain(IntPtr h) {
        return h!=IntPtr.Zero && Pid(h)==pid && MainFrame(ClassOf(h),Title(h));
    }
    IntPtr FindFileDialog(HashSet<IntPtr> previous,bool saving) {
        IntPtr match=IntPtr.Zero;
        foreach(IntPtr h in VisibleSid4()) {
            if(previous.Contains(h) || ClassOf(h)!="#32770") continue;
            if(!MatchDialog(h,previous,saving)) continue;
            Check(match==IntPtr.Zero,"More than one voltage file dialog");
            match=h;
        }
        return match;
    }
#if !LOAD_CLICK_ONLY
    void FocusDialog(IntPtr dlg,HashSet<IntPtr> previous,bool saving) {
        Check(MatchDialog(dlg,previous,saving),"Original file dialog closed or changed");
        IntPtr fg=GetForegroundWindow();
        // A newly created common dialog can be visible before its focus is established.
        // Wait without sending input. Never reactivate over another application.
        Stopwatch settle=Stopwatch.StartNew();
        while(fg!=dlg && fg!=window && !IsMain(fg) && settle.ElapsedMilliseconds<750) {
            Check(fg==IntPtr.Zero || Pid(fg)==pid,"Another application has focus. No input sent.");
            Check(MatchDialog(dlg,previous,saving),"Original dialog lost while waiting for focus");
            Thread.Sleep(25);
            fg=GetForegroundWindow();
        }
        if(fg!=dlg) {
            Check(fg==window || IsMain(fg),"Unexpected foreground. No input sent.");
            Check(FindFileDialog(previous,saving)==dlg,"No unique file dialog");
            Note("Restoring focus to original voltage dialog");
            SetForegroundWindow(dlg);
            Stopwatch wait=Stopwatch.StartNew();
            while(GetForegroundWindow()!=dlg && wait.ElapsedMilliseconds<550) Thread.Sleep(15);
        }
        Check(GetForegroundWindow()==dlg && MatchDialog(dlg,previous,saving),"Voltage dialog cannot be focused");
    }
    // LabVIEW can briefly return to the mirror before activating its main frame.
    // Only a just-closed, verified file dialog is allowed this settling interval.
    void ReturnToPanel(IntPtr dlg) {
        Stopwatch wait=Stopwatch.StartNew();
        bool refocused=false;
        long since=-1, mainSince=-1;
        while(wait.ElapsedMilliseconds<6500) {
            Check(Pid(window)==pid && IsWindowVisible(window) && !IsIconic(window),
                  "Mirror disappeared while closing file dialog");
            IntPtr fg=GetForegroundWindow();
            if(fg!=IntPtr.Zero && Pid(fg)!=pid)
                throw new InvalidOperationException("Another application has focus after file dialog. No input sent.");
            bool closed=!IsWindowVisible(dlg);
            if(closed && IsWindowEnabled(window)) {
                foreach(IntPtr h in VisibleSid4())
                    Check(ClassOf(h)!="#32770","Another SID4 dialog is still open");
                if(fg==window) {
                    if(since<0) since=wait.ElapsedMilliseconds;
                    if(wait.ElapsedMilliseconds-since>=450) {
#if DIALOG_FIXTURE && !LOCAL_E2E
                        Check(pid==Process.GetCurrentProcess().Id && SameProcess() &&
                              GetForegroundWindow()==window,"Local dialog owner changed");
#else
                        Guard();
#endif
                        return;
                    }
                } else {
                    since=-1;
                    if(fg!=IntPtr.Zero && fg!=dlg && !IsMain(fg))
                        throw new InvalidOperationException("Unexpected SID4 window after file dialog");
                    if(IsMain(fg)) {
                        if(mainSince<0) mainSince=wait.ElapsedMilliseconds;
                        if(!refocused && wait.ElapsedMilliseconds-mainSince>=160) {
                            Check(Unique("Mirror Control Window")==window && SameProcess() &&
                                  GetForegroundWindow()==fg && IsMain(fg),"SID4 focus changed during handoff");
                            refocused=true;
                            Note("Returning from SID4 main frame to original mirror");
                            SetForegroundWindow(window);
                        }
                    }
                }
            } else since=-1;
            if(!IsMain(fg))mainSince=-1;
            Thread.Sleep(30);
        }
        throw new InvalidOperationException("Mirror focus not stable after dialog: "+Summary(GetForegroundWindow()));
    }
    static bool Filename(AutomationElement edit) {
        string name=Label(edit).TrimEnd(':');
        string id=edit.Current.AutomationId;
        if(name=="file name" || id=="1152" || id=="1148") return true;
        if(id!="1001") return false;
        AutomationElement p=TreeWalker.ControlViewWalker.GetParent(edit);
        for(int i=0;i<3 && p!=null;i++,p=TreeWalker.ControlViewWalker.GetParent(p))
            if(p.Current.AutomationId=="1148" || p.Current.AutomationId=="FileNameControlHost") return true;
        return false;
    }
    static bool ActionName(string label,bool saving) {
        return label=="ok" || label==(saving?"save":"open");
    }
    static string ActionKind(AutomationElement b) {
        string action=Label(b).TrimEnd(' ',':').Replace("&","").Trim();
        if(action=="保存(s)" || action=="保存")return "save";
        if(action=="打开(o)" || action=="打开")return "open";
        if(action=="确定" || action=="确定(o)")return "ok";
        return action;
    }
    static bool CommandId(string id) {
        return id=="1" || id=="CommandButton_1" || id=="IDOK";
    }
    // Win7 can expose OK as a split button, sometimes without IDOK.
    AutomationElement FindPrimary(IntPtr dlg,bool saving) {
        AutomationElement result=null;
        int named=0,identified=0;
        AutomationElementCollection elements=AutomationElement.FromHandle(dlg).FindAll(
            TreeScope.Descendants,new OrCondition(
                new PropertyCondition(AutomationElement.ControlTypeProperty,UI.ControlType.Button),
                new PropertyCondition(AutomationElement.ControlTypeProperty,UI.ControlType.SplitButton)));
        foreach(AutomationElement b in elements) {
            if(b.Current.ProcessId!=pid || b.Current.IsOffscreen || !b.Current.IsEnabled) continue;
            if(!ActionName(ActionKind(b),saving)) continue;
            object pattern;
            if(!b.TryGetCurrentPattern(InvokePattern.Pattern,out pattern)) continue;
            named++;
            if(CommandId(b.Current.AutomationId)) {identified++;result=b;}
            else if(identified==0) result=b;
        }
        Check(identified<=1 && (identified==1 || named<=1),"Multiple possible confirmation buttons");
        return result;
    }
    void ConfirmVoltageFile(IntPtr dlg,HashSet<IntPtr> previous,bool saving,string path,AutomationElement field) {
        object pattern;
        Check(field.TryGetCurrentPattern(ValuePattern.Pattern,out pattern),"No editable filename");
        ValuePattern value=(ValuePattern)pattern;
        FocusDialog(dlg,previous,saving);
        Check(!value.Current.IsReadOnly && File.Exists(path)!=saving,"Dialog changed");
        value.SetValue(path);
        Thread.Sleep(95);
        FocusDialog(dlg,previous,saving);
        Check(value.Current.Value==path && File.Exists(path)!=saving,"Filename verification failed");
        Note("Exact filename confirmed");
        AutomationElement ok=FindPrimary(dlg,saving);
        for(int retry=0;ok==null && retry<5;retry++) {
            Thread.Sleep(80);
            FocusDialog(dlg,previous,saving);
            ok=FindPrimary(dlg,saving);
        }
        if(ok!=null) {
            string label=ActionKind(ok);
            Check(AllowedTitle(Title(dlg),saving,label),"Wrong dialog action");
            InvokePattern go=InvokeOf(ok);
            FocusDialog(dlg,previous,saving);
            Check(value.Current.Value==path && File.Exists(path)!=saving && ok.Current.IsEnabled &&
                  ActionKind(ok)==label,"Final name or button check failed");
            Note("Invoking verified "+label);
            go.Invoke();
        } else if(TryNativeOk(dlg,previous,saving,path,value)) {
            Note("Confirmed by native voltage dialog button");
        } else {
#if STATION || DIALOG_FIXTURE || PLAN_ONLY
            throw new InvalidOperationException("No unambiguous file confirmation. No click sent.");
#else
            // Never guess the location of OK. A local operator can confirm the
            // prefilled name in a dialog that exposes no accessible button.
            Note("No unique accessible action. Waiting for operator OK in existing voltage dialog.");
            Stopwatch wait=Stopwatch.StartNew();
            while(IsWindowVisible(dlg)) {
                Check(wait.ElapsedMilliseconds<45000,"No manual confirmation within 45 seconds");
                if(IsWindowEnabled(dlg)) {
                    try {Check(value.Current.Value==path,"Operator changed the filename");}
                    catch(ElementNotAvailableException){Check(!IsWindowVisible(dlg),"Lost filename control");}
                }
                Thread.Sleep(150);
            }
#endif
        }
        ReturnToPanel(dlg);
    }
    bool TryNativeOk(IntPtr dlg,HashSet<IntPtr> previous,bool saving,string path,ValuePattern value) {
        IntPtr ok=GetDlgItem(dlg,1);
        if(ok==IntPtr.Zero || ClassOf(ok)!="Button" || Pid(ok)!=pid || GetAncestor(ok,2)!=dlg ||
           !IsWindowVisible(ok) || !IsWindowEnabled(ok)) return false;
        string name=ActionKind(AutomationElement.FromHandle(ok));
        if(!ActionName(name,saving) || !AllowedTitle(Title(dlg),saving,name)) return false;
        FocusDialog(dlg,previous,saving);
        Check(GetDlgItem(dlg,1)==ok && value.Current.Value==path && File.Exists(path)!=saving,"Native command changed");
        IntPtr result;
        Check(SendMessageTimeout(ok,0x00F5,IntPtr.Zero,IntPtr.Zero,2,2500,out result)!=IntPtr.Zero
              || !IsWindowVisible(dlg),"Native OK timed out. No second click.");
        return true;
    }
    string Summary(IntPtr h) {
        if(h==IntPtr.Zero || h==window || Pid(h)!=pid) return "no new SID4 window";
        // Do not collect field values, directory listings or another application's text.
        string t=Title(h).Trim();
        if(t.Length>85 || t.IndexOfAny(new char[]{'\\','/',':','\r','\n'})>=0) t="[omitted]";
        return "class="+ClassOf(h)+" title="+t+" related="+Related(h)+" enabled="+IsWindowEnabled(h);
    }
    void CompletePreviewDialog(HashSet<IntPtr> previous,bool saving,string path) {
#if STATION
        if(jobKey!=null) {
            string id=jobKey.Split(' ')[0];
            string file=Path.GetFileName(path);
            Check(Path.GetDirectoryName(path)==audit && (saving?
                Array.Exists(new string[]{"before","right","guardL","guardR","left1","left2"},
                delegate(string side){return file==id+"."+side+".txt";}):file==id+".txt"),"Unexpected job file");
        } else
#endif
        Check(Path.GetDirectoryName(path)==folder && Path.GetExtension(path)==".txt","Wrong audit path");
        Stopwatch timer=Stopwatch.StartNew();
        IntPtr dlg=IntPtr.Zero;
        string reason="no file dialog";
        bool described=false;
        while(timer.ElapsedMilliseconds<10500) {
            IntPtr h=GetForegroundWindow();
            if(h==IntPtr.Zero) {Thread.Sleep(60);continue;}
            if(Pid(h)!=pid) {Thread.Sleep(100);Check(GetForegroundWindow()!=h,"Focus left SID4");continue;}
            if(dlg==IntPtr.Zero) {
                dlg=FindFileDialog(previous,saving);
#if DIALOG_FIXTURE
                if(dlg==IntPtr.Zero && !described && ClassOf(h)=="#32770") {
                    Console.WriteLine("owner="+Title(window)+" visible="+IsWindowVisible(window)+" same="+SameProcess()+
                        " caption="+CaptionMatches(Title(h),saving)+" previous="+previous.Contains(h)+" child="+(h==window)+
                        " from-list="+VisibleSid4().Contains(h)+" match="+MatchDialog(h,previous,saving));
                    described=true;
                }
#endif
                if(dlg==IntPtr.Zero) {reason=Summary(h);Thread.Sleep(45);continue;}
                Note("New "+Summary(dlg));
            }
            Check(IsWindow(dlg) && IsWindowVisible(dlg),"Original voltage dialog closed before entry");
            FocusDialog(dlg,previous,saving);
            AutomationElement field=null;
            int fields=0;
            try {
                AutomationElement pane=AutomationElement.FromHandle(dlg);
                foreach(AutomationElement el in pane.FindAll(TreeScope.Descendants,
                         new PropertyCondition(AutomationElement.ControlTypeProperty,UI.ControlType.Edit))) {
                    if(el.Current.ProcessId!=pid || el.Current.IsOffscreen || !el.Current.IsEnabled) continue;
                    if(Filename(el)) {fields++;field=el;}
                }
            } catch(ElementNotAvailableException) {Thread.Sleep(90);continue;}
            reason="filename controls="+fields;
            if(!described) {Note(reason);described=true;}
            Check(fields<=1,"Ambiguous "+reason);
            if(field==null) {Thread.Sleep(100);continue;}
            ConfirmVoltageFile(dlg,previous,saving,path,field);
            return;
        }
        throw new InvalidOperationException("Dialog check timed out: "+reason);
    }
#if PREVIEW_FIXTURE
    static void DialogPolicyTests() {
        Check(ActionName("ok",true) && ActionName("open",false) && !ActionName("open",true)
              && !ActionName("cancel",true) && !ActionName("apply",false),"Command selection");
        Check(CaptionMatches(SaveCaption,true) && !CaptionMatches(SaveCaption,false),"Save dialog identity");
        Check(CaptionMatches(LoadCaption,false) && !CaptionMatches(LoadCaption,true),"Load dialog identity");
        Check(!CaptionMatches("Save As",true) && !CaptionMatches("SID4",true),"No generic dialog");
        Check(MainFrame("LVFrame","SID4") && !MainFrame("#32770","SID4") &&
              !MainFrame("LVFrame","Unrelated"),"Only SID4 frame");
        Check(AllowedTitle("Select a voltage file to load",false,"ok"),"Load dialog");
        Check(AllowedTitle("Save As",true,"save"),"Save As dialog");
        Check(AllowedTitle("Select a file to save voltages",true,"ok"),"Voltage save dialog");
        Check(!AllowedTitle("Select a voltage file to load",true,"ok"),"Rejected Load on save");
        Check(!AllowedTitle("Confirm Save As",true,"save"),"Rejected confirmation");
        Check(!AllowedTitle("Save As",false,"save"),"Rejected Save on load");
        Check(!AllowedTitle("Unknown",true,"ok"),"Rejected unknown");
    }
#endif
#endif
}
