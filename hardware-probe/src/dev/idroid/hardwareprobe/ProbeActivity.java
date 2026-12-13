package dev.idroid.hardwareprobe;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.ClipData;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.view.WindowManager;
import android.widget.*;
import java.io.*;

public final class ProbeActivity extends Activity {
    private Button start, share, save;
    private TextView status;
    private volatile HardwareProbe probe;
    static final String FILE="idroid-hardware-report.json";
    static final Uri REPORT=Uri.parse("content://dev.idroid.hardwareprobe.report/"+FILE);
    @Override public void onCreate(Bundle b) {
        super.onCreate(b);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        LinearLayout l=new LinearLayout(this);
        l.setOrientation(LinearLayout.VERTICAL);
        l.setPadding(24,36,24,24);
        l.setBackgroundColor(Color.WHITE);
        TextView title=new TextView(this);
        title.setText("iDroid Hardware Probe");
        title.setTextSize(25); title.setTextColor(Color.BLACK);
        l.addView(title);
        TextView intro=new TextView(this);
        intro.setText("Диагностика Camera2 и датчиков для камеры и Рулетки iDroid.\n\nЗакрой iDroid и другие приложения камеры. Разреши доступ к камере. Направь телефон на хорошо освещённую комнату, плавно поворачивай его во время теста.\n\nФотографии и видео не сохраняются. Интернет, root и ADB не нужны.");
        intro.setTextSize(16);intro.setTextColor(Color.DKGRAY);l.addView(intro);
        start=new Button(this);start.setText("Начать диагностику");l.addView(start);
        status=new TextView(this);status.setTextSize(15);status.setTextColor(Color.BLACK);l.addView(status);
        save=new Button(this);save.setText("Сохранить JSON");l.addView(save);
        share=new Button(this);share.setText("Поделиться отчётом");l.addView(share);
        ScrollView scroll=new ScrollView(this);scroll.addView(l);setContentView(scroll);
        start.setOnClickListener(v->{
            if(checkSelfPermission(Manifest.permission.CAMERA)!=PackageManager.PERMISSION_GRANTED)
                requestPermissions(new String[]{Manifest.permission.CAMERA},7);
            else runProbe();
        });
        share.setOnClickListener(v->{
            Intent i=new Intent(Intent.ACTION_SEND).setType("application/json").putExtra(Intent.EXTRA_STREAM,REPORT);
            i.setClipData(ClipData.newRawUri("iDroid report",REPORT));
            i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            startActivity(Intent.createChooser(i,"Отправить отчёт"));
        });
        save.setOnClickListener(v->{
            Intent i=new Intent(Intent.ACTION_CREATE_DOCUMENT).setType("application/json").addCategory(Intent.CATEGORY_OPENABLE);
            i.putExtra(Intent.EXTRA_TITLE,FILE);startActivityForResult(i,8);
        });
        boolean ready=new File(getFilesDir(),FILE).isFile();
        share.setEnabled(ready);save.setEnabled(ready);
        status.setText(ready?"Отчёт готов. Можно сохранить или отправить.":"Готов к диагностике.");
    }
    @Override public void onRequestPermissionsResult(int req,String[] p,int[] r){
        super.onRequestPermissionsResult(req,p,r);
        if(req==7 && r.length>0 && r[0]==PackageManager.PERMISSION_GRANTED)runProbe();
        else status.setText("Для теста требуется разрешение камеры.");
    }
    private void runProbe(){
        if(probe!=null)return;
        start.setEnabled(false);save.setEnabled(false);share.setEnabled(false);
        HardwareProbe work=new HardwareProbe(this,s->runOnUiThread(()->status.setText(s)));
        probe=work;
        new Thread(()->{
            String message;
            boolean ok=false;
            try {
                byte[] json=work.run().toString(2).getBytes(java.nio.charset.StandardCharsets.UTF_8);
                File tmp=new File(getFilesDir(),FILE+".tmp");
                try(FileOutputStream f=new FileOutputStream(tmp)){f.write(json);}
                if(!tmp.renameTo(new File(getFilesDir(),FILE)))throw new IOException("rename failed");
                ok=true; message="Отчёт готов ("+(json.length/1024)+" КБ). Сохрани JSON и прикрепи его в чат.";
            }catch(Exception e){message="Ошибка: "+e;}
            final boolean ready=ok||new File(getFilesDir(),FILE).isFile();
            final String result=message;
            runOnUiThread(()->{probe=null;start.setEnabled(true);save.setEnabled(ready);share.setEnabled(ready);status.setText(result);});
        },"probe-worker").start();
    }
    @Override protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
        if(request==8 && result==RESULT_OK && data!=null && data.getData()!=null){
            try(InputStream in=new FileInputStream(new File(getFilesDir(),FILE));
                OutputStream out=getContentResolver().openOutputStream(data.getData(),"wt")){
                if(out==null)throw new IOException("no output stream");
                byte[] buf=new byte[32768];int n;while((n=in.read(buf))!=-1)out.write(buf,0,n);
                status.setText("JSON сохранён. Прикрепи его в чат.");
            }catch(Exception e){status.setText("Ошибка сохранения: "+e);}
        }
    }
    @Override protected void onDestroy(){HardwareProbe p=probe;if(p!=null)p.cancel();super.onDestroy();}
}
