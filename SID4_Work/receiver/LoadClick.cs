// Local one-shot check of the right Load button. No file path, OK action, or job channel.
#if LOAD_CLICK_ONLY && PREVIEWCHECK && !STATION
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Threading;
using System.Windows.Forms;

sealed partial class Desktop {
    static bool CancelLabel(string text) {
        text=text.Replace("&","").Trim();
        return String.Equals(text,"Cancel",StringComparison.OrdinalIgnoreCase) ||
               text=="\u53d6\u6d88" || text=="\u53d6\u6d88(C)";
    }
    void ClickAndObserve() {
        Guard();
        HashSet<IntPtr> previous=VisibleSid4();
        foreach(IntPtr h in previous) Check(ClassOf(h)!="#32770","Existing dialog. No click.");
        Stopwatch t=Stopwatch.StartNew();
        Note("LOAD_CLICK_REQUESTED");
        PressChecked(new System.Drawing.Point(523,425));
        Note("LOAD_BUTTON_SENT");
        IntPtr dlg=IntPtr.Zero;
        while(t.ElapsedMilliseconds<9000) {
            IntPtr candidate=FindFileDialog(previous,false);
            if(candidate!=IntPtr.Zero && GetForegroundWindow()==candidate) {
                Thread.Sleep(100);
                if(MatchDialog(candidate,previous,false) && GetForegroundWindow()==candidate) {
                    dlg=candidate;
                    break;
                }
            }
            Thread.Sleep(40);
        }
        Check(dlg!=IntPtr.Zero,"No confirmed Load dialog. No retry.");
        Note("LOAD_DIALOG_VERIFIED "+t.ElapsedMilliseconds+"ms");
        IntPtr cancel=IntPtr.Zero;
        while(t.ElapsedMilliseconds<11000) {
            if(!MatchDialog(dlg,previous,false) || GetForegroundWindow()!=dlg) break;
            IntPtr c=GetDlgItem(dlg,2);
            if(c!=IntPtr.Zero && Pid(c)==pid && GetAncestor(c,2)==dlg &&
               ClassOf(c)=="Button" && IsWindowVisible(c) && IsWindowEnabled(c) && CancelLabel(Title(c))) {
                cancel=c;
                break;
            }
            Thread.Sleep(40);
        }
        Check(cancel!=IntPtr.Zero && GetForegroundWindow()==dlg && MatchDialog(dlg,previous,false) &&
              GetDlgItem(dlg,2)==cancel && CancelLabel(Title(cancel)) && GetAncestor(cancel,2)==dlg,
              "Load dialog detected. Close manually with Cancel.");
        IntPtr ignored;
        SendMessageTimeout(cancel,0x00F5,IntPtr.Zero,IntPtr.Zero,2,1800,out ignored);
        WaitUntil(delegate{return !IsWindowVisible(dlg) && IsWindowEnabled(window) &&
                                   Pid(window)==pid && SameProcess();},"Cancel not confirmed. Inspect dialog.");
        Note("LOAD_CLICK_OK CANCEL_CONFIRMED");
    }
#if !LOAD_CLICK_TEST
    [STAThread] static int Main() {
        const string caption="SID4 | Load button check";
        SetProcessDPIAware();
        try {
            Check(Path.GetFileName(root)=="SID4_Exchange" &&
                  new DriveInfo(Path.GetPathRoot(root)).DriveType==DriveType.Fixed &&
                  (File.GetAttributes(root)&FileAttributes.ReparsePoint)==0,"Use SID4_Exchange");
            using(Mutex mx=new Mutex(false,@"Local\SID4_Desktop_Executor_v1")) {
                Check(mx.WaitOne(0,false),"Another SID4 check is running");
                Note("START");
                Note("CLICK_ONLY");
                new Desktop().ClickAndObserve();
            }
            MessageBox.Show("Load opened the voltage chooser. Cancel confirmed. No file selected.",caption);
            return 0;
        } catch(Exception e) {
            try {Note("STOP "+e.Message);} catch(Exception) {}
            MessageBox.Show("Stopped. No retry. If a dialog remains, use Cancel.\n"+e.Message,
                            caption,MessageBoxButtons.OK,MessageBoxIcon.Warning);
            return 1;
        }
    }
#endif
}
#endif
