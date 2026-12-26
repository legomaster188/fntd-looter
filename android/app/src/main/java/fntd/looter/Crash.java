package fntd.looter;

import android.annotation.TargetApi;
import android.app.ApplicationExitInfo;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/** Where the app was when Android closed it. A crash in OpenCV or Python never comes by App's own handler, but Android keeps a trace of it: the signal, and
 *  the functions it was in. The numbers here are those of system/core/debuggerd/proto/tombstone.proto. */
final class Crash {
    private static final int LINES = 30, MOST = 4000;

    /** That in a few lines, or "" if Android has kept nothing. */
    @TargetApi(30)
    static String of(ApplicationExitInfo end) {
        try (InputStream in = end.getTraceInputStream()) {
            if (in == null) return "";
            byte[] all = read(in);
            String text = end.getReason() == ApplicationExitInfo.REASON_CRASH_NATIVE ? stone(all) : threads(new String(all, StandardCharsets.UTF_8));
            return text.trim().isEmpty() ? "" : "\n" + text.substring(0, Math.min(MOST, text.length()));
        } catch (IOException | RuntimeException | OutOfMemoryError e) {
            return "\nits trace can't be read: " + e;
        }
    }

    private static byte[] read(InputStream in) throws IOException {
        ByteArrayOutputStream all = new ByteArrayOutputStream();
        byte[] some = new byte[1 << 16];
        for (int n = in.read(some); n >= 0; n = in.read(some)) all.write(some, 0, n);
        return all.toByteArray();
    }

    /** When it didn't answer, that is a text with every thread. What the first one did is why. */
    private static String threads(String text) {
        return text.substring(Math.max(0, text.indexOf("\"main\" prio=")));
    }

    static String stone(byte[] all) {
        StringBuilder out = new StringBuilder();
        for (Object signal : in(all, 10)) out.append(text(signal, 2)).append(' ').append(text(signal, 4)).append(' ');
        out.append(text(all, 14));
        for (Object cause : in(all, 15)) out.append(' ').append(text(cause, 1));
        for (Object one : in(all, 16)) {
            if (!number(one, 1).equals(number(all, 6))) continue;               // only the thread that has crashed
            for (Object thread : in(one, 2)) {
                out.append(", in ").append(text(thread, 2));
                List<Object> frames = in(thread, 4);
                for (Object f : frames.subList(0, Math.min(LINES, frames.size()))) {
                    String file = text(f, 6);
                    out.append("\n  ").append(file.substring(file.lastIndexOf('/') + 1)).append(' ').append(Long.toHexString(number(f, 1))).append(' ').append(text(f, 4));
                }
            }
        }
        return out.toString();
    }

    /** All that a message has under that number: byte[] or Long. */
    private static List<Object> in(Object message, int wanted) {
        List<Object> found = new ArrayList<>();
        byte[] b = (byte[]) message;
        for (int[] at = {0}; at[0] < b.length; ) {
            long key = varint(b, at);
            Object value = null;
            switch ((int) (key & 7)) {
                case 0: value = varint(b, at); break;
                case 1: at[0] += 8; break;
                case 5: at[0] += 4; break;
                default: int many = (int) varint(b, at); value = Arrays.copyOfRange(b, at[0], at[0] += many);
            }
            if (key >>> 3 == wanted && value != null) found.add(value);
        }
        return found;
    }

    private static long varint(byte[] b, int[] at) {
        long all = 0;
        for (int shift = 0; ; shift += 7) {
            byte next = b[at[0]++];
            all |= (long) (next & 127) << shift;
            if (next >= 0) return all;
        }
    }

    private static String text(Object message, int wanted) {
        List<Object> found = in(message, wanted);
        return found.isEmpty() ? "" : new String((byte[]) found.get(0), StandardCharsets.UTF_8);
    }

    private static Long number(Object message, int wanted) {
        List<Object> found = in(message, wanted);
        return found.isEmpty() ? 0L : (Long) found.get(0);
    }
}
