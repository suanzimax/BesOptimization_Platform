// Separate executable for offline acceptance tests; no Windows desktop code linked.
using System;
using System.IO;
using System.Text;

sealed class Replay : IMirror {
    string left, right, fault, root;
    public void Save(bool current,string file) {
        string raw=current?left:right;
        if(fault=="bad-plan" && !current) raw=left;
        if(fault=="bad-second" && file.EndsWith(".left2.txt")) raw="0";
        string tail=current?"\r\nApplied voltages\t1/2/2026 3:58:15 PM":"\r\nSet-up\t1/2/2026 3:58:15 PM";
#if STATION
        if(file.EndsWith(".left2.txt")) tail=tail.Replace("3:58:15","3:58:16");
#endif
        File.WriteAllText(file,raw+tail,Encoding.ASCII);
    }
    public void Load(string file) {right=File.ReadAllLines(file)[0];}
    public void Apply() {
        File.AppendAllText(Path.Combine(root,"calls.log"),"APPLY\n");
        if(fault=="lost") Environment.Exit(9);
        if(fault!="unchanged") left=right;
    }
    static int Main(string[] args) {
        Replay r=new Replay();
        r.root=args[0];
        r.left=File.ReadAllLines(args[1])[0];
        r.fault=args[3];
        try {Receiver.Serve(r.root,Path.Combine(r.root,"audit"),args[1],args[2],r);}
        catch(Exception e) {Console.Error.WriteLine(e.Message);return 2;}
        return 0;
    }
}
#if STATION && TEST
// Protocol replay has no references to Desktop.cs or window APIs.
static class Desktop {
    public static bool Finished {get{return false;}}
    public static void BeginJob(string key){}
    public static void CheckTarget(int[] current,int[] target){}
    public static void EndJob(int[] target){}
}
#endif
