package fntd.looter;

/** A picture of the game, for looter/android.py. */
public final class Shot {
    public final byte[] pixels;                 // red, green, blue and a fourth one for each of them. The next picture uses the same place
    public final int wide, high, row;           // row: how many bytes a line has
    public final int left, top;                 // where the game begins on the screen
    public final int age;                       // how many milliseconds ago it was taken
    public final String over;                   // where something of other apps was on top of the game, see Screen

    Shot(byte[] pixels, int wide, int high, int row, int left, int top, int age, String over) {
        this.pixels = pixels;
        this.wide = wide;
        this.high = high;
        this.row = row;
        this.left = left;
        this.top = top;
        this.age = age;
        this.over = over;
    }
}
