package fntd.looter;

import android.util.Log;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.RandomAccessFile;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

/** The log: what the macro says and whatever goes wrong, in a file that stays when the app is closed. */
final class Notes {
    private static final int MOST = 1_000_000;                  // so many bytes. Then only the newer half stays
    private static File file;

    private Notes() {
    }

    static synchronized void open(File folder) {
        file = new File(folder, "log.txt");
    }

    static synchronized void add(String text) {
        Log.i("looter", text);
        String line = new SimpleDateFormat("MM-dd HH:mm:ss", Locale.ROOT).format(new Date()) + "  " + text.trim() + "\n";
        try {
            if (file.length() > MOST) write(end(MOST / 2), false);
            write(line, true);
        } catch (IOException e) {                               // the phone is full. The game goes on all the same
            Log.w("looter", e);
        }
    }

    private static void write(String text, boolean more) throws IOException {
        try (FileOutputStream out = new FileOutputStream(file, more)) {
            out.write(text.getBytes(StandardCharsets.UTF_8));
        }
    }

    /** The end of it, about so many letters. It begins with a whole line. */
    static synchronized String end(int many) {
        try (RandomAccessFile in = new RandomAccessFile(file, "r")) {
            long from = Math.max(0, in.length() - many);
            byte[] bytes = new byte[(int) (in.length() - from)];
            in.seek(from);
            in.readFully(bytes);
            String text = new String(bytes, StandardCharsets.UTF_8);
            return from == 0 ? text : text.substring(text.indexOf('\n') + 1);
        } catch (IOException e) {
            return "";
        }
    }
}
