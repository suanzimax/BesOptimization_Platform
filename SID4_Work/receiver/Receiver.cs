using System;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;
using System.Security.Cryptography;
using System.Globalization;
using System.Threading;
using System.Diagnostics;

#if !PREVIEWCHECK || STATION
interface IMirror {
    void Save(bool left, string file);
    void Load(string file);
    void Apply();
}
#endif

static class Receiver {
    public const string Reference = "8bad7d44f5447b98ab72d465e789ea9c077b75df70bc48a7276479550a9112c6";
    static int[] baseline;
#if !PREVIEWCHECK || STATION
    public static readonly string Session = Guid.NewGuid().ToString("N");
    static string root, mode, work;
    static IMirror mirror;
    static Stopwatch life = Stopwatch.StartNew();
#endif

    public static void Check(bool ok, string reason) {
        if (!ok) throw new InvalidOperationException(reason);
    }
    static string Hash(byte[] bytes) {
        using (SHA256 h = SHA256.Create())
            return BitConverter.ToString(h.ComputeHash(bytes)).Replace("-", "").ToLowerInvariant();
    }
    static byte[] Read(string file) {
        FileInfo info = new FileInfo(file);
        Check(info.Exists && info.Length > 0 && info.Length <= 4096 &&
              (info.Attributes & FileAttributes.ReparsePoint) == 0, "Missing or invalid exchange file");
        byte[] data = File.ReadAllBytes(file);
        Check(data.Length == info.Length, "File changed while reading");
        return data;
    }
    static void WriteNew(string file, byte[] buf) {
        using (FileStream f = new FileStream(file, FileMode.CreateNew, FileAccess.Write,
                                             FileShare.None, 4096, FileOptions.WriteThrough)) {
            f.Write(buf,0,buf.Length);
            f.Flush();
        }
    }
    public static void Publish(string file, string text) {
        string tmp = file+"."+Guid.NewGuid().ToString("N")+".part";
        WriteNew(tmp, Encoding.UTF8.GetBytes(text));
        File.Move(tmp, file);
    }
    public static int[] Parse(byte[] data, bool left, bool strict) {
        foreach (byte b in data) Check(b < 128, "Non-ASCII file");
        string ending = strict ? @"\n" : @"\r?\n";
        string date = strict ? @"\d{2}/\d{2}/\d{4} \d{2}" : @"\d{1,2}/\d{1,2}/\d{4} \d{1,2}";
        string pattern = @"\A([^\r\n]+)" + ending + (left ? "Applied voltages" : "Set-up")
                         + @"\t(" + date + @":\d\d:\d\d [AP]M)" + (strict ? @"\n" : @"(?:\r?\n)?") + @"\z";
        Match m = Regex.Match(Encoding.ASCII.GetString(data), pattern);
        Check(m.Success, "Unexpected voltage layout or side label");
        DateTime stamp;
        Check(DateTime.TryParseExact(m.Groups[2].Value, "M/d/yyyy h:mm:ss tt", CultureInfo.InvariantCulture,
                                     DateTimeStyles.None, out stamp), "Invalid timestamp");
        string[] fields=m.Groups[1].Value.Split('\t');
        Check(fields.Length == 52,"Expected 52 channels");
        int[] v=new int[52];
        for(int i=0;i<52;i++) {
            Check(Regex.IsMatch(fields[i],@"\A(?:0|-?[1-9][0-9]{0,4})\z"), "Invalid integer");
            v[i]=int.Parse(fields[i], CultureInfo.InvariantCulture);
            Check(Math.Abs(v[i])<=17000, "Outside archived absolute bounds");
            if(strict) Check(Math.Abs(v[i]-baseline[i]) <= (i<10 ? 250 : 0), "Reference mismatch");
        }
        return v;
    }
    static bool Equal(int[] a,int[] b) {
        for (int i=0;i<52;i++) if(a[i]!=b[i]) return false;
        return true;
    }
#if PREVIEWCHECK
    public static int[] Candidate(string file, string digest, string reference) {
        byte[] b=Read(reference);
        Check(Hash(b)==Reference,"Baseline changed");
        baseline=Parse(b,true,false);
        byte[] data=Read(file);
        Check(Hash(data)==digest,"Test TXT changed");
        return Parse(data,false,true);
    }
#endif
#if !PREVIEWCHECK || STATION
    static int[] Save(string prefix, string suffix, bool left) {
        string filename=prefix+"."+suffix+".txt";
        string file=Path.Combine(work, Path.GetFileName(filename));
        Check(!File.Exists(file),"Stale evidence");
        mirror.Save(left, file);
        byte[] data=Read(file);
        int[] values=Parse(data, left, false);
        WriteNew(filename, data);
        return values;
    }
    static void ProcessOne(string prefix) {
        string busy=Path.Combine(root,"pending.lock");
        string localLock=Path.Combine(work,"pending.lock");
        string digest=Hash(Read(prefix+".txt"));
        string key=Path.GetFileName(prefix)+" "+digest+" "+mode;
        Check(Encoding.ASCII.GetString(Read(prefix+".job"))==key, "Wrong job, mode or digest");
        byte[] raw=Read(prefix+".txt");
        Check(Hash(raw)==digest, "Profile changed");
        int[] target=Parse(raw,false,true);
        string snapshot=Path.Combine(work,Path.GetFileName(prefix)+".txt");
        WriteNew(snapshot,raw);
        Check(Hash(Read(snapshot))==digest, "Local snapshot mismatch");
        WriteNew(localLock,Encoding.ASCII.GetBytes(key));
        WriteNew(busy,Encoding.ASCII.GetBytes(key));
#if STATION
        Desktop.BeginJob(key);
        Stopwatch watch=Stopwatch.StartNew();
        long applyMs=-1;
#endif
        int[] before=Save(prefix,"before",true);
#if STATION
        Desktop.CheckTarget(before,target);
        long saveMs=watch.ElapsedMilliseconds;
        watch.Reset(); watch.Start();
#endif
        bool same=Equal(before,target);
        using(FileStream protect=new FileStream(snapshot,FileMode.Open,FileAccess.Read,FileShare.Read)) {
            mirror.Load(snapshot);
        }
#if STATION
        long loadMs=watch.ElapsedMilliseconds;
#endif
        Check(Equal(Save(prefix,"right",false),target), "Planned export mismatch");
        Publish(prefix+".plan",key);
        string outcome="preview";
        if(mode=="apply") {
            if(!same) {
                Stopwatch timer=Stopwatch.StartNew();
                while(!File.Exists(prefix+".go")) {
                    Check(timer.ElapsedMilliseconds<12000,"Approval expired");
                    Thread.Sleep(60);
                }
                Check(Encoding.ASCII.GetString(Read(prefix+".go"))==key,"Wrong approval");
                Check(Equal(Save(prefix,"guardL",true),before),"Current changed during transaction");
                Check(Equal(Save(prefix,"guardR",false),target),"Plan changed during transaction");
                Check(timer.ElapsedMilliseconds<18000 && life.Elapsed.TotalHours<2,"Approval too old");
                // This write-once marker MUST precede the only invocation.
                WriteNew(Path.Combine(work,Path.GetFileName(prefix)+".intent"),Encoding.ASCII.GetBytes(key));
#if STATION
                watch.Reset(); watch.Start();
#endif
                mirror.Apply();
#if STATION
                applyMs=watch.ElapsedMilliseconds;
#endif
                outcome="verified";
            } else outcome="already_current";
#if STATION
            watch.Reset(); watch.Start();
#endif
            Thread.Sleep(200);
            Check(Equal(Save(prefix,"left1",true),target),"First current export mismatch");
#if STATION
            Thread.Sleep(1050);
#else
            Thread.Sleep(220);
#endif
            Check(Equal(Save(prefix,"left2",true),target),"Second current export mismatch");
        }
#if STATION
        Desktop.EndJob(target);
        Publish(prefix+".ms",key+" "+saveMs+" "+loadMs+" "+applyMs+" "+watch.ElapsedMilliseconds);
#endif
        Publish(prefix+".done",key+" "+outcome);
        File.Move(busy,prefix+".closed");
        File.Move(localLock,snapshot+".closed");
        Console.WriteLine(DateTime.Now.ToString("T")+" "+outcome+" "+Path.GetFileName(prefix));
    }

    public static void Serve(string folder,string audit,string refPath,string activeMode,IMirror device) {
        mode=activeMode; root=Path.GetFullPath(folder); work=Path.GetFullPath(audit); mirror=device;
        Check(mode=="apply" || mode=="preview","Unknown mode");
        byte[] reference=Read(refPath);
        Check(Hash(reference)==Reference,"Wrong 00102.txt");
        baseline=Parse(reference,true,false);
        Directory.CreateDirectory(work);
        Check((File.GetAttributes(root)&FileAttributes.ReparsePoint)==0, "No redirected exchange folder");
        Check(!File.Exists(Path.Combine(work,"pending.lock")) && !File.Exists(Path.Combine(root,"pending.lock")),
              "Unresolved job: review pending.lock and SID4. No automatic retry.");
        string ready=Path.Combine(root,"session.ready");
        if (File.Exists(ready)) File.Move(ready,ready+"."+Session+".old");
#if TEST
        const string flavor="test";
#else
        const string flavor="live";
#endif
        Publish(ready,Session+" "+mode+" "+Reference+" "+flavor);
        Console.WriteLine("Session "+Session+"  "+mode+"  "+flavor+"  (expires in 2 hours)");
        while(life.Elapsed.TotalHours<2) {
#if STATION
            if(Desktop.Finished) break;
#endif
            foreach(string ping in Directory.GetFiles(root,Session+"-*.ping")) {
                string challenge=Path.GetFileNameWithoutExtension(ping);
                if (!Regex.IsMatch(challenge,@"\A"+Session+@"-[a-f0-9]{32}\z")) continue;
                string pong=Path.Combine(root,challenge+".pong");
                if(File.Exists(pong)) continue;
                if(Encoding.ASCII.GetString(Read(ping))!=challenge) continue;
                Publish(pong,challenge);
            }
            string[] jobs=Directory.GetFiles(root,Session+"-*.job");
            string job=null;
            foreach(string file in jobs) {
                if (!Regex.IsMatch(Path.GetFileName(file),@"\A"+Session+@"-[a-f0-9]{32}\.job\z")) continue;
                string prefix=file.Substring(0,file.Length-4);
                if(File.Exists(prefix+".closed")) continue;
                Check(job==null,"Multiple pending jobs");
                job=prefix;
            }
            if(job==null) { Thread.Sleep(120); continue; }
            try {
                Check(!File.Exists(job+".go"), "Stale commit");
                ProcessOne(job);
            } catch(Exception ex) {
                Publish(job+".error",ex.Message);
                throw;
            }
        }
    }
#endif
}
