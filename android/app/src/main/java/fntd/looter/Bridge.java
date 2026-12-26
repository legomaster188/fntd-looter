package fntd.looter;

import android.os.SystemClock;

/** What looter/android.py needs from the phone. Python finds these methods by their names, and calls them from its own thread. */
public final class Bridge {
    /** The game as it is now. Android gives three pictures a second at most, so this can take a moment. Null while something else is in front. */
    public Shot picture() {
        LooterService s = LooterService.on;
        return s == null ? null : s.eyes.picture();
    }

    /** Whether the game is in front, and nobody is typing. */
    public boolean front() {
        LooterService s = LooterService.on;
        Screen now = s == null ? Screen.OTHER : s.look();
        return now.there() && !now.typing;
    }

    /** Whether a tap there would go to something else than the game: to a message that has just popped up, for example. */
    public boolean covered(int x, int y) {
        LooterService s = LooterService.on;
        Screen now = s == null ? Screen.OTHER : s.look();
        return !now.there() || now.covered(x, y);
    }

    /** Where something of other apps lies on top of the game now, see Screen. Also null while the game isn't in front. */
    public String over() {
        LooterService s = LooterService.on;
        return s == null ? null : s.look().over;
    }

    /** How many milliseconds ago the player has touched the screen. */
    public long touched() {
        LooterService s = LooterService.on;
        return s == null ? 0 : SystemClock.uptimeMillis() - s.fingers.yours;
    }

    /** Taps there, and waits until that is over. False if it didn't go through. */
    public boolean tap(int x, int y, int ms) {
        LooterService s = LooterService.on;
        return s != null && s.fingers.tap(x, y, ms);
    }

    public boolean swipe(int x0, int y0, int x1, int y1, int ms) {
        LooterService s = LooterService.on;
        return s != null && s.fingers.swipe(x0, y0, x1, y1, ms);
    }

    /** Walks for so long, in the direction from the first place to the second. */
    public boolean walk(int x0, int y0, int x1, int y1, int ms) {
        LooterService s = LooterService.on;
        return s != null && s.fingers.walk(x0, y0, x1, y1, ms);
    }

    /** How many pixels a point of the screen has. */
    public float density() {
        LooterService s = LooterService.on;
        return s == null ? 1 : s.getResources().getDisplayMetrics().density;
    }

    /** What the bar says. */
    public void show(String text, boolean playing) {
        Brain.playing = playing;
        LooterService s = LooterService.on;
        if (s != null) s.bar.show(text, playing);
    }

    /** Whether the screen stays on. */
    public void awake(boolean on) {
        LooterService s = LooterService.on;
        if (s != null) s.bar.awake(on);
    }

    /** A line for the log. */
    public void note(String text) {
        Notes.add(text);
    }

    /** The end of the log, for a report, and how it is right now. */
    public String log() {
        return Notes.end(Sender.MOST) + App.now();
    }
}
