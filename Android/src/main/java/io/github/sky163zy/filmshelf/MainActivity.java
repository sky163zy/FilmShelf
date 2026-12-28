package io.github.sky163zy.filmshelf;

import android.app.*;
import android.content.*;
import android.graphics.Color;
import android.hardware.usb.*;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.view.*;
import android.webkit.*;
import android.widget.TextView;
import com.chaquo.python.*;
import com.chaquo.python.android.AndroidPlatform;
import org.json.*;
import java.io.*;
import android.widget.FrameLayout;
import java.util.ArrayList;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicLong;

public final class MainActivity extends Activity {
    private static final String ORIGIN = "https://local.filmshelf.invalid";
    private static final String CHANGED = "{\"ok\":false,\"code\":\"changed\"}";
    private final ExecutorService camera = Executors.newSingleThreadExecutor();
    private final AtomicLong epoch = new AtomicLong();
    private UsbManager usb;
    private UsbPort port;
    private WebView web;
    private PyObject phone;
    private SharedPreferences prefs;
    private String permission, token, subject, model;
    private boolean ready, busy, english, syncing;
    private volatile boolean closed;
    private JSONObject fileRequest;
    private AlertDialog confirm;
    private final BroadcastReceiver receiver = new BroadcastReceiver() {
        @Override public void onReceive(Context context, Intent i) {
            if (permission.equals(i.getAction())) {
                scan(false);
            } else {
                UsbDevice d = i.getParcelableExtra(UsbManager.EXTRA_DEVICE);
                if (d != null && d.getVendorId()==UsbPort.FUJI) scan(false);
            }
        }
    };

    @Override protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        prefs = getSharedPreferences("shelf", MODE_PRIVATE);
        english = prefs.getBoolean("english",false);
        usb = (UsbManager)getSystemService(USB_SERVICE);
        permission = getPackageName()+".USB_PERMISSION";
        IntentFilter f = new IntentFilter(permission);
        f.addAction(UsbManager.ACTION_USB_DEVICE_DETACHED);
        f.addAction(UsbManager.ACTION_USB_DEVICE_ATTACHED);
        if (Build.VERSION.SDK_INT >= 33) registerReceiver(receiver, f, RECEIVER_NOT_EXPORTED);
        else registerReceiver(receiver, f);
        web = new WebView(this);
        web.setBackgroundColor(Color.WHITE);
        FrameLayout frame=new FrameLayout(this);
        frame.setBackgroundColor(Color.WHITE);
        frame.addView(web, new FrameLayout.LayoutParams(-1,-1));
        // Apply system bars, camera cutouts and the keyboard exactly once, outside WebView.
        // Gesture navigation can report a nonzero bottom inset even without buttons.
        if (Build.VERSION.SDK_INT >= 30) getWindow().setDecorFitsSystemWindows(false);
        if (Build.VERSION.SDK_INT >= 33) {
            getOnBackInvokedDispatcher().registerOnBackInvokedCallback(
                    android.window.OnBackInvokedDispatcher.PRIORITY_DEFAULT, this::goBack);
        }
        frame.setOnApplyWindowInsetsListener((v, insets) -> {
            if (Build.VERSION.SDK_INT >= 30) {
                android.graphics.Insets padding = insets.getInsets(WindowInsets.Type.systemBars()
                        | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime()
                        | WindowInsets.Type.mandatorySystemGestures());
                v.setPadding(padding.left,padding.top,padding.right,padding.bottom);
                return WindowInsets.CONSUMED;
            }
            return insets;
        });
        if (Build.VERSION.SDK_INT >= 30) {
            int light = WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS
                    | WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS;
            getWindow().getInsetsController().setSystemBarsAppearance(light, light);
        } else {
            getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR
                    | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
        }
        getWindow().setStatusBarColor(Color.WHITE);
        getWindow().setNavigationBarColor(Color.WHITE);
        WebSettings settings = web.getSettings();
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setJavaScriptEnabled(true);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        web.addJavascriptInterface(new Messages(), "Handset");
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) { return true; }
            @Override public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest r) {
                return resource(r.getUrl());
            }
        });
        setContentView(frame);
        web.loadUrl(ORIGIN+"/ui/mobile.html");
    }

    private WebResourceResponse resource(Uri url) {
        String path = url.getPath();
        try {
            if ("https".equals(url.getScheme()) && "local.filmshelf.invalid".equals(url.getAuthority()) && path!=null) {
                if (path.matches("/ui/([a-z]+\\.(html|css|js)|photos/[a-zA-Z0-9_-]+\\.jpg)")) {
                    String type = path.endsWith(".js") ? "application/javascript" : path.endsWith(".css")
                            ? "text/css" : path.endsWith(".jpg") ? "image/jpeg" : "text/html";
                    return new WebResourceResponse(type, path.endsWith(".jpg") ? null : "UTF-8",
                            getAssets().open(path.substring(1)));
                }
            }
        } catch (IOException ignored) {}
        return new WebResourceResponse("text/plain","UTF-8",404,"Not found",null,null);
    }

    private String asset(String name) throws IOException {
        try (InputStream in=getAssets().open(name); ByteArrayOutputStream bytes=new ByteArrayOutputStream()) {
            byte[] buf=new byte[16384];
            int count;
            while ((count=in.read(buf))!=-1) bytes.write(buf,0,count);
            return bytes.toString("UTF-8");
        }
    }

    private void event(String name,String data) {
        runOnUiThread(()->{
            if (closed) return;
            // Keep individual WebView messages small, including in the full offline edition.
            for (int pos=0;pos<data.length();) {
                int end=Math.min(data.length(),pos+48000);
                if (Character.isHighSurrogate(data.charAt(end-1))) end--;
                web.evaluateJavascript("receive("+JSONObject.quote(name)+","+JSONObject.quote(data.substring(pos,end))
                        +","+(end==data.length())+")",null);
                pos=end;
            }
        });
    }

    private void load() {
        camera.execute(()-> {
            try {
                if (!Python.isStarted()) Python.start(new AndroidPlatform(getApplicationContext()));
                phone=Python.getInstance().getModule("mobile").callAttr("Phone",
                        getFilesDir().getPath(),asset("catalog.json"),prefs.getString("prefs","{}"));
                String data=phone.callAttr("snapshot").toString();
                runOnUiThread(()->{
                    if (closed) return;
                    ready=true;
                    event("startShelf",data);
                    scan(true);
                });
            } catch (Exception e) {
                android.util.Log.e("FilmShelf","Failed to load bundled resources",e);
                runOnUiThread(()->{
                    if (!closed) {
                        TextView error=new TextView(this);
                        error.setText("无法打开本地配方库，请重新启动或安装完整应用。\nCould not load FilmShelf. Restart or reinstall.");
                        error.setGravity(Gravity.CENTER);
                        setContentView(error);
                    }
                });
            }
        });
    }

    @Override protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        if (UsbManager.ACTION_USB_DEVICE_ATTACHED.equals(intent.getAction())) scan(true);
    }

    private void status(String state) {
        event("cameraChanged","{\"status\":\""+state+"\",\"model\":\"\"}");
    }

    private void scan(boolean request) {
        if (!ready || closed) return;
        long version = epoch.incrementAndGet();
        token = model = null;
        port = null;
        if (confirm != null) confirm.dismiss();
        if (busy) complete(CHANGED);
        ArrayList<UsbDevice> devices = new ArrayList<>();
        if (usb!=null) for (UsbDevice d:usb.getDeviceList().values())
            if (d.getVendorId()==UsbPort.FUJI) devices.add(d);
        if (devices.size()!=1) { status(devices.isEmpty()?"offline":"multiple"); return; }
        UsbDevice d=devices.get(0);
        if (!usb.hasPermission(d)) {
            status("permission");
            if (request) {
                PendingIntent pi=PendingIntent.getBroadcast(this, 1, new Intent(permission).setPackage(getPackageName()),
                        PendingIntent.FLAG_UPDATE_CURRENT|PendingIntent.FLAG_IMMUTABLE);
                try { usb.requestPermission(d,pi); }
                catch (RuntimeException denied) { status("permission"); }
            }
            return;
        }
        status("identifying");
        UsbPort selected = new UsbPort(usb,d,epoch,version);
        camera.execute(()->{
            try {
                String identity=phone.callAttr("identify",selected).toString();
                String name=new JSONObject(identity).getString("model");
                runOnUiThread(()->{
                    if (closed || epoch.get()!=version) return;
                    port=selected;
                    model=name;
                    event("cameraChanged",identity);
                });
            } catch (Exception e) {
                runOnUiThread(()->{if (!closed && epoch.get()==version) status("unknown");});
            }
        });
    }

    private void complete(String result) {
        getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        busy=false;
        event("usbResult",result);
    }

    private void transfer(JSONObject req,boolean approved) {
        UsbPort active=port;
        long version=epoch.get();
        if (active==null || !active.current()) { complete(CHANGED); scan(false); return; }
        String action=req.optString("action");
        if ("commit".equals(action) && !approved) {
            if (token==null || !token.equals(req.optString("token"))) {complete(CHANGED);return;}
            String caution=english?"This writes the entire settings file. Check the preview and back up with Fujifilm’s tool first. Keep the camera on and connected.":
                    "将回传整份机身设置。请先用富士官方工具另存备份，核对机内各档与预览内容。写入期间请勿关机或拔线。";
            if ("X-T20".equals(model)) caution+=english?" X-T20 may ignore custom settings.":" X-T20 可能忽略自定义档位。";
            confirm=new AlertDialog.Builder(this).setTitle(model+" · "+subject).setMessage(caution)
                    .setPositiveButton(english?"Write settings":"确认写入",(dialog,which)->{
                        if (version==epoch.get() && busy) transfer(req,true);
                    }).setNegativeButton(android.R.string.cancel,(d,w)->complete("{\"ok\":false,\"code\":\"cancel\"}"))
                    .setOnCancelListener(d->complete("{\"ok\":false,\"code\":\"cancel\"}")).show();
            return;
        }
        token=null;
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        camera.execute(()->{
            try {
                if (epoch.get()!=version || !active.current()) throw new IOException();
                String raw=phone.callAttr("perform",req.toString(),approved).toString();
                JSONObject result=new JSONObject(raw);
                boolean still=active.current();
                runOnUiThread(()->{
                    if (closed || version!=epoch.get()) return;
                    if (!still) {complete(CHANGED);scan(false);return;}
                    if (result.optBoolean("ok") && !result.optString("token").isEmpty()) {
                        token=result.optString("token");
                        subject=action.equals("restorePreview")?(english?"Restore backup":"恢复整机备份"):req.optString("slot");
                    }
                    complete(raw);
                });
            } catch (Exception e) {
                runOnUiThread(()->{
                    if (version==epoch.get() && !closed)
                        complete("{\"ok\":false,\"error\":\"操作未确认，请重新连接并读取核对，勿直接重试。\",\"errorEN\":\"Operation unconfirmed. Reconnect and read before retrying.\"}");
                });
            }
        });
    }

    private static final int IMPORT=710, EXPORT=711, LIMIT=4*1024*1024;
    private static final String FILE_ERROR="{\"phase\":\"error\",\"field\":\"file\"}";

    private void fileDone(String result) {
        runOnUiThread(()->{
            fileRequest=null;
            syncing=false;
            event("libraryProgress",result);
        });
    }

    private void chooseFile(JSONObject req,boolean importing) {
        if(busy || syncing) {event("libraryProgress",FILE_ERROR);return;}
        token=null;
        syncing=true;
        fileRequest=req;
        Intent pick=new Intent(importing ? Intent.ACTION_OPEN_DOCUMENT : Intent.ACTION_CREATE_DOCUMENT);
        pick.addCategory(Intent.CATEGORY_OPENABLE);
        if(importing) {
            // File providers often use text/plain or application/octet-stream for CSV.
            pick.setType("*/*");
        } else {
            boolean csv="csv".equals(req.optString("format"));
            pick.setType(csv ? "text/csv" : "application/json");
            pick.putExtra(Intent.EXTRA_TITLE,csv ? "FilmShelf.csv" : "FilmShelf.json");
        }
        try { startActivityForResult(pick,importing ? IMPORT : EXPORT); }
        catch(ActivityNotFoundException e) { fileDone(FILE_ERROR); }
    }

    @Override protected void onActivityResult(int code,int result,Intent intent) {
        super.onActivityResult(code,result,intent);
        if(code!=IMPORT && code!=EXPORT)return;
        JSONObject request=fileRequest;
        if(request==null)return;
        if(result!=RESULT_OK || intent==null || intent.getData()==null){
            fileDone("{\"phase\":\"cancel\"}");
            return;
        }
        Uri uri=intent.getData();
        if(!"content".equals(uri.getScheme())) {fileDone(FILE_ERROR);return;}
        camera.execute(()->{
            try {
                if(code==IMPORT) {
                    ByteArrayOutputStream bytes=new ByteArrayOutputStream();
                    try(InputStream in=getContentResolver().openInputStream(uri)){
                        byte[] buf=new byte[16384];
                        int n;
                        while((n=in.read(buf))!=-1) {
                            if(bytes.size()+n>LIMIT) {
                                fileDone("{\"phase\":\"error\",\"field\":\"size\"}");
                                return;
                            }
                            bytes.write(buf,0,n);
                        }
                    }
                    String feedback=phone.callAttr("add_file",bytes.toByteArray()).toString();
                    if("added".equals(new JSONObject(feedback).optString("phase")))
                        event("libraryUpdated",phone.callAttr("snapshot",false).toString());
                    fileDone(feedback);
                } else {
                    byte[] bytes=phone.callAttr("export_file",request.toString()).toJava(byte[].class);
                    try(OutputStream out=getContentResolver().openOutputStream(uri,"wt")){
                        out.write(bytes);
                    }
                    fileDone(new JSONObject().put("phase","saved").put("count",request.getJSONArray("ids").length()).toString());
                }
            } catch(Exception failure){fileDone(FILE_ERROR);}
        });
    }

    private final class Messages {
        @JavascriptInterface public void post(String raw) {
            if (raw==null || raw.length()>120000) return;
            runOnUiThread(()->{
                if (closed) return;
                try {
                    JSONObject req=new JSONObject(raw);
                    String act=req.getString("action");
                    if (!ready) {if ("ready".equals(act)) load(); return;}
                    switch (act) {
                        case "prefs":
                            english="en".equals(req.optString("lang"));
                            prefs.edit().putString("prefs",raw).putBoolean("english",english).apply();
                            break;
                        case "recipeImport": chooseFile(req,true);break;
                        case "recipeExport": chooseFile(req,false);break;
                        case "rescan": if (!busy) scan(true); break;
                        case "preview": case "restorePreview": case "commit": case "read": case "backups":
                            if (!busy) { busy=true;transfer(req,false); }
                            break;
                    }
                } catch (JSONException ignored) {}
            });
        }
    }

    @Override public void onBackPressed() {
        goBack();
    }

    private void goBack() {
        if (!ready) { moveTaskToBack(true);return; }
        web.evaluateJavascript("phoneBack()",value->{
            if ("false".equals(value) && !busy) moveTaskToBack(true);
        });
    }

    @Override protected void onDestroy() {
        closed=true;
        epoch.incrementAndGet();
        if (confirm!=null) confirm.dismiss();
        unregisterReceiver(receiver);
        camera.shutdown();
        web.destroy();
        super.onDestroy();
    }
}
