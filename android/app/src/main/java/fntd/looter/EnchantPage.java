package fntd.looter;

import android.os.Bundle;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONException;
import org.json.JSONObject;

/** What it rolls for on the game's Enchant page. */
public class EnchantPage extends Page {
    private LinearLayout all;
    private TextView takes;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        top("Auto enchant");
        add(page, text("Open the Enchant page in the game and choose a unit there. Then press START on the bar, or STOP and START if it is started already: it presses "
                + "ENCHANT until that unit has one of the enchants you choose here, or a rarer one. It only spends Souls that you have, and never buys any. "
                + "For this the game has to be in English: it reads there what your unit has.", 15, DIM, false), 16);
        all = add(page, column(), 0);
        add(all, text("Loading", 15, DIM, false), 16);
    }

    @Override
    void show() {
        super.show();
        see(Brain.broken == null, all);
    }

    @Override
    void build(JSONObject can) throws JSONException {
        all.removeAllViews();
        choose(all, "The enchants you want", "enchants", can.getJSONArray("enchants"), 3);
        takes = note(all, "");
        choose(all, "Souls it may spend each time", "enchant_souls", can.getJSONArray("enchant_souls"), 6);
    }

    @Override
    void changed() {
        takes.setText(now.optString("takes"));
    }
}
