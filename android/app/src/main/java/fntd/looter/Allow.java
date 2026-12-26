package fntd.looter;

import android.app.Activity;
import android.content.Intent;
import android.media.projection.MediaProjectionManager;
import android.os.Bundle;

/** A page that can't be seen. Android only takes the question whether the screen may be recorded from a page, and this one asks nothing else. */
public class Allow extends Activity {
    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        if (state == null) startActivityForResult(getSystemService(MediaProjectionManager.class).createScreenCaptureIntent(), 1);
    }

    @Override
    protected void onActivityResult(int which, int result, Intent data) {
        Film.answered(result, data);
        finish();
    }
}
