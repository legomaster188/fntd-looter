package fntd.looter;

import java.io.IOException;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.UUID;

/** Sends a report without Python: when that doesn't run on a phone, somebody has to get to know it. reports/worker.js takes it. */
final class Sender {
    static final int MOST = 100_000;                            // letters of the log, from its end
    static String to = "https://fntd-looter-reports.legomaster188.workers.dev/";            // as in looter/reports.py

    private Sender() {
    }

    /** What the receiver answers: 2.. when it has arrived, 429 when it has enough of them for now. 0 without an answer. That can take a while. */
    static int send(String what, String about, String log) {
        String edge = UUID.randomUUID().toString();
        String form = part(edge, "what", what) + part(edge, "about", about) + part(edge, "log\"; filename=\"log", log) + "--" + edge + "--\r\n";
        try {
            HttpURLConnection c = open(to);
            c.setRequestProperty("Content-Type", "multipart/form-data; boundary=" + edge);
            c.setDoOutput(true);
            try (OutputStream out = c.getOutputStream()) {
                out.write(form.getBytes(StandardCharsets.UTF_8));
            }
            int answer = c.getResponseCode();
            c.disconnect();
            if (answer / 100 != 2) Notes.add("the receiver said " + answer);
            return answer;
        } catch (IOException e) {
            Notes.add("no report: " + e);
            return 0;
        }
    }

    private static String part(String edge, String name, String text) {
        return "--" + edge + "\r\nContent-Disposition: form-data; name=\"" + name + "\"\r\n\r\n" + text + "\r\n";
    }

    /** Without saying which phone this is: Android would do that by itself. */
    static HttpURLConnection open(String url) throws IOException {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        c.setConnectTimeout(15_000);
        c.setReadTimeout(30_000);
        c.setRequestProperty("User-Agent", "fntd-looter");
        return c;
    }
}
