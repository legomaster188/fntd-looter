package fntd.looter;

import android.annotation.SuppressLint;
import android.content.Intent;
import android.os.Bundle;
import android.os.PowerManager;
import android.provider.Settings;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONException;
import org.json.JSONObject;

import java.text.DateFormat;

/** The first page: what it plays, and how that goes. How to set it up only stands there as long as something of that is missing. */
public class MainActivity extends Page {
    private static final int STOPPED = 6;                       // after so many looks it isn't just starting any more
    private static final String SENDING = "Sending";

    private LinearLayout setUp, tips, asks, play;
    private TextView allowText, restrictedText, batteryText, guide, starts, how, sent, news, turned;
    private TextView allow, restricted, battery, get, turn;
    private int missing;                                       // so many looks in a row it was switched on in the phone's settings, but not running

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        add(page, text("FNTD Looter 2", 24, TEXT, true), 0);
        add(page, text("Plays nights and Endless of Five Nights TD Legacy by itself.", 15, DIM, false), 4);
        news = add(page, text("", 15, TEXT, false), 16);
        get = add(page, button("Update", true, () -> Updater.get(this)), 8);
        turned = add(page, text("", 15, TEXT, false), 16);
        how = add(page, text("", 15, TEXT, false), 8);
        turn = add(page, button("Turn off", false, this::turn), 8);
        setUp = add(page, column(), 0);
        howToSetItUp();

        head(page, "What it plays");
        play = add(page, column(), 0);
        add(play, text("Loading", 15, DIM, false), 8);
        add(page, button("Open Roblox", true, this::openRoblox), 20);
        starts = add(page, text("", 15, DIM, false), 8);
        add(page, button("Settings", false, () -> open(new Intent(this, SettingsPage.class))), 8);
        add(page, button("Send a report", false, this::report), 8);
        note(page, "It sends the log, your settings, the kind of phone and pictures of the game to the maker of this.");
        sent = add(page, text("", 15, DIM, false), 8);
        see(false, sent);
        add(page, text("Version " + App.version().versionName, 13, DIM, false), 16);
    }

    private void howToSetItUp() {
        head(setUp, "Set it up");
        allowText = add(setUp, text("", 15, DIM, false), 8);
        allow = add(setUp, button("Open Accessibility", true, () -> open(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))), 8);
        restrictedText = add(setUp, text("Is it grey there, or does your phone say \"Restricted setting\" or \"App was denied access\"? Android does that to "
                + "apps that aren't from the Play Store. Allow it once:\n"
                + "1. Tap FNTD Looter 2 there all the same, and close the message.\n"
                + "2. Open App info and choose Allow restricted settings. It is behind the three dots at the top, or at the bottom of that page, and only after step 1.\n"
                + "3. Go back to Accessibility and switch it on." + (MAKER.matches(OPPO) ? "\nIf the switch goes off again at once, install the app once more, with an "
                + "installer app like SAI, or by opening the downloaded file in the phone's own file manager." : ""), 15, DIM, false), 12);
        restricted = add(setUp, button("Open App info", false, this::appInfo), 8);
        batteryText = add(setUp, text("", 15, DIM, false), 16);
        battery = add(setUp, button("Let it run", true, this::askForBattery), 8);
        tips = add(setUp, column(), 8);
        tips(tips);
        add(tips, button("Got it", true, () -> {
            App.kept().edit().putBoolean("read", true).apply();
            left();
        }), 8);
        asks = add(setUp, column(), 8);
        add(asks, text("Report problems by itself? " + REPORTS, 15, DIM, false), 8);
        LinearLayout both = row(asks);
        cell(both, "Yes", () -> change("reports", true));
        cell(both, "No", () -> change("reports", false));
    }

    @Override
    protected void onResume() {
        super.onResume();
        Updater.on(this);
    }

    @Override
    protected void onPause() {
        super.onPause();
        Updater.on(null);
    }

    /** What is still to do before it can play. */
    private void left() {
        boolean on = LooterService.on != null, runs = getSystemService(PowerManager.class).isIgnoringBatteryOptimizations(getPackageName());
        boolean read = App.kept().getBoolean("read", false), ask = now != null && now.isNull("reports");
        see(!on, allow);
        see(!on && missing < STOPPED, restrictedText, restricted);
        see(!runs, battery);
        see(!read, tips);
        see(ask, asks);
        see(!on || !runs || !read || ask, setUp);
        see(on, turned, turn);
        see(on || Brain.broken != null, how);
        batteryText.setText(runs ? "\u2713 It may run without battery limits." : "Let it run without battery limits. Otherwise the phone can stop it in the middle of a night.");
    }

    @Override
    void show() {
        super.show();
        boolean on = LooterService.on != null;
        missing = on || !switchedOn() ? 0 : missing + 1;
        long off = App.kept().getLong("off", 0);
        if (missing == STOPPED) Notes.add("it is switched on in the phone's settings, but it isn't running");
        allowText.setText(on ? "\u2713 It is switched on under Accessibility."
                : missing >= STOPPED ? "It is switched on under Accessibility, but your phone has closed it. Switch it off there and on again. If that doesn't help, restart your phone."
                : (off == 0 ? "" : "It was switched off at " + DateFormat.getTimeInstance(DateFormat.SHORT).format(off) + ". If that wasn't you, your phone did "
                + "it by itself. " + (MAKER.matches(OPPO) ? "Open Phone Manager, then Viruses & risks, then Block suspicious app activities, and put it on the allowlist there. " : "")
                + "Please press Send a report, below.\n\n") + "Switch it on under Accessibility, so that it can see the game and tap for you. It only does that while Roblox is in front. "
                + "\"FNTD Looter 2\" is often one page further there, in Installed apps or Downloaded apps.");
        turned.setText(LooterService.away ? "It is turned off: no bar comes up in Roblox, and it does nothing." : "It is turned on: its bar comes up when you open Roblox.");
        turn.setText(LooterService.away ? "Turn on" : "Turn off");
        turn.setBackground(plate(LooterService.away ? BLUE : RAISED));
        news.setText(Updater.says());
        see(news.getText().length() > 0, news);
        see(Updater.canGet(), get);
        see(Brain.broken == null, play);
        left();
        if (Brain.broken != null) how.setText("This phone can't run it yet: " + Brain.broken + "\n\nPlease press Send a report, so that this can be fixed.");
        else if (Brain.ready) Brain.ask(this::state, "state");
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
                    + " since the app was opened." + (s.optInt("runs") == 0 ? "" : "\nEndless runs: " + s.optInt("runs") + ", the best until wave " + s.optInt("best_wave") + ".")
                    + (s.optString("todo").isEmpty() ? "" : "\n\n" + s.optString("todo")) + (now != null && now.isNull("reports") ? "\n\nPlease say yes or no to problem reports, below." : ""));
        } catch (JSONException e) {
            Notes.add("state: " + e);
        }
    }

    @Override
    void build(JSONObject can) throws JSONException {
        play.removeAllViews();
        choose(play, "Game", "game", can.getJSONArray("game"), 6);
        choose(play, "Night", "night", can.getJSONArray("night"), 6);
        choose(play, "Difficulty", "level", can.getJSONArray("level"), 3);
        guide = note(play, "");
        note(play, "For Christmas 1-1 choose Game 1 and Night 1, and so on.");
    }

    @Override
    void changed() throws JSONException {
        guide.setText(now.optString("guide"));
        starts.setText("Press START on the small bar at the right edge of the game" + (now.getBoolean("elevator") ? ". From where you come into the lobby it goes to an elevator by "
                + "itself. From anywhere else you walk into one." : ", then walk into an elevator. It does the rest."));
        left();
    }

    // ---- what the buttons do
    @SuppressLint("BatteryLife")                                // it isn't in the Play Store, and without this it can't do what it is for
    private void askForBattery() {
        open(new Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, itself()));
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
        see(true, sent);
        if (!Brain.ready) plain(Brain.broken == null ? "it is still loading" : Brain.broken);
        else Brain.askAside(ok -> {
            if (ok == null) plain("a mistake while putting it together");        // the log says which, and that one has to arrive all the more
            else sent("True".equals(ok), "too many".equals(ok));
        }, "report", "sent by hand");
    }

    /** One without Python, so only with the log. */
    private void plain(String why) {
        new Thread(() -> {
            int answer = Sender.send("sent by hand: " + why, App.about(), Notes.end(Sender.MOST) + App.now());
            main.post(() -> sent(answer / 100 == 2, answer == 429));
        }).start();
    }

    private void sent(boolean ok, boolean many) {
        sent.setText(ok ? "Sent. Thank you!" : many ? "Too many at once. Try it again in a minute." : "It couldn't be sent. Is the phone online?");
    }
}
