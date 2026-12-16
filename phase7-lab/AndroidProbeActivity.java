// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.phase7;

import android.app.Activity;
import android.os.Bundle;
import android.os.Process;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/** Phone-only launcher for synthetic tests. No account, network or iDroid data access. */
public final class AndroidProbeActivity extends Activity {
    private final List<Button> controls=new ArrayList<>();
    private TextView output;
    private boolean running;
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        LinearLayout layout=new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        int pad=(int)(16*getResources().getDisplayMetrics().density);
        layout.setPadding(pad,pad,pad,pad);
        TextView header=new TextView(this);
        header.setText("iDroid — отдельная проверка безопасности\nТолько искусственные данные. Не вводите Apple ID.\n1. Создать тестовые ключи.\n2. Проверить изоляцию.\n3. Завершить процесс, открыть приложение снова.\n4. Проверить сохранённые ключи.\n5. Проверить отказ после удаления тестового ключа.");
        header.setTextSize(16);layout.addView(header);
        add(layout,"1. Создать тестовые ключи",()->runProbe("initialize"));
        add(layout,"2. Проверить изоляцию",()->runProbe("isolation"));
        add(layout,"3. Завершить тестовый процесс",()->{
            finishAndRemoveTask();
            Process.killProcess(Process.myPid());
        });
        add(layout,"4. Проверить после перезапуска",()->runProbe("reopen"));
        add(layout,"5. Удалить только тестовый ключ и проверить отказ",()->runProbe("missing-key"));
        output=new TextView(this);
        output.setTextIsSelectable(true);
        output.setTextSize(14);
        output.setText(getPreferences(MODE_PRIVATE).getString("synthetic-results","Результаты появятся здесь."));
        layout.addView(output);
        ScrollView scroll=new ScrollView(this);scroll.addView(layout);setContentView(scroll);
    }
    private void add(LinearLayout layout,String title,Runnable action) {
        Button b=new Button(this);b.setText(title);b.setAllCaps(false);
        b.setOnClickListener(v->{if(!running)action.run();});
        controls.add(b);layout.addView(b);
    }
    private void runProbe(String mode) {
        running=true;
        for(Button b:controls)b.setEnabled(false);
        String previous=output.getText().toString();
        output.setText(previous+"\n\n"+mode+": running");
        Thread t=new Thread(()->{
            Bundle result=new Bundle();
            String status="PASS";
            try {AndroidHardwareProbe.execute(getApplicationContext(),mode,result);}
            catch(Exception|AssertionError e) {
                status="FAIL";result.putString("failure",e.getClass().getSimpleName()+": "+e.getMessage());
            }
            List<String> names=new ArrayList<>(result.keySet());Collections.sort(names);
            StringBuilder report=new StringBuilder(previous).append("\n\n").append(mode).append(": ").append(status);
            for(String name:names)report.append("\n").append(name).append("=").append(result.get(name));
            String text=report.toString();
            // The report contains only synthetic probe outcomes, never key material.
            getPreferences(MODE_PRIVATE).edit().putString("synthetic-results",text).commit();
            runOnUiThread(()->{
                if(isDestroyed())return;
                output.setText(text);running=false;
                for(Button b:controls)b.setEnabled(true);
            });
        },"synthetic-hardware-probe");
        t.start();
    }
}
