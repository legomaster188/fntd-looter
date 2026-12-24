package fntd.looter.phonetest;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.Intent;
import android.content.res.Configuration;
import android.net.Uri;
import android.os.Bundle;
import android.provider.Settings;
import android.view.View;
import android.view.WindowInsetsController;
import android.widget.TextView;
import android.widget.Toast;

/** The page that tells the tester what to do, step by step. */
public class MainActivity extends Activity {
    static final String[] ROBLOX = {"com.roblox.client", "com.roblox.client.vnggames"};

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        setContentView(R.layout.main);
        boolean dark = (getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES;
        int light = WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS;
        getWindow().getInsetsController().setSystemBarsAppearance(dark ? 0 : light, light);      // or the clock can't be read
        findViewById(R.id.allow).setOnClickListener(v -> open(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)));
        // without the uId Android 13 doesn't show "Allow restricted settings" on that page
        findViewById(R.id.restricted).setOnClickListener(v -> open(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                Uri.fromParts("package", getPackageName(), null)).putExtra("uId", getApplicationInfo().uid)));
        findViewById(R.id.play).setOnClickListener(v -> play());
        findViewById(R.id.send).setOnClickListener(v -> send());
        findViewById(R.id.forget).setOnClickListener(v -> {
            Store.of(this).forget();
            refresh();
        });
    }

    @Override
    protected void onResume() {
        super.onResume();
        refresh();
    }

    private void refresh() {
        boolean on = TestService.on != null;
        ((TextView) findViewById(R.id.allow_text)).setText(on ? R.string.allow_done : R.string.allow_text);
        for (int id : new int[] {R.id.allow, R.id.restricted_text, R.id.restricted}) findViewById(id).setVisibility(on ? View.GONE : View.VISIBLE);
        int n = Store.of(this).pictures().size();
        ((TextView) findViewById(R.id.send_state)).setText(n == 0 ? getString(R.string.send_none) : getString(R.string.send_some, n));
        findViewById(R.id.send).setEnabled(!Store.of(this).empty());
        findViewById(R.id.forget).setEnabled(n > 0);
    }

    private void open(Intent i) {
        try {
            startActivity(i);
        } catch (ActivityNotFoundException e) {
            Toast.makeText(this, e.getMessage(), Toast.LENGTH_LONG).show();
        }
    }

    private void play() {
        for (String name : ROBLOX) {
            Intent i = getPackageManager().getLaunchIntentForPackage(name);
            if (i != null) {
                open(i);
                return;
            }
        }
        Toast.makeText(this, R.string.play_missing, Toast.LENGTH_LONG).show();
    }

    private void send() {
        findViewById(R.id.send).setEnabled(false);
        new Thread(() -> {
            try {
                Uri file = Store.of(this).zip();
                runOnUiThread(() -> {
                    Intent i = new Intent(Intent.ACTION_SEND).setType("application/zip").putExtra(Intent.EXTRA_STREAM, file)
                            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                    i.setClipData(ClipData.newRawUri(null, file));
                    open(Intent.createChooser(i, null));
                });
            } catch (Exception e) {
                runOnUiThread(() -> Toast.makeText(this, getString(R.string.send_failed, e.getMessage()), Toast.LENGTH_LONG).show());
            }
            runOnUiThread(this::refresh);
        }).start();
    }
}
