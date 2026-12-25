package fntd.looter;

import android.graphics.Rect;
import android.graphics.Region;

import java.util.Collections;
import java.util.List;

/** What is on the screen at one moment: the game's window if that is in front, and what lies on top of it. */
final class Screen {
    static final Screen OTHER = new Screen(-1, new Rect(), false, Collections.emptyList(), null);

    final int game;                             // the number of its window, or -1
    final Rect at;                              // where it is
    final boolean typing;                       // the keyboard is there
    final List<Region> above;                   // where a tap would go somewhere else. This app's own bar isn't one of them
    final String over;                          // where something of other apps can be seen: left, top, right, bottom of each. Null if nobody can tell

    Screen(int game, Rect at, boolean typing, List<Region> above, String over) {
        this.game = game;
        this.at = at;
        this.typing = typing;
        this.above = above;
        this.over = over;
    }

    boolean there() {
        return game >= 0;
    }

    boolean covered(int x, int y) {
        for (Region r : above) if (r.contains(x, y)) return true;
        return !at.contains(x, y);
    }
}
