package io.github.sky163zy.tests;
import android.app.*;
import com.chaquo.python.*;
import android.os.*;
import android.content.*;
import android.graphics.Bitmap;
import android.view.*;
import android.webkit.*;
import java.io.FileOutputStream;
import java.util.concurrent.*;

/** Runs on an isolated emulator. It never supplies a USB device to the application. */
public class Smoke extends Instrumentation {
    private WebView web;
    private boolean edge;
    private Activity app;
    private WebView find(View v) {
        if(v instanceof WebView)return (WebView)v;
        if(v instanceof ViewGroup) {
            ViewGroup group=(ViewGroup)v;
            for(int i=0;i<group.getChildCount();i++) {
                WebView child=find(group.getChildAt(i));
                if(child!=null)return child;
            }
        }
        return null;
    }
    private String js(String code) throws Exception {
        ArrayBlockingQueue<String> result=new ArrayBlockingQueue<>(1);
        runOnMainSync(()->web.evaluateJavascript(code,v->result.offer(String.valueOf(v))));
        return result.poll(12,TimeUnit.SECONDS);
    }
    private void check(String condition) throws Exception {
        for(int n=0;n<60;n++) {
            if("true".equals(js("!!("+condition+")"))) return;
            Thread.sleep(180);
        }
        throw new AssertionError(condition+" "+js("document.body.innerText.slice(0,180)"));
    }
    private void shot(String name) throws Exception {
        Thread.sleep(550);
        try(FileOutputStream out=new FileOutputStream(new java.io.File(app.getExternalFilesDir(null),name+".png"))){
            getUiAutomation().takeScreenshot().compress(Bitmap.CompressFormat.PNG,100,out);
        }
    }
    public byte[] roundtrip(byte[] data) { return data; }
    private void protocol() throws Exception {
        java.io.File folder = new java.io.File(app.getCacheDir(),"fixtures");
        folder.mkdirs();
        for (String file : new String[]{"test_mobile.py","test_bridge.py","test_catalog.py","test_legacy.py"}) {
            try (java.io.InputStream in=getContext().getAssets().open(file);
                 FileOutputStream out=new FileOutputStream(new java.io.File(folder,file))) {
                byte[] buf=new byte[8192];
                int n;
                while ((n=in.read(buf))!=-1) out.write(buf,0,n);
            }
        }
        PyObject builtins=Python.getInstance().getBuiltins(), vars=builtins.callAttr("dict");
        vars.callAttr("__setitem__","fixtures",folder.toString());
        vars.callAttr("__setitem__","port",this);
        builtins.callAttr("exec",
                "assert bytes(port.roundtrip(bytes(range(256)))) == bytes(range(256))\n"+
                "import sys, unittest, io, ssl\n"+
                "sys.path.insert(0,fixtures)\nimport test_mobile\n"+
                "output=io.StringIO()\n"+
                "result=unittest.TextTestRunner(stream=output).run(unittest.defaultTestLoader.loadTestsFromModule(test_mobile))\n"+
                "assert result.wasSuccessful() and result.testsRun==4, output.getvalue()\n"+
                "assert ssl.create_default_context().cert_store_stats()['x509_ca']>0",vars);
    }
    private void bounds(boolean keyboard) throws Exception {
        int[] b=new int[5];
        runOnMainSync(()->{
            View root=app.getWindow().getDecorView();
            WindowInsets w=root.getRootWindowInsets();
            android.graphics.Insets gap=w.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.ime()
                    | WindowInsets.Type.displayCutout() | WindowInsets.Type.mandatorySystemGestures());
            int[] xy=new int[2];
            web.getLocationOnScreen(xy);
            b[0]=xy[1]-gap.top;
            b[1]=root.getHeight()-web.getHeight()-xy[1]-gap.bottom;
            b[2]=xy[0]-gap.left;
            b[3]=root.getWidth()-web.getWidth()-xy[0]-gap.right;
            b[4]=w.isVisible(WindowInsets.Type.ime())?1:0;
        });
        if (b[0]!=0 || b[1]!=0 || b[2]!=0 || b[3]!=0 || b[4]!=(keyboard?1:0))
            throw new AssertionError(java.util.Arrays.toString(b));
        check("document.querySelector('#side').getBoundingClientRect().bottom<=innerHeight+1");
    }
    private void back() {
        if(!getUiAutomation().performGlobalAction(android.accessibilityservice.AccessibilityService.GLOBAL_ACTION_BACK))
            throw new AssertionError("Back unavailable");
    }
    @Override public void onCreate(Bundle args){super.onCreate(args);edge="true".equals(args.getString("edge"));start();}
    @Override public void onStart() {
        Bundle result=new Bundle();
        try {
            String id=getTargetContext().getPackageName();
            Intent intent=new Intent().setClassName(id,"io.github.sky163zy.filmshelf.MainActivity");
            app=startActivitySync(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            runOnMainSync(()->web=find(app.getWindow().getDecorView()));
            check("document.querySelector('.tile') && state.rows.length===8");
            check("document.querySelector('.tile img').naturalWidth>0 && document.body.scrollWidth<=innerWidth");
            shot("home");
            bounds(false);
            float y=Float.parseFloat(js("(()=>{let r=document.querySelector('#search').getBoundingClientRect();return (r.top+r.height/2)*devicePixelRatio})()"));
            int[] xy=new int[2];
            runOnMainSync(()->web.getLocationOnScreen(xy));
            long now=SystemClock.uptimeMillis();
            for(int action : new int[]{MotionEvent.ACTION_DOWN,MotionEvent.ACTION_UP}) {
                MotionEvent event=MotionEvent.obtain(now,SystemClock.uptimeMillis(),action,xy[0]+web.getWidth()/3f,xy[1]+y,0);
                event.setSource(InputDevice.SOURCE_TOUCHSCREEN);
                sendPointerSync(event);
                event.recycle();
            }
            Thread.sleep(1250);
            shot("keyboard");
            bounds(true);
            back();
            Thread.sleep(850);
            bounds(false);
            js("navigate('settings');document.querySelector('.langSwitch').click()");
            check("state.lang==='en' && document.querySelector('h1').textContent==='Settings'");
            js("document.querySelector('.langSwitch').click();navigate('all')");
            check("state.lang==='zh'");
            js("document.querySelector('.tile').click()");
            check("document.querySelector('.detailbody .hero img').naturalWidth>0");
            shot("detail");
            js("document.querySelector('[data-action=shareRecipe]').click()");
            check("LibraryUI.open() && document.querySelector('#ioScope').value==='single' && document.querySelector('[data-file=export]').innerText.includes('1')");
            js("document.querySelector('#libraryPane button[data-file=close]').click()");
            check("!LibraryUI.open() && state.detail");
            getUiAutomation().setRotation(UiAutomation.ROTATION_FREEZE_90);
            try {
                check("innerWidth>innerHeight");
                shot("landscape");
                bounds(false);
                check("document.querySelector('.modalfoot').getBoundingClientRect().bottom<=innerHeight+1");
            } finally {
                getUiAutomation().setRotation(UiAutomation.ROTATION_FREEZE_0);
                getUiAutomation().setRotation(UiAutomation.ROTATION_UNFREEZE);
            }
            check("innerHeight>innerWidth");
            Thread.sleep(850);
            if(edge) {
                if(android.provider.Settings.Secure.getInt(app.getContentResolver(),"navigation_mode",0)!=2)
                    throw new AssertionError("Enable gesture navigation first");
                int yMid=web.getHeight()/2;
                String swipe="input swipe 4 "+yMid+" "+(web.getWidth()/2)+" "+yMid+" 210";
                try(java.io.InputStream input=new ParcelFileDescriptor.AutoCloseInputStream(
                        getUiAutomation().executeShellCommand(swipe))){
                    while(input.read()!=-1) {}
                }
            } else back();
            check("!state.detail");
            js("document.querySelector('[data-action=camera]').click()");
            check("state.view==='camera' && document.body.innerText.includes('USB RAW')");
            shot("usb");
            js("cameraChanged({status:'connected',model:'X-T3',firmware:'5.11'});");
            check("document.querySelectorAll('.slot').length===7 && document.querySelector('#choose').options.length>1");
            js("let pick=document.querySelector('#choose');pick.selectedIndex=1;pick.dispatchEvent(new Event('change',{bubbles:true}))");
            check("document.querySelector('#preview').disabled && document.querySelector('.slot').dataset.phase==='pending'");
            js("document.querySelector('.slot[data-value=C2]').click()");
            check("document.querySelector('#choose').value==='' && document.querySelector('.slot').dataset.phase==='pending'");
            js("document.querySelector('#content').scrollTop=0");
            shot("banks");
            js("cameraChanged({status:'offline'});navigate('settings');");
            check("document.querySelector('.syncLink')");
            js("document.querySelector('.syncLink').click()");
            check("LibraryUI.open() && document.querySelector('#ioFormat') && document.querySelector('.filePick')");
            js("document.querySelector('#ioScope').value='examples';document.querySelector('#ioScope').dispatchEvent(new Event('change',{bubbles:true}))");
            check("document.querySelector('[data-file=export]').innerText.includes('8')");
            shot("exchange");
            back();
            check("!LibraryUI.open()");
            back();
            check("document.querySelector('#bodyFilter') && !LibraryUI.open()");
            for(String camera:new String[]{"X-T2","X-T20","X-T3"}){
                js("(()=>{let menu=document.querySelector('#bodyFilter');menu.value='"+camera+"';menu.dispatchEvent(new Event('change',{bubbles:true}))})()");
                check("state.body==='"+camera+"' && document.querySelector('.tile')");
            }
            js("document.querySelector('[data-action=clearFilters]')?.click();state.body='all';remember();render()");
            protocol();
            String sample=js("JSON.stringify({rows:state.rows,cameras:state.cameras})");
            String initial=Python.getInstance().getModule("json").callAttr("loads",sample).toString();
            java.io.File temp=new java.io.File(app.getCacheDir(),"exchange-"+System.nanoTime());
            PyObject phone=Python.getInstance().getModule("mobile").callAttr("Phone",temp.toString(),initial,"{}");
            String input="name,zh,filmSimulation,models\nForest,森林,Provia,X-T3";
            String feedback=phone.callAttr("add_file",input.getBytes("UTF-8")).toString();
            if(!feedback.contains("added")) throw new AssertionError(feedback);
            String snapshot=phone.callAttr("snapshot",false).toString();
            org.json.JSONArray all=new org.json.JSONObject(snapshot).getJSONArray("rows");
            String key=all.getJSONObject(all.length()-1).getString("id");
            String request=new org.json.JSONObject().put("ids",new org.json.JSONArray().put(key)).put("format","csv").toString();
            byte[] output=phone.callAttr("export_file",request).toJava(byte[].class);
            if(!new String(output,"UTF-8").contains("森林")) throw new AssertionError("missing CSV name");
            result.putString("result","PASS "+id+" catalog, photos, details, language, USB guidance, C1-C7, filters and exchanges panel");
            finish(Activity.RESULT_OK,result);
        } catch(Throwable e) {
            result.putString("error",android.util.Log.getStackTraceString(e));
            finish(Activity.RESULT_CANCELED,result);
        }
    }
}
