package fntd.looter;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.res.ColorStateList;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.view.Gravity;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Switch;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.function.Consumer;

/** What all pages of the app have: how they look, and the settings that are changed there. */
abstract class Page extends Activity {
    static final String MAKER = Build.MANUFACTURER.toLowerCase(Locale.ROOT), OPPO = "oneplus|oppo|realme";       // those three have the same system
    static final String REPORTS = "When something goes wrong, and with each version once after your first night, your first run on Endless and your first way to each kind of "
            + "elevator, the log, your settings, the kind of phone and pictures of the game go to the maker of this. The chat, the list of players and the names over units can't be "
            + "read on them, and other apps on top of the game are black. A name above a player can be read. With each report goes a random number of this copy of the app, so that "
            + "several from one phone can be told apart.";
    static final int BACK = 0xFF1B1D20, RAISED = 0xFF3A3F45, TEXT = 0xFFECEDEE, DIM = 0xFFA9AFB5, BLUE = 0xFF1677E6;
    private static final int TINT = 0xFF1C3A5E, TINT_TEXT = 0xFF8AC2FF, OFF = 0xFF6C737A;
    private static final int[][] ON_OR_OFF = {{android.R.attr.state_checked}, {}};
    private static final long AGAIN_MS = 1000;

    final Handler main = new Handler(Looper.getMainLooper());
    private final List<Choice> choices = new ArrayList<>();
    private final Map<String, Switch> switches = new HashMap<>();
    LinearLayout page;
    JSONObject now;                                             // the settings, once Python has told them
    private boolean asked, old, painting;                       // old: another page may have changed them. painting: no finger does that now

    /** A button for one thing that a setting can be. */
    private static final class Choice {
        final String name;
        final Object value;
        final TextView button;

        Choice(String name, Object value, TextView button) {
            this.name = name;
            this.value = value;
            this.button = button;
        }
    }

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        page = column();
        page.setPadding(dp(20), dp(20), dp(20), dp(40));
        ScrollView all = new ScrollView(this);
        all.setBackgroundColor(BACK);
        all.setFitsSystemWindows(true);
        all.addView(page);
        setContentView(all);
    }

    @Override
    protected void onResume() {
        super.onResume();
        old = true;
        main.post(refresh);
    }

    @Override
    protected void onPause() {
        super.onPause();
        main.removeCallbacks(refresh);
    }

    private final Runnable refresh = new Runnable() {
        @Override
        public void run() {
            main.removeCallbacks(this);
            show();
            main.postDelayed(this, AGAIN_MS);
        }
    };

    /** Once a second while it is in front. */
    void show() {
        if (!Brain.ready || asked || !old) return;
        asked = true;
        old = false;
        Brain.ask(this::settings, "settings");
    }

    // ---- the settings
    /** Puts the buttons for them there. all: what they can be. */
    abstract void build(JSONObject all) throws JSONException;

    /** What else there is to show about how they are now. */
    abstract void changed() throws JSONException;

    private void settings(String text) {
        asked = false;
        if (text == null) {
            old = true;
            return;
        }
        try {
            boolean first = now == null;
            now = new JSONObject(text);
            if (first) build(now.getJSONObject("choices"));
        } catch (JSONException e) {
            Notes.add("settings: " + e);
        }
        paint();
    }

    void paint() {
        painting = true;
        try {
            for (Choice c : choices) {
                Object have = now.get(c.name);
                paint(c.button, have instanceof JSONArray ? has((JSONArray) have, c.value) : have.equals(c.value));
            }
            for (Map.Entry<String, Switch> one : switches.entrySet()) one.getValue().setChecked(Boolean.TRUE.equals(now.opt(one.getKey())));
            changed();
        } catch (JSONException e) {
            Notes.add("settings: " + e);
        }
        painting = false;
    }

    void choose(LinearLayout to, String title, String name, JSONArray values, int inRow) throws JSONException {
        add(to, text(title, 15, TEXT, false), 14);
        LinearLayout row = null;
        for (int i = 0; i < values.length(); i++) {
            Object value = values.get(i);
            if (i % inRow == 0) row = row(to);
            choices.add(new Choice(name, value, cell(row, called(name, value), () -> pick(name, value))));
        }
    }

    void onOff(LinearLayout to, String title, String name) {
        switches.put(name, onOff(to, title, on -> change(name, on)));
    }

    Switch onOff(LinearLayout to, String title, Consumer<Boolean> then) {
        Switch s = new Switch(this);
        s.setText(title);
        s.setTextSize(16);
        s.setTextColor(TEXT);
        s.setMinHeight(dp(48));
        s.setThumbTintList(new ColorStateList(ON_OR_OFF, new int[]{TINT_TEXT, DIM}));               // with the colours of the phone's own theme,
        s.setTrackTintList(new ColorStateList(ON_OR_OFF, new int[]{BLUE, OFF}));                    // what is on can be as dark as the page
        s.setOnCheckedChangeListener((button, on) -> {
            if (!painting) then.accept(on);
        });
        return add(to, s, 8);
    }

    /** What a choice is called on its button. */
    private static String called(String name, Object value) {
        if (value.equals(0)) return "Never";
        if (name.equals("place")) {
            switch (value.toString()) {
                case "": return "Automatic";
                case "start": return "Entrance";
                case "middle": return "Middle";
                case "end": return "Exit";
                default: return value.toString();
            }
        }
        if (!name.equals("lift")) return value.toString();
        switch (value.toString()) {
            case "": return "Last played";
            case "night": return "Nights";
            case "endless": return "Endless";
            case "christmas": return "Christmas";
            case "christmas endless": return "Christmas Endless";
            default: return value.toString();
        }
    }

    private void pick(String name, Object value) {
        try {
            if (!(now.get(name) instanceof JSONArray)) {
                change(name, value);
                return;
            }
            JSONArray have = now.getJSONArray(name), next = new JSONArray();
            for (int i = 0; i < have.length(); i++) if (!have.get(i).equals(value)) next.put(have.get(i));
            change(name, has(have, value) ? next : next.put(value));
        } catch (JSONException e) {
            Notes.add("settings: " + e);
        }
    }

    void change(String name, Object value) {
        Brain.ask(this::settings, "change", name, value instanceof String ? JSONObject.quote((String) value) : value.toString());
    }

    static boolean has(JSONArray all, Object one) {
        for (int i = 0; i < all.length(); i++) if (one.equals(all.opt(i))) return true;
        return false;
    }

    // ---- what more than one page says
    /** What to know before it plays for a whole night. */
    void tips(LinearLayout to) {
        add(to, text("Leave the phone on the charger with the game in front, and for a whole night set its screen timeout to 10 minutes.", 15, DIM, false), 8);
        add(to, text("In Roblox's own settings Movement Mode has to be Default, not Tap to Move.", 15, DIM, false), 8);
        add(to, text("When you touch the game yourself, it waits for 5 seconds. Press STOP on its bar if you want to go on yourself, and Turn off when you play without it.",
                15, DIM, false), 8);
        if (Film.needed()) {
            add(to, text((App.chromebook() ? "Your Chromebook asks at START which screen this app may see: choose the one with the game there, and press Share. Leave the mouse "
                    + "pointer beside the game's words and numbers then, because it is on the pictures. " : "Your Android asks at START whether the screen may be recorded: that is "
                    + "how it sees the game on this phone. Tick \"Don't show again\" if that is there, and press Start now. ")
                    + "It keeps no film, and pictures only leave your phone with a report.", 15, DIM, false), 8);
        }
        itsOwnRules(to);
    }

    /** Some makers close apps by rules of their own, and then Android may not start them again. Its answer about the battery doesn't know of that. */
    private void itsOwnRules(LinearLayout to) {
        if (MAKER.equals("xiaomi")) {                           // Redmi and POCO say that, too
            add(to, text("Allow Autostart as well. Otherwise your phone closes it for good when you clear the recent apps, when the game "
                    + "needs the memory, or when it gets an update.", 15, DIM, false), 8);
            add(to, button("Open Autostart", false, () -> {
                if (!open(new Intent("miui.intent.action.OP_AUTO_START").setPackage("com.miui.securitycenter"))) appInfo();     // it is there, too
            }), 8);
        } else if (MAKER.matches(OPPO)) {
            add(to, text("Your phone also closes apps by rules of its own. Open App info, then Battery usage, and allow background activity "
                    + "and, if it is there, auto launch.", 15, DIM, false), 8);
            add(to, button("Open App info", false, this::appInfo), 8);
        } else if (MAKER.matches("(honor|huawei|vivo|tecno|infinix|itel|zte|nubia).*")) {
            add(to, text("Your phone also closes apps by rules of its own. Search its settings for " + (MAKER.matches("(honor|huawei).*")
                    ? "App launch, switch FNTD Looter 2 off there, and leave all three switches on in the window that comes up." : "Autostart, and allow it for FNTD Looter 2."),
                    15, DIM, false), 8);
            add(to, button("Open the settings", false, () -> open(new Intent(Settings.ACTION_SETTINGS))), 8);
        } else if (App.samsung()) {
            add(to, text("Samsung's Game Booster can lock the game when nobody touches it for a while. Set Touch protection to Never there.", 15, DIM, false), 8);
        }
    }

    // ---- what the buttons do
    Uri itself() {
        return Uri.fromParts("package", getPackageName(), null);
    }

    /** Without the uId Android 13 doesn't show "Allow restricted settings" on that page. */
    void appInfo() {
        open(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, itself()).putExtra("uId", getApplicationInfo().uid));
    }

    boolean open(Intent i) {
        try {
            startActivity(i);
            return true;
        } catch (ActivityNotFoundException | SecurityException e) {
            Notes.add("can't open " + i.getAction() + ": " + e);
            say("Your phone doesn't have that page: " + e.getMessage());
            return false;
        }
    }

    void say(String text) {
        Toast.makeText(this, text, Toast.LENGTH_LONG).show();
    }

    // ---- how it looks
    int dp(int n) {
        return Math.round(n * getResources().getDisplayMetrics().density);
    }

    <V extends View> V add(LinearLayout to, V what, int above) {
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        p.topMargin = dp(above);
        to.addView(what, p);
        return what;
    }

    LinearLayout column() {
        LinearLayout c = new LinearLayout(this);
        c.setOrientation(LinearLayout.VERTICAL);
        return c;
    }

    /** The top of a page behind the first one. */
    void top(String title) {
        LinearLayout row = add(page, new LinearLayout(this), 0);
        row.addView(button("Back", false, this::finish), new LinearLayout.LayoutParams(dp(88), LinearLayout.LayoutParams.WRAP_CONTENT));
        TextView t = text(title, 24, TEXT, true);
        t.setGravity(Gravity.CENTER_VERTICAL);
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.MATCH_PARENT, 1);
        p.leftMargin = dp(16);
        row.addView(t, p);
    }

    void head(LinearLayout to, String text) {
        add(to, text(text, 19, TEXT, true), 32);
    }

    /** What to know about the setting above it. */
    TextView note(LinearLayout to, String text) {
        return add(to, text(text, 13, DIM, false), 4);
    }

    TextView text(String text, int size, int colour, boolean bold) {
        TextView t = new TextView(this);
        t.setText(text);
        t.setTextSize(size);
        t.setTextColor(colour);
        t.setLineSpacing(0, 1.15f);
        if (bold) t.setTypeface(Typeface.DEFAULT_BOLD);
        return t;
    }

    TextView button(String text, boolean strong, Runnable press) {
        TextView b = text(text, 16, strong ? 0xFFFFFFFF : TEXT, true);
        b.setGravity(Gravity.CENTER);
        b.setMinHeight(dp(48));
        b.setPadding(dp(8), dp(8), dp(8), dp(8));
        b.setBackground(plate(strong ? BLUE : RAISED));
        b.setOnClickListener(v -> press.run());
        return b;
    }

    LinearLayout row(LinearLayout to) {
        return add(to, new LinearLayout(this), 8);
    }

    /** A button in a row, as wide as the others there. */
    TextView cell(LinearLayout row, String text, Runnable press) {
        TextView b = button(text, false, press);
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.MATCH_PARENT, 1);
        if (row.getChildCount() > 0) p.leftMargin = dp(6);
        row.addView(b, p);
        return b;
    }

    private void paint(TextView button, boolean picked) {
        button.setBackground(plate(picked ? TINT : RAISED));
        button.setTextColor(picked ? TINT_TEXT : TEXT);
        button.setSelected(picked);
    }

    GradientDrawable plate(int colour) {
        GradientDrawable d = new GradientDrawable();
        d.setColor(colour);
        d.setCornerRadius(dp(10));
        return d;
    }

    static void see(boolean shown, View... those) {
        for (View v : those) v.setVisibility(shown ? View.VISIBLE : View.GONE);
    }
}
