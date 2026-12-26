package fntd.looter;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;
import android.provider.Settings;
import android.view.Gravity;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.text.DateFormat;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/** The app's own page: how to set it up, what it plays, and how that goes. */
public class MainActivity extends Activity {
    private static final String MAKER = Build.MANUFACTURER.toLowerCase(Locale.ROOT), OPPO = "oneplus|oppo|realme";      // those three have the same system
    private static final int BACK = 0xFF1B1D20, RAISED = 0xFF3A3F45, TEXT = 0xFFECEDEE, DIM = 0xFFA9AFB5, BLUE = 0xFF1677E6, TINT = 0xFF1C3A5E, TINT_TEXT = 0xFF8AC2FF;
    private static final long AGAIN_MS = 1000;
    private static final int STOPPED = 6;                       // after so many looks it isn't just starting any more
    private static final String SENDING = "Sending";

    private final Handler main = new Handler(Looper.getMainLooper());
    private final List<Choice> choices = new ArrayList<>();
    private LinearLayout page, play, enchants;
    private TextView allowText, restrictedText, batteryText, guide, takes, how, log, sent, news, turned;
    private TextView allow, restricted, battery, yes, no, get, turn;
    private JSONObject now;                                     // the settings, once Python has told them
    private boolean asked;
    private int missing;                                       // so many looks in a row it was switched on in the phone's settings, but not running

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
        page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        page.setPadding(dp(20), dp(20), dp(20), dp(40));
        ScrollView all = new ScrollView(this);
        all.setBackgroundColor(BACK);
        all.setFitsSystemWindows(true);
        all.addView(page);
        setContentView(all);

        add(page, text("FNTD Looter 2", 24, TEXT, true), 0);
        add(page, text("Plays nights and Endless of Five Nights TD Legacy by itself.", 15, DIM, false), 4);
        news = add(page, text("", 15, TEXT, false), 16);
        get = add(page, button("Update", true, () -> Updater.get(this)), 8);
        turned = add(page, text("", 15, TEXT, false), 16);
        turn = add(page, button("Turn off", false, this::turn), 8);

        head(page, "1. Set it up");
        allowText = add(page, text("", 15, DIM, false), 8);
        allow = add(page, button("Open Accessibility", true, () -> open(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))), 8);
        restrictedText = add(page, text("Is it grey there, or does your phone say \"Restricted setting\" or \"App was denied access\"? Android does that to "
                + "apps that aren't from the Play Store. Allow it once:\n"
                + "1. Tap FNTD Looter 2 there all the same, and close the message.\n"
                + "2. Open App info and choose Allow restricted settings. It is behind the three dots at the top, or at the bottom of that page, and only after step 1.\n"
                + "3. Go back to Accessibility and switch it on." + (MAKER.matches(OPPO) ? "\nIf the switch goes off again at once, install the app once more, with an "
                + "installer app like SAI, or by opening the downloaded file in the phone's own file manager." : ""), 15, DIM, false), 12);
        restricted = add(page, button("Open App info", false, this::appInfo), 8);
        batteryText = add(page, text("", 15, DIM, false), 16);
        battery = add(page, button("Let it run", true, this::askForBattery), 8);
        itsOwnRules();
        add(page, text("Report problems by itself? When something goes wrong, and with each version once after your first night, your first run on Endless and your first "
                + "way to each kind of elevator, the log, your settings, the kind of phone and pictures of the game go to the maker of this. The chat, the list of players and the names over units can't be read on them, and other apps on top of "
                + "the game are black. A name above a player can be read. With each report goes a random number of this copy of the app, so that several from one "
                + "phone can be told apart.", 15, DIM, false), 16);
        LinearLayout both = row(page);
        yes = cell(both, "Yes", () -> change("reports", true));
        no = cell(both, "No", () -> change("reports", false));

        head(page, "2. Choose what it plays");
        play = new LinearLayout(this);
        play.setOrientation(LinearLayout.VERTICAL);
        add(page, play, 0);
        add(play, text("Loading", 15, DIM, false), 8);

        head(page, "3. Play");
        add(page, text("Join Five Nights TD Legacy. A small bar is at the right edge there: press START on it. From where you come into the lobby it goes to an elevator by "
                + "itself, and from anywhere else you walk into one. Then it does everything: it picks the night, places and upgrades units, and presses Play Again. In the "
                + "elevator to Endless it plays that instead. When you touch the game yourself, it waits for 5 seconds. Press STOP if you "
                + "want to go on yourself. " + (!Film.needed() ? "" : (App.chromebook() ? "Your Chromebook asks at START which screen this app may see: choose the one with the game there, and press "
                + "Share. Leave the mouse pointer beside the game's words and numbers then, because it is on the pictures. " : "Your Android asks at START whether the screen may be "
                + "recorded: that is how it sees the game on this phone. Tick \"Don't show again\" if that is there, and press Start now. ")
                + "It keeps no film, and pictures only leave your phone with a report. ")
                + "Leave the phone on the charger, with the game in front, and for a whole night set its screen timeout to 10 minutes. "
                + "In Roblox's own settings Movement Mode has to be Default, not Tap to Move.\n\nWhen you play without it, press Turn off, on the bar or at the "
                + "top of this page. The bar is gone then until you turn it on here again.",
                15, DIM, false), 8);
        add(page, button("Open Roblox", true, this::openRoblox), 8);

        head(page, "Auto enchant");
        add(page, text("Open the Enchant page in the game and choose a unit there. Then press START on the bar, or STOP and START if it is started already: it presses "
                + "ENCHANT until that unit has one of the enchants you choose here, or a rarer one. It only spends Souls that you have, and never buys any. "
                + "For this the game has to be in English: it reads there what your unit has.",
                15, DIM, false), 8);
        enchants = new LinearLayout(this);
        enchants.setOrientation(LinearLayout.VERTICAL);
        add(page, enchants, 0);

        head(page, "How it goes");
        how = add(page, text("", 15, TEXT, false), 8);
        log = add(page, text("", 12, DIM, false), 8);
        log.setTypeface(Typeface.MONOSPACE);
        both = row(page);
        cell(both, "Send a report", this::report);
        cell(both, "Share the log", this::share);
        add(page, text("A report sends the log, your settings, the kind of phone and pictures of the game to the maker of this, also if you chose No in step 1.", 13, DIM, false), 6);
        sent = add(page, text("", 15, DIM, false), 8);
        add(page, text("Version " + App.version().versionName, 13, DIM, false), 24);
    }

    @Override
    protected void onResume() {
        super.onResume();
        Updater.on(this);
        main.post(refresh);
    }

    @Override
    protected void onPause() {
        super.onPause();
        Updater.on(null);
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

    private void show() {
        boolean on = LooterService.on != null, runs = getSystemService(PowerManager.class).isIgnoringBatteryOptimizations(getPackageName());
        missing = on || !switchedOn() ? 0 : missing + 1;
        long off = App.kept().getLong("off", 0);
        if (missing == STOPPED) Notes.add("it is switched on in the phone's settings, but it isn't running");
        allowText.setText(on ? "\u2713 It is switched on under Accessibility."
                : missing >= STOPPED ? "It is switched on under Accessibility, but your phone has closed it. Switch it off there and on again. If that doesn't help, restart your phone."
                : (off == 0 ? "" : "It was switched off at " + DateFormat.getTimeInstance(DateFormat.SHORT).format(off) + ". If that wasn't you, your phone did "
                + "it by itself. " + (MAKER.matches(OPPO) ? "Open Phone Manager, then Viruses & risks, then Block suspicious app activities, and put it on the allowlist there. " : "")
                + "Please press Send a report, below.\n\n") + "Switch it on under Accessibility, so that it can see the game and tap for you. It only does that while Roblox is in front. "
                + "\"FNTD Looter 2\" is often one page further there, in Installed apps or Downloaded apps.");
        for (View v : new View[] {turned, turn}) v.setVisibility(on ? View.VISIBLE : View.GONE);
        turned.setText(LooterService.away ? "It is turned off: no bar comes up in Roblox, and it does nothing." : "It is turned on: its bar comes up when you open Roblox.");
        turn.setText(LooterService.away ? "Turn on" : "Turn off");
        turn.setBackground(plate(LooterService.away ? BLUE : RAISED));
        allow.setVisibility(on ? View.GONE : View.VISIBLE);
        for (View v : new View[] {restrictedText, restricted}) v.setVisibility(on || missing >= STOPPED ? View.GONE : View.VISIBLE);
        batteryText.setText(runs ? "\u2713 It may run without battery limits." : "Let it run without battery limits. Otherwise the phone can stop it in the middle of a night.");
        battery.setVisibility(runs ? View.GONE : View.VISIBLE);
        news.setText(Updater.says());
        news.setVisibility(news.getText().length() > 0 ? View.VISIBLE : View.GONE);
        get.setVisibility(Updater.canGet() ? View.VISIBLE : View.GONE);
        log.setText(Notes.end(1200).trim());
        if (Brain.broken != null) {
            how.setText("This phone can't run it yet: " + Brain.broken + "\n\nPlease press Send a report, so that this can be fixed.");
            play.setVisibility(View.GONE);
            enchants.setVisibility(View.GONE);
        } else if (Brain.ready) {
            if (now == null && !asked) {
                asked = true;
                Brain.ask(this::settings, "settings");
            }
            Brain.ask(this::state, "state");
        }
    }

    /** Some makers close apps by rules of their own, and then Android may not start them again. Its answer about the battery doesn't know of that. */
    private void itsOwnRules() {
        if (MAKER.equals("xiaomi")) {                           // Redmi and POCO say that, too
            add(page, text("Allow Autostart as well. Otherwise your phone closes it for good when you clear the recent apps, when the game "
                    + "needs the memory, or when it gets an update.", 15, DIM, false), 16);
            add(page, button("Open Autostart", true, () -> {
                if (!open(new Intent("miui.intent.action.OP_AUTO_START").setPackage("com.miui.securitycenter"))) appInfo();     // it is there, too
            }), 8);
        } else if (MAKER.matches(OPPO)) {
            add(page, text("Your phone also closes apps by rules of its own. Open App info, then Battery usage, and allow background activity "
                    + "and, if it is there, auto launch.", 15, DIM, false), 16);
            add(page, button("Open App info", true, this::appInfo), 8);
        } else if (MAKER.matches("(honor|huawei|vivo|tecno|infinix|itel|zte|nubia).*")) {
            add(page, text("Your phone also closes apps by rules of its own. Search its settings for " + (MAKER.matches("(honor|huawei).*")
                    ? "App launch, switch FNTD Looter 2 off there, and leave all three switches on in the window that comes up." : "Autostart, and allow it for FNTD Looter 2."),
                    15, DIM, false), 16);
            add(page, button("Open the settings", true, () -> open(new Intent(Settings.ACTION_SETTINGS))), 8);
        } else if (App.samsung()) {
            add(page, text("Samsung's Game Booster can lock the game when nobody touches it for a while. Set Touch protection to Never there.", 15, DIM, false), 16);
        }
    }

    /** What the phone's settings say. They still say so after the phone has closed the app, but Android only starts it again once it was off and on. */
    private boolean switchedOn() {
        String all = Settings.Secure.getString(getContentResolver(), Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES);
        return (":" + all).contains(":" + getPackageName() + "/");
    }

    private void state(String text) {
        if (text == null) return;
        try {
            JSONObject s = new JSONObject(text);
            boolean runs = s.getBoolean("running");             // but not now: this page is in front, and not the game
            how.setText((runs ? "It is started, for " : "It will play ") + s.getString("night") + "."
                    + (runs ? " It only plays while the game is in front. STOP is on its bar there." : "") + "\nNights won: " + s.getInt("wins") + ", lost: " + s.getInt("losses")
                    + " since the app was opened." + (s.optInt("runs") == 0 ? "" : "\nEndless runs: " + s.optInt("runs") + ", the best until wave " + s.optInt("best_wave") + ".") + (s.optString("todo").isEmpty() ? "" : "\n\n" + s.optString("todo")) + (now != null && now.isNull("reports") ? "\n\nPlease say yes or no to problem reports, see step 1." : ""));
        } catch (JSONException e) {
            Notes.add("state: " + e);
        }
    }

    // ---- the settings
    private void settings(String text) {
        asked = false;
        if (text == null) return;
        try {
            boolean first = now == null;
            now = new JSONObject(text);
            if (first) build(now.getJSONObject("choices"));
            guide.setText(now.optString("guide"));
            takes.setText(now.optString("takes"));
            for (Choice c : choices) {
                Object have = now.get(c.name);
                paint(c.button, have instanceof JSONArray ? has((JSONArray) have, c.value) : have.equals(c.value));
            }
            paint(yes, Boolean.TRUE.equals(now.opt("reports")));
            paint(no, Boolean.FALSE.equals(now.opt("reports")));
        } catch (JSONException e) {
            Notes.add("settings: " + e);
        }
    }

    private void build(JSONObject all) throws JSONException {
        play.removeAllViews();
        choose(play, "Game", "game", all.getJSONArray("game"), 6);
        choose(play, "Night", "night", all.getJSONArray("night"), 6);
        choose(play, "Difficulty", "level", all.getJSONArray("level"), 3);
        guide = add(play, text("", 13, DIM, false), 8);
        add(play, text("For the Christmas nights choose the same: for 1-1 Game 1 and Night 1. Then choose the elevator for Christmas below.", 13, DIM, false), 8);
        choose(play, "Units it may place, by their slot", "slots", all.getJSONArray("slots"), 6);
        choose(play, "Upgrade units", "upgrade", new JSONArray().put(true).put(false), 6);
        choose(play, "1.5x speed", "speed", new JSONArray().put(true).put(false), 6);
        choose(play, "Faster nights", "faster", new JSONArray().put(true).put(false), 6);
        add(play, text("After a night without lost health it places units closer to where the enemies come in. If the base gets hurt, it goes back again.", 13, DIM, false), 8);
        choose(play, "Walk to the elevator", "elevator", new JSONArray().put(true).put(false), 6);
        add(play, text("From the lobby it goes by itself to the elevator you choose here. Off: you walk into one yourself.", 13, DIM, false), 8);
        choose(play, "Which elevator", "lift", all.getJSONArray("lift"), 2);
        add(play, text("Last played: the one you played in last, or else the one for nights. On Endless only the game counts of what you chose above, and not the night.", 13, DIM, false), 8);
        choose(play, "Reconnect", "reconnect", new JSONArray().put(true).put(false), 6);
        add(play, text("When the connection is lost, it presses Reconnect in Roblox and plays on. Off: it stays out.", 13, DIM, false), 14);
        choose(play, "Units on Endless, by their slot", "endless_slots", all.getJSONArray("endless_slots"), 6);
        choose(play, "On Endless sell everything at wave", "endless_end", all.getJSONArray("endless_end"), 6);
        add(play, text("Then the run ends, and the next one begins. The last present comes at wave 150.", 13, DIM, false), 8);
        choose(play, "Vote Naughty on Christmas Endless", "naughty", new JSONArray().put(true).put(false), 6);
        add(play, text("Off: it votes Nice, for 25% more Cookies from every boss. On: the waves are harder, but every boss can drop a present.", 13, DIM, false), 8);
        choose(enchants, "The enchants you want", "enchants", all.getJSONArray("enchants"), 3);
        takes = add(enchants, text("", 13, DIM, false), 8);
        choose(enchants, "Souls it may spend each time", "enchant_souls", all.getJSONArray("enchant_souls"), 6);
    }

    private void choose(LinearLayout to, String title, String name, JSONArray values, int inRow) throws JSONException {
        add(to, text(title, 15, TEXT, false), 14);
        LinearLayout row = null;
        for (int i = 0; i < values.length(); i++) {
            Object value = values.get(i);
            if (i % inRow == 0) row = row(to);
            choices.add(new Choice(name, value, cell(row, called(name, value), () -> pick(name, value))));
        }
    }

    /** What a choice is called on its button. */
    private static String called(String name, Object value) {
        if (value instanceof Boolean) return (Boolean) value ? "On" : "Off";
        if (value.equals(0)) return name.equals("enchant_souls") ? "All" : "Never";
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

    private void change(String name, Object value) {
        Brain.ask(this::settings, "change", name, value instanceof String ? JSONObject.quote((String) value) : value.toString());
    }

    private static boolean has(JSONArray all, Object one) {
        for (int i = 0; i < all.length(); i++) if (one.equals(all.opt(i))) return true;
        return false;
    }

    // ---- what the buttons do
    private Uri itself() {
        return Uri.fromParts("package", getPackageName(), null);
    }

    @SuppressLint("BatteryLife")                                // it isn't in the Play Store, and without this it can't do what it is for
    private void askForBattery() {
        open(new Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, itself()));
    }

    /** Without the uId Android 13 doesn't show "Allow restricted settings" on that page. */
    private void appInfo() {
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

    private void turn() {
        LooterService s = LooterService.on;
        if (s != null) s.turn(LooterService.away);
        show();
    }

    private void openRoblox() {
        if (LooterService.on == null) say("It isn't running, so there is no bar in the game. See the top of this page.");
        else if (LooterService.away) say("It is turned off, so there is no bar in the game. Turn on is at the top of this page.");
        Intent i = App.roblox();
        if (i != null) open(i);
        else say("Roblox isn't installed on this phone.");
    }

    private void report() {
        if (SENDING.contentEquals(sent.getText())) return;
        sent.setText(SENDING);
        if (!Brain.ready) plain(Brain.broken == null ? "it is still loading" : Brain.broken);
        else Brain.askAside(ok -> {
            if (ok == null) plain("a mistake while putting it together");        // the log says which, and that one has to arrive all the more
            else sent("True".equals(ok));
        }, "report", "sent by hand");
    }

    /** One without Python, so only with the log. */
    private void plain(String why) {
        new Thread(() -> {
            boolean ok = Sender.send("sent by hand: " + why, App.about(), Notes.end(Sender.MOST) + App.now());
            main.post(() -> sent(ok));
        }).start();
    }

    private void sent(boolean ok) {
        sent.setText(ok ? "Sent. Thank you!" : "It couldn't be sent. Is the phone online?");
    }

    private void share() {
        open(Intent.createChooser(new Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, App.about() + "\n\n" + Notes.end(60_000) + App.now()), null));
    }

    // ---- how it looks
    private int dp(int n) {
        return Math.round(n * getResources().getDisplayMetrics().density);
    }

    private <V extends View> V add(LinearLayout to, V what, int above) {
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        p.topMargin = dp(above);
        to.addView(what, p);
        return what;
    }

    private void head(LinearLayout to, String text) {
        add(to, text(text, 19, TEXT, true), 32);
    }

    private TextView text(String text, int size, int colour, boolean bold) {
        TextView t = new TextView(this);
        t.setText(text);
        t.setTextSize(size);
        t.setTextColor(colour);
        t.setLineSpacing(0, 1.15f);
        if (bold) t.setTypeface(Typeface.DEFAULT_BOLD);
        return t;
    }

    private TextView button(String text, boolean strong, Runnable press) {
        TextView b = text(text, 16, strong ? 0xFFFFFFFF : TEXT, true);
        b.setGravity(Gravity.CENTER);
        b.setMinHeight(dp(48));
        b.setPadding(dp(8), dp(8), dp(8), dp(8));
        b.setBackground(plate(strong ? BLUE : RAISED));
        b.setOnClickListener(v -> press.run());
        return b;
    }

    private LinearLayout row(LinearLayout to) {
        return add(to, new LinearLayout(this), 8);
    }

    /** A button in a row, as wide as the others there. */
    private TextView cell(LinearLayout row, String text, Runnable press) {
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

    private GradientDrawable plate(int colour) {
        GradientDrawable d = new GradientDrawable();
        d.setColor(colour);
        d.setCornerRadius(dp(10));
        return d;
    }
}
