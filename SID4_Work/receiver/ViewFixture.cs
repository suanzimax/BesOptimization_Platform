// Test-only, in-process WinForms fixtures. No access to the instrument.
using System;
using System.IO;
using System.Drawing;
using System.Threading;
using System.Windows.Forms;
using System.Reflection;

class Fixture : Form {
    protected override bool ShowWithoutActivation { get {return true;} }
    Fixture(string title) {
        ShowInTaskbar=false; Text=title; BackColor=Color.Black;
        StartPosition=FormStartPosition.Manual; Bounds=new Rectangle(-10000,-10000,670,475);
        string[] labels={"Save","Save","Load","Apply"};
        for(int i=0;i<labels.Length;i++) {
            Button b=new Button(); b.Text=labels[i]; b.BackColor=Color.White;
            b.SetBounds(90+125*i,200,110,75); Controls.Add(b);
        }
    }
    static string dest;
    static void Take(string name) {
        string path=Path.Combine(dest,name+".view");
        typeof(MirrorView).GetField("output",BindingFlags.NonPublic|BindingFlags.Static).SetValue(null,path);
        MirrorView.Sample();
    }
    [STAThread] public static void Main(string[] args) {
        dest=args[0];
        Take("empty");
        using(Fixture main=new Fixture("SID4"))
        using(Fixture panel=new Fixture("Mirror Control Window"))
        using(Fixture twin=new Fixture("Mirror Control Window")) {
            main.Show();
            Take("main");
            panel.Show(); twin.Show();
            Take("double");
            twin.Close();
            Thread reader=new Thread(delegate() {
                Take("first"); Take("second"); Take("second");
                panel.BeginInvoke(new MethodInvoker(delegate(){panel.Close();}));
            });
            reader.SetApartmentState(ApartmentState.MTA);
            panel.BeginInvoke(new MethodInvoker(delegate(){reader.Start();}));
            Application.Run(panel);
        }
    }
}
