// Own-process smoke test, not part of the deployable station.
#if DIALOG_FIXTURE
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Threading;
using System.Windows.Forms;
using System.Collections.Generic;
sealed partial class Desktop {
    Desktop(IntPtr self) {
        window=self;
        pid=Pid(self);
        Check(pid==Process.GetCurrentProcess().Id,"Test owner must be this process");
        started=Process.GetCurrentProcess().StartTime.Ticks;
    }
    [STAThread] static int Main() {
        SetProcessDPIAware();
        Directory.CreateDirectory(folder);
        Console.WriteLine(folder);
        using(Form own=new Form()) {
            own.Text="SID4 - Local dialog test (no device)";
            own.StartPosition=FormStartPosition.CenterScreen;
            own.Size=new Size(400,140);
            own.Show();
            if(!IsWindowVisible(own.Handle)){own.Hide();own.Show();}
            own.Activate();
            Application.DoEvents();
            Desktop test=new Desktop(own.Handle);
            string file=Path.Combine(folder,"test 52 channels.txt");
            foreach(bool saving in new bool[]{true,false}) {
                // The test process starts without an interactive console. Do not start
                // the dialog worker until our own WinForms owner is active.
                own.Activate();
                Stopwatch ready=Stopwatch.StartNew();
                while(ready.ElapsedMilliseconds<550 || GetForegroundWindow()!=own.Handle) {
                    Check(ready.ElapsedMilliseconds<4000,"Test owner not foreground");
                    Application.DoEvents();
                    Thread.Sleep(20);
                }
                HashSet<IntPtr> previous=test.VisibleSid4();
                Exception fault=null;
                Thread check=new Thread(new ThreadStart(delegate {
                    try {test.CompletePreviewDialog(previous,saving,file);}
                    catch(Exception e) {fault=e;Console.WriteLine(e.Message);Environment.Exit(2);}
                }));
                check.IsBackground=true;
                check.SetApartmentState(ApartmentState.MTA);
                using(FileDialog dlg=saving?(FileDialog)new SaveFileDialog():new OpenFileDialog()) {
                    dlg.Title=saving?SaveCaption:LoadCaption;
                    dlg.InitialDirectory=folder;
                    dlg.Filter="Text (*.txt)|*.txt";
                    dlg.AddExtension=true;dlg.RestoreDirectory=true;
                    check.Start();
                    if(dlg.ShowDialog(own)!=DialogResult.OK || dlg.FileName!=file) return 4;
                    if(saving)File.WriteAllBytes(file,File.ReadAllBytes(Path.Combine(root,"00102.txt")));
                    else Check(Receiver.Parse(File.ReadAllBytes(file),true,false).Length==52,"fixture mismatch");
                    while(!check.Join(15))Application.DoEvents();
                    if(fault!=null) return 3;
                    Console.WriteLine(saving?"Save: exact filename and write OK":"Open: exact filename and 52 channels OK");
                }
            }
            own.Close();
        }
        return 0;
    }
}
#endif
