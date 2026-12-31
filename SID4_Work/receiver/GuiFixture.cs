// Local executable used only by test_gui_loop.py. No network or physical device.
// Window, dialogs, input checks, BO targets and feedback run together in a temporary folder.
#if LOCAL_E2E && TEST && DIALOG_FIXTURE && STATION && PREVIEW_FIXTURE
using System;
using System.Diagnostics;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Text;
using System.Threading;
using System.Windows.Forms;

sealed partial class Desktop {
    Desktop(IntPtr own) {
        window=own;
        pid=Pid(own);
        Check(pid==Process.GetCurrentProcess().Id && pid>0,"Not this test process");
        started=Process.GetCurrentProcess().StartTime.Ticks;
    }
    public static void RunOnlyHere(IntPtr own) {
        try {
            Check(Path.GetFileName(root)=="SID4_Exchange" && File.Exists(Path.Combine(root,"offline.fixture")),
                  "No test marker");
            VerifyDirectory();
            Desktop test=new Desktop(own);
            test.Guard();
            Note("START");
            test.Test(true);
            Check(Same(lastKnown,test.Export("armed-left",true)),"post-preview readback");
            maxAbsolute=17000; maxStep=250; remaining=2;
            authorized=true;
            Receiver.Publish(log+".limits","17000 250 2");
            Receiver.Serve(root,audit,Path.Combine(root,"00102.txt"),"apply",test);
            Check(remaining==0,"Unexpected job count");
            Console.WriteLine("PASS: local-only fixture completed two jobs");
            Environment.Exit(0);
        } catch(Exception ex) {
            Console.Error.WriteLine(ex.ToString());
            Environment.Exit(2);
        }
    }
}

sealed class GuiFixture : Form {
    readonly string directory=AppDomain.CurrentDomain.BaseDirectory;
    string left,right;
    readonly Bitmap reference;
    bool inside;
    [System.Runtime.InteropServices.DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    GuiFixture() {
        Text="Mirror Control Window";
        FormBorderStyle=FormBorderStyle.None;
        AutoScaleMode=AutoScaleMode.None;
        StartPosition=FormStartPosition.CenterScreen;
        ClientSize=new Size(700,571);
        using(Stream s=Assembly.GetExecutingAssembly().GetManifestResourceStream("reference.png"))
        using(Bitmap img=new Bitmap(s))reference=new Bitmap(img);
        left=right=File.ReadAllLines(Path.Combine(directory,"00102.txt"))[0];
    }
    protected override void OnPaint(PaintEventArgs e) {
        e.Graphics.DrawImageUnscaled(reference,0,0);
        e.Graphics.FillRectangle(Brushes.DarkBlue,0,0,700,30);
        e.Graphics.DrawString("OFFLINE TEST   /   No instrument   /   Windows dialogs",SystemFonts.CaptionFont,Brushes.White,8,4);
    }
    protected override void OnMouseUp(MouseEventArgs e) {
        base.OnMouseUp(e);
        if(inside || e.Button!=MouseButtons.Left)return;
        Point p=e.Location;
        if(p==new Point(342,303)) {
            if(left==right)Environment.Exit(7);
            left=right;
            File.AppendAllText(Path.Combine(directory,"simulated-actions.log"),"APPLY\n");
            return;
        }
        bool current=p==new Point(201,425);
        bool save=current || p==new Point(470,425);
        if(!save && p!=new Point(523,425))Environment.Exit(8);
        inside=true;
        BeginInvoke(new MethodInvoker(delegate {
            try {FileAction(save,current);}
            catch(Exception error){Console.Error.WriteLine(error);Environment.Exit(6);}
            finally {inside=false;}
        }));
    }
    void FileAction(bool save,bool current) {
        using(FileDialog dlg=save?(FileDialog)new SaveFileDialog():new OpenFileDialog()) {
            dlg.Title=save?"Select a voltage file to save to disk":"Select a voltage file to load";
            dlg.Filter="Text (*.txt)|*.txt";dlg.InitialDirectory=directory;
            dlg.RestoreDirectory=true;
            if(dlg.ShowDialog(this)!=DialogResult.OK)throw new Exception("Cancelled fixture dialog");
            string file=Path.GetFullPath(dlg.FileName);
            if(!file.StartsWith(Path.Combine(directory,"test-audit")+Path.DirectorySeparatorChar,
                    StringComparison.OrdinalIgnoreCase))throw new Exception("Outside fixture");
            if(save) {
                string label=current?"Applied voltages":"Set-up";
                string stamp=DateTime.Now.ToString("M/d/yyyy h:mm:ss tt",CultureInfo.InvariantCulture);
                using(FileStream handle=new FileStream(file,FileMode.CreateNew,FileAccess.Write,FileShare.None)) {
                    byte[] data=Encoding.ASCII.GetBytes((current?left:right)+"\r\n"+label+"\t"+stamp);
                    handle.Write(data,0,data.Length);
                }
            } else right=File.ReadAllLines(file)[0];
            File.AppendAllText(Path.Combine(directory,"simulated-actions.log"),
                               (save?(current?"SAVE_L":"SAVE_R"):"LOAD")+"\n");
        }
    }
    [STAThread] public static int Main() {
        SetProcessDPIAware();
        Application.EnableVisualStyles();
        using(Form owner=new Form())
        using(GuiFixture mock=new GuiFixture()){
            owner.Text="SID4 - Offline GUI fixture";
            owner.StartPosition=FormStartPosition.CenterScreen;
            owner.Size=new Size(290,90);
            owner.Show();
            if(!owner.Visible){owner.Hide();owner.Show();}
            mock.Shown+=delegate {
                mock.Activate();
                IntPtr own=mock.Handle;
                Thread t=new Thread(new ThreadStart(delegate { Thread.Sleep(600);Desktop.RunOnlyHere(own); }));
                t.IsBackground=true;t.SetApartmentState(ApartmentState.MTA);t.Start();
            };
            mock.Owner=owner;
            Application.Run(mock);
        }
        return 3;
    }
}
#endif
