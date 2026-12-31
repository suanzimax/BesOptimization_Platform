// Local, one-shot verification of a single reviewed field TXT. No device commit path.
#if PLAN_ONLY && PREVIEWCHECK && !STATION
using System;
using System.IO;
using System.Threading;
using System.Windows.Forms;

sealed partial class Desktop {
#if !PREVIEW_FIXTURE
    [STAThread] static int Main() {
        const string caption="SID4 | Plan check | No Apply";
        SetProcessDPIAware();
        try {
            Check(Path.GetFileName(root)=="SID4_Exchange" &&
                  new DriveInfo(Path.GetPathRoot(root)).DriveType==DriveType.Fixed &&
                  (File.GetAttributes(root)&FileAttributes.ReparsePoint)==0,"Use SID4_Exchange");
            Directory.CreateDirectory(audit);
            Check((File.GetAttributes(audit)&FileAttributes.ReparsePoint)==0,"Invalid local backup path");
            using(Mutex mx=new Mutex(false,@"Local\SID4_Desktop_Executor_v1")) {
                Check(mx.WaitOne(0,false),"Close the previous SID4 station before running this check.");
                Note("START");
                Receiver.Candidate(Path.Combine(root,testFile),digest,Path.Combine(root,"00102.txt"));
                Note("PLAN_ONLY "+testFile+" "+digest);
                DialogResult choice=MessageBox.Show(
                    "Keep Mirror Control Window visible. Continue only if Load edits the RIGHT plan only.\n\n"+
                    "Save both sides twice, load the following approved plan, verify and restore the old right plan.\n"+
                    testFile+"\n\nNo Apply. Do not touch the mouse or keyboard during the check.",
                    caption,MessageBoxButtons.YesNo,MessageBoxIcon.Question,MessageBoxDefaultButton.Button2);
                if(choice!=DialogResult.Yes){Note("CANCELLED");return 0;}
                Thread view=new Thread(new ThreadStart(delegate {
                    try {MirrorView.Main();} catch(Exception) {}
                }));
                view.IsBackground=true;
                view.SetApartmentState(ApartmentState.MTA);
                view.Start();
                new Desktop().Test(true);
                MessageBox.Show("Plan matched and restored. Current values unchanged. No Apply.",caption);
            }
            return 0;
        } catch(Exception error) {
            try {Note("STOP "+error.Message);} catch(Exception) {}
            MessageBox.Show("Stopped. No retry. Inspect both panels.\n"+error.Message+
                "\nLocal backup (if saved): "+folder,caption,MessageBoxButtons.OK,MessageBoxIcon.Warning);
            return 1;
        }
    }
#endif
}
#endif
