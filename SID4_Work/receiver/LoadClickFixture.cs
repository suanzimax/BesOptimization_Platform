#if LOAD_CLICK_TEST && LOAD_CLICK_ONLY
using System;
using System.Windows.Forms;
using System.Threading;
using System.Drawing;
using System.Diagnostics;
using System.Reflection;
using System.IO;

sealed partial class Desktop {
    Desktop(IntPtr w) {
        window=w;
        pid=Pid(w);
        Check(pid==Process.GetCurrentProcess().Id,"Only the test window is permitted.");
        started=Process.GetCurrentProcess().StartTime.Ticks;
    }
    public static void RunTest(IntPtr w) {
        try {
            Directory.CreateDirectory(folder);
            new Desktop(w).ClickAndObserve();
            Check(ClickFixture.hits==1 && ClickFixture.cancelled,"Wrong click count or missing Cancel");
            Check(!CancelLabel("Open") && !CancelLabel("OK") &&
                  !CaptionMatches(SaveCaption,false),"Invalid label accepted");
            Console.WriteLine("PASS: startup focus loss, stable return, one Load, native chooser, Cancel confirmed, no selection.");
            Environment.Exit(0);
        } catch(Exception ex){Console.Error.WriteLine(ex.Message);Environment.Exit(2);}
    }
}

sealed class ClickFixture : Form {
    public static volatile int hits;
    public static volatile bool cancelled;
    static readonly Stopwatch resumed=new Stopwatch();
    static bool lost;
    readonly Bitmap reference;
    ClickFixture() {
        FormBorderStyle=FormBorderStyle.None;AutoScaleMode=AutoScaleMode.None;
        Text="Mirror Control Window";ClientSize=new Size(700,571);
        StartPosition=FormStartPosition.CenterScreen;
        using(Stream st=Assembly.GetExecutingAssembly().GetManifestResourceStream("reference.png"))
        using(Bitmap img=new Bitmap(st)) reference=new Bitmap(img);
    }
    protected override void OnPaint(PaintEventArgs e) {
        e.Graphics.DrawImageUnscaled(reference,0,0);
        e.Graphics.FillRectangle(Brushes.DarkBlue,0,0,700,30);
        e.Graphics.DrawString("LOCAL DIALOG TEST ONLY",SystemFonts.CaptionFont,Brushes.White,8,4);
    }
    protected override void OnMouseUp(MouseEventArgs e) {
        if(!lost || resumed.ElapsedMilliseconds<690) Environment.Exit(6);
        if(e.X!=523 || e.Y!=425 || e.Button!=MouseButtons.Left || ++hits!=1) Environment.Exit(3);
        BeginInvoke(new MethodInvoker(delegate {
            using(OpenFileDialog dlg=new OpenFileDialog()) {
                dlg.Title="Select a voltage file to load";
                dlg.InitialDirectory=Path.GetTempPath();
                dlg.RestoreDirectory=true;
                if(dlg.ShowDialog(this)!=DialogResult.Cancel) Environment.Exit(4);
                cancelled=true;
            }
        }));
    }
    [STAThread] static int Main() {
        Application.EnableVisualStyles();
        using(Form parent=new Form())
        using(ClickFixture f=new ClickFixture()) {
            parent.Text="SID4 - Load click test"; parent.Show();
            if(!parent.Visible){parent.Hide();parent.Show();}
            f.Owner=parent;
            f.Shown+=delegate {
                f.Activate();
                IntPtr w=f.Handle;
                // Reproduce the observed handoff before the first click.
                System.Windows.Forms.Timer flip=new System.Windows.Forms.Timer();
                flip.Interval=300;
                flip.Tick+=delegate {
                    if(!lost) {
                        parent.Activate();
                        if(Form.ActiveForm!=parent)Environment.Exit(7);
                        lost=true;
                        flip.Interval=950;
                    } else {
                        flip.Stop();
                        resumed.Start();
                        f.Activate();
                        flip.Dispose();
                    }
                };
                flip.Start();
                Thread t=new Thread(new ThreadStart(delegate{Desktop.RunTest(w);}));
                t.IsBackground=true;t.Start();
            };
            Application.Run(f);
        }
        return 3;
    }
}
#endif
