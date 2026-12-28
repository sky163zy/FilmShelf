using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Text;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

[assembly: System.Reflection.AssemblyVersion("1.7.0.0")]
[assembly: System.Reflection.AssemblyProduct("FilmShelf")]
[assembly: System.Reflection.AssemblyTitle("FilmShelf")]

sealed class FilmShelf : Form
{
    readonly WebView2 page = new WebView2();
    readonly string root = AppDomain.CurrentDomain.BaseDirectory;
    readonly JavaScriptSerializer json = new JavaScriptSerializer { MaxJsonLength = 128*1024*1024 };
    const string Home = "https://filmshelf.invalid/index.html";
    Process worker;
    string[] pending;
    bool writing, exporting, closing, ready, en;
    readonly bool smoke;
    readonly Timer timer = new Timer { Interval = 60000 };
    static string Get(Dictionary<string,object> data, string key) {
        return data.ContainsKey(key) ? data[key] as string ?? "" : "";
    }

    [STAThread]
    static int Main(string[] args) {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        try { Application.Run(new FilmShelf(args)); }
        catch (Exception ex) {
            if (args.Length == 1 && args[0] == "--smoke")
                File.WriteAllText(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"smoke-failed.log"),ex.Message);
            else MessageBox.Show(ex.Message, "FilmShelf");
            return 1;
        }
        return Environment.ExitCode;
    }

    FilmShelf(string[] args) {
        Text = "富士胶片库  ·  FilmShelf";
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        StartPosition = FormStartPosition.CenterScreen;
        ClientSize = new Size(1270, 846);
        MinimumSize = new Size(945, 655);
        smoke = args.Length == 1 && args[0] == "--smoke";
        pending = smoke ? new string[0] : args;
        page.Dock = DockStyle.Fill;
        Controls.Add(page);
        timer.Tick += (s,e) => Fail("启动超时，请检查 WebView2 和应用目录。");
        Shown += Start;
        FormClosing += Stop;
    }

    async void Start(object sender, EventArgs e) {
        try {
            timer.Start();
            if(smoke) {
                foreach(string file in new[] { "smoke-ok.log", "smoke-failed.log", "smoke-errors.log" })
                    File.Delete(Path.Combine(root,file));
            }
            string local = Environment.GetEnvironmentVariable("LOCALAPPDATA");
            if(String.IsNullOrEmpty(local)) local=Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            string profile = Path.Combine(local, "FilmShelf");
            string cache = Path.Combine(profile, "WebView2");
            var env = await CoreWebView2Environment.CreateAsync(null,cache);
            await page.EnsureCoreWebView2Async(env);
            var core = page.CoreWebView2;
            core.SetVirtualHostNameToFolderMapping("filmshelf.invalid", Path.Combine(root,"UI"),CoreWebView2HostResourceAccessKind.Deny);
            core.Settings.AreDevToolsEnabled = false;
            core.Settings.AreDefaultContextMenusEnabled = false;
            core.Settings.AreHostObjectsAllowed = false;
            core.Settings.IsStatusBarEnabled = false;
            core.Settings.AreBrowserAcceleratorKeysEnabled = false;
            core.Settings.IsWebMessageEnabled = true;
            core.NavigationStarting += (s,a) => { a.Cancel = a.Uri != Home || ready; };
            core.NewWindowRequested += (s,a) => a.Handled = true;
            core.PermissionRequested += (s,a) => a.State = CoreWebView2PermissionState.Deny;
            core.DownloadStarting += (s,a) => a.Cancel = true;
            // Queue dialog work outside WebView2's COM callback. Showing a
            // modal file picker inside the callback can block WebView2.
            core.WebMessageReceived += (s,a) => {
                if(closing || a.Source != Home) return;
                string message = a.WebMessageAsJson;
                if(message.Length <= 1500000) BeginInvoke(new Action<string>(FromUI),message);
            };
            string exe = Path.Combine(root,"runtime","python.exe");
            var psi = new ProcessStartInfo(exe, "-I -B -u Windows\\host.py" + (smoke ? " --smoke" : "")) {
                WorkingDirectory = root, UseShellExecute = false, CreateNoWindow = true,
                RedirectStandardInput = true, RedirectStandardOutput = true,
                RedirectStandardError = true, StandardOutputEncoding = Encoding.UTF8
            };
            worker = new Process { StartInfo = psi, EnableRaisingEvents = true };
            worker.OutputDataReceived += (s,a) => {
                if (a.Data != null && !closing && IsHandleCreated)
                    BeginInvoke(new Action<string>(Receive),a.Data);
            };
            worker.ErrorDataReceived += (s,a) => {
                if (a.Data != null && smoke) File.AppendAllText(Path.Combine(root,"smoke-errors.log"), a.Data + "\r\n");
            };
            worker.Exited += (s,a) => {
                if(!closing && IsHandleCreated) BeginInvoke(new Action(()=> Fail("本地组件已停止，请检查应用文件是否完整。")));
            };
            if(!worker.Start()) throw new Exception("Failed to start worker");
            worker.BeginOutputReadLine();
            worker.BeginErrorReadLine();
            core.Navigate(Home);
        } catch(Exception ex) {
            Fail("需要 Microsoft Edge WebView2 运行时和完整的应用目录。\r\n" + ex.Message);
        }
    }

    void Fail(string message) {
        if(closing) return;
        closing = true;
        timer.Stop();
        Environment.ExitCode = 1;
        if(smoke) File.WriteAllText(Path.Combine(root,"smoke-failed.log"),message);
        else MessageBox.Show(this,message,"FilmShelf",MessageBoxButtons.OK,MessageBoxIcon.Error);
        Close();
    }

    void Send(object obj) {
        // ASCII framing avoids console code-page changes on localized Windows.
        string raw = json.Serialize(obj);
        var line = new StringBuilder(raw.Length);
        foreach(char c in raw) {
            if(c > 127) line.Append("\\u").Append(((int)c).ToString("x4"));
            else line.Append(c);
        }
        worker.StandardInput.WriteLine(line.ToString());
        worker.StandardInput.Flush();
    }

    async void FromUI(string message) {
        if(closing) return;
        try {
            var req = json.Deserialize<Dictionary<string,object>>(message);
            string op = Get(req,"action");
            if(op == "startupError") {
                Fail("界面加载失败。"+Get(req,"message"));
                return;
            }
            if(op == "rendered") {
                if(ready) return;
                ready=true;
                if(smoke) {
                    // ExecuteScriptAsync already returns JSON. Compare typed
                    // fields so escaped Unicode and whitespace do not matter.
                    var result=await page.CoreWebView2.ExecuteScriptAsync(
                        "[state.rows.length,document.querySelectorAll('.tile').length,Object.keys(state.usbProfiles).length,"+
                        "document.querySelector('.brand').innerText.trim(),['X-T2','X-T20','X-T3'].every(m=>state.usbProfiles[m]?.count===7)]");
                    var checks=json.Deserialize<object[]>(result);
                    if(checks==null || checks.Length!=5 || Convert.ToInt32(checks[0])<=0 ||
                       !Equals(checks[0],checks[1]) || Convert.ToInt32(checks[2])<27 ||
                       !Equals(checks[3],"胶片库") || !Equals(checks[4],true)) {
                        Fail("Startup checks failed. "+result);return;
                    }
                    File.WriteAllText(Path.Combine(root,"smoke-ok.log"),result);
                    Close();
                    return;
                }
                timer.Stop();
                if(pending.Length>0) Send(new { files = pending });
                return;
            }
            if(op=="prefs") en=Get(req,"lang")=="en";
            if(op=="recipeImport" || op=="recipeExport") {
                bool importing=op=="recipeImport";
                string ext=Get(req,"format")=="csv" ? "csv" : "json";
                using(FileDialog dlg = importing ? (FileDialog)new OpenFileDialog { CheckFileExists=true }
                    : new SaveFileDialog { OverwritePrompt=true, DefaultExt=ext, FileName="FilmShelf."+ext }) {
                    dlg.Filter=importing ? "JSON / CSV|*.json;*.csv" : ext.ToUpperInvariant()+"|*."+ext;
                    dlg.RestoreDirectory=true;
                    string path=dlg.ShowDialog(this)==DialogResult.OK ? dlg.FileName : null;
                    Send(new { request=req, recipePath=path });
                }
                return;
            }
            if(op=="photoOpen") {
                using(var dlg = new OpenFileDialog { Multiselect=true, CheckFileExists=true, RestoreDirectory=true,
                    Filter="Photos |*.raf;*.jpg;*.jpeg;*.png;*.tif;*.tiff" }) {
                    if(dlg.ShowDialog(this)==DialogResult.OK) Send(new { files=dlg.FileNames });
                }
                return;
            }
            string folder=null;
            if(op=="photoExport") {
                using(var dlg = new FolderBrowserDialog { Description = en ? "Save JPEGs to" : "选择 JPEG 导出目录" }) {
                    if(dlg.ShowDialog(this)==DialogResult.OK) {folder=dlg.SelectedPath; exporting=true;}
                }
            }
            bool confirmed=false;
            if(op=="commit") {
                confirmed=MessageBox.Show(this,en ?
                    "Write the reviewed changes to the connected camera?\r\nExperimental USB transfer. Older cameras receive a complete settings backup. Check every value first. Do not disconnect." :
                    "确认将刚才预览的更改写入相机？\r\nUSB 写入为实验功能。X-T2、X-T20、X-T3 等机型将回传整份设置。若读数与机身不符，请取消。传输期间请勿拔线或关机。",
                    "FilmShelf",MessageBoxButtons.YesNo,MessageBoxIcon.Warning,MessageBoxDefaultButton.Button2)==DialogResult.Yes;
                writing=confirmed;
            }
            Send(new { request=req, folder=folder, confirmed=confirmed });
        } catch(Exception ex) { Fail(ex.Message); }
    }

    void Receive(string line) {
        if(closing) return;
        try {
            if(line.StartsWith("{\"event\":\"usbResult\"")) writing=false;
            if(line.StartsWith("{\"event\":\"photoEvent\"") && exporting &&
                (line.Contains("\"type\":\"done\"") || line.Contains("\"type\":\"invalid\"") || line.Contains("\"type\":\"dismissFolder\""))) exporting=false;
            if(line.StartsWith("{\"event\":\"startShelf\"")) en=line.Contains("\"lang\":\"en\"");
            page.CoreWebView2.PostWebMessageAsJson(line);
        } catch(Exception ex) { Fail(ex.Message); }
    }

    void Stop(object sender,FormClosingEventArgs e) {
        if(!closing && (writing||exporting)) {
            e.Cancel=true;
            MessageBox.Show(this,en?"Wait for the operation to finish.":"请等待写入完成或停止导出后再关闭。","FilmShelf");
            return;
        }
        closing=true;
        timer.Stop();
        if(worker!=null) {
            try {worker.StandardInput.Close();} catch(InvalidOperationException) {}
        }
    }
}
