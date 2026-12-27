package fntd.looter;

import android.content.Intent;
import android.graphics.Typeface;
import android.os.Bundle;
import android.widget.LinearLayout;
import android.widget.Switch;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** What hardly anybody has to change, what to know, and the log. */
public class SettingsPage extends Page {
    private static final String[] SLOTS = {"1", "2", "3", "4", "5"}, LISTS = {"slots", "endless_slots"};       // a sixth slot is only there for some players

    private LinearLayout all, each, which;
    private Switch every;
    private TextView won, log;
    private boolean picks;                                      // you want to choose the slots yourself

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        top("Settings");
        all = add(page, column(), 8);
        add(all, text("Loading", 15, DIM, false), 8);

        head(page, "Good to know");
        tips(page);

        head(page, "Log");
        log = add(page, text("", 12, DIM, false), 8);
        log.setTypeface(Typeface.MONOSPACE);
        add(page, button("Share the log", false, () -> open(Intent.createChooser(new Intent(Intent.ACTION_SEND).setType("text/plain")
                .putExtra(Intent.EXTRA_TEXT, App.about() + "\n\n" + Notes.end(60_000) + App.now()), null))), 8);
    }

    @Override
    void show() {
        super.show();
        see(Brain.broken == null, all);
        log.setText(Notes.end(1200).trim());
    }

    @Override
    void build(JSONObject can) throws JSONException {
        all.removeAllViews();
        every = onOff(all, "All unit slots", this::every);
        each = add(all, column(), 0);
        choose(each, "Units on nights, by their slot", "slots", can.getJSONArray("slots"), 6);
        choose(each, "Units on Endless, by their slot", "endless_slots", can.getJSONArray("endless_slots"), 6);
        won = note(all, "");
        onOff(all, "Upgrade units", "upgrade");
        onOff(all, "1.5x speed", "speed");
        choose(all, "Preferred placement", "place", can.getJSONArray("place"), 2);
        note(all, "Where units stand on nights. Automatic: close to where the enemies come in on Easy, so nights go faster. On harder nights where they reach most of the path, and "
                + "closer once a night went well. Entrance: always close to where they come in, until the base gets hurt. Exit: close to where they go out.");
        onOff(all, "Reconnect", "reconnect");
        note(all, "When the connection is lost, it presses Reconnect in Roblox. That leads to the lobby, so it only plays on by itself if it walks to the elevator, too.");
        onOff(all, "Walk to the elevator", "elevator");
        note(all, "From where you come into the lobby it goes to an elevator by itself. Off: you walk into one yourself.");
        which = add(all, column(), 0);
        choose(which, "Which elevator", "lift", can.getJSONArray("lift"), 2);
        note(which, "Last played: the one you played in last, or else the one for nights.");

        head(all, "Endless");
        note(all, "Of the night you chose, only the game counts there.");
        choose(all, "Sell everything at wave", "endless_end", can.getJSONArray("endless_end"), 6);
        note(all, "Then the run ends, and the next one begins. The last present comes at wave 150.");
        onOff(all, "Vote Naughty on Christmas Endless", "naughty");
        note(all, "Off: it votes Nice, for 25% more Cookies from every boss. On: the waves are harder, but every boss can drop a present.");

        head(all, "Reports");
        onOff(all, "Problem reports", "reports");
        note(all, REPORTS);
    }

    @Override
    void changed() throws JSONException {
        every.setChecked(!picks && full("slots") && full("endless_slots"));
        see(!every.isChecked(), each);
        won.setText(now.optString("won"));
        see(won.getText().length() > 0, won);
        see(now.getBoolean("elevator"), which);
    }

    private boolean full(String name) throws JSONException {
        for (String one : SLOTS) if (!has(now.getJSONArray(name), one)) return false;
        return true;
    }

    private void every(boolean on) {
        picks = !on;
        try {
            boolean waits = false;
            for (String name : LISTS) {
                if (!on || full(name)) continue;
                JSONArray next = new JSONArray(), have = now.getJSONArray(name);
                for (String one : SLOTS) next.put(one);
                for (int i = 0; i < have.length(); i++) if (!has(next, have.get(i))) next.put(have.get(i));
                change(name, next);
                waits = true;
            }
            if (!waits) paint();
        } catch (JSONException e) {
            Notes.add("settings: " + e);
        }
    }
}
