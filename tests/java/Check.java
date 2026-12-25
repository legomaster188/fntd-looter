package fntd.looter;

import android.app.ApplicationExitInfo;
import android.content.Intent;
import android.content.pm.PackageInstaller;
import android.graphics.ColorSpace;
import android.graphics.Rect;
import android.os.Looper;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.widget.TextView;

import com.chaquo.python.Python;
import com.sun.net.httpserver.HttpServer;

import org.json.JSONObject;
import org.json.JSONTokener;

import java.io.File;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.security.MessageDigest;
import java.util.Arrays;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.CountDownLatch;

import sim.Phone;

/** The app's own code on a pretend phone (android.txt). One check a run, because the app is only there once. test_phone_java.py runs them. */
public final class Check {
    static final String GAME = "com.roblox.client", OTHER = "com.discord";
    static final List<String> asked = new CopyOnWriteArrayList<>();             // what Java asked of Python
    static final CountDownLatch loaded = new CountDownLatch(1);
    static JSONObject settings;
    static Bridge bridge;
    static MainActivity page;

    public static void main(String[] a) throws Exception {
        Phone.files = new File(a[1]);
        settings = new JSONObject(Files.readString(new File(a[1], "settings.json").toPath()));
        Python.module = Check::python;
        Sender.to = Updater.from = "http://127.0.0.1:9/";                       // nothing here goes out
        try {
            Check.class.getDeclaredMethod(a[0]).invoke(null);
            must(Phone.crash == null, "the app crashed: " + Phone.crash);
            System.out.println("ok");
        } catch (java.lang.reflect.InvocationTargetException e) {
            e.getCause().printStackTrace(System.out);
            System.out.println("asked: " + asked + "\ndid: " + Phone.did + "\nopened: " + Phone.opened.stream().map(i -> i.action).toList() + "\nlog:\n" + log());
        }
        System.exit(0);
    }

    /** In place of looter/phone.py. */
    static Object python(String what, Object[] with) throws Exception {
        if (what.equals("begin")) {
            bridge = (Bridge) with[0];
            if (Boolean.getBoolean("slow")) loaded.await();
            return null;
        }
        asked.add(what + " " + Arrays.toString(with));
        switch (what) {
            case "play" -> bridge.show((Boolean) with[0] ? "Wave 1 of 15" : "", (Boolean) with[0]);
            case "state" -> {
                return "{\"running\": false, \"text\": \"\", \"wins\": 3, \"losses\": 1, \"night\": \"Game 1, Night 1 on Easy\"}";
            }
            case "change" -> settings.put((String) with[0], new JSONTokener((String) with[1]).nextValue());
            case "report" -> {
                return true;
            }
            default -> {
            }
        }
        return what.equals("play") ? with[0] : settings.toString();
    }

    // ---- what a player does
    static void main(Runnable r) {
        Looper.getMainLooper().run(r);
        must(Phone.crash == null, "the app crashed: " + Phone.crash);
    }

    static void open() {
        main(() -> new App().onCreate());
    }

    static void on() {
        main(() -> new LooterService().connect());
    }

    static void page() {
        page = new MainActivity();
        main(page::open);
    }

    /** All of it, until it can play. */
    static void ready() {
        open();
        on();
        until("Python is there", () -> Brain.ready);
        Phone.front(GAME);
        until("the bar is there", () -> bar() != null && bar().width() > 10);
        Phone.sleep(1300);
    }

    interface Is {
        boolean so() throws Exception;
    }

    static void must(boolean ok, String otherwise) {
        if (!ok) throw new AssertionError(otherwise);
    }

    static void until(String what, Is is) {
        long end = System.nanoTime() + 20_000_000_000L;                         // the PC may be busy
        try {
            while (!is.so()) {
                must(Phone.crash == null, "the app crashed: " + Phone.crash);
                must(System.nanoTime() < end, "never came: " + what);
                Phone.sleep(5);
            }
        } catch (RuntimeException e) {
            throw e;
        } catch (Exception e) {
            throw new RuntimeException(e);
        }
    }

    static String log() {
        return Notes.end(100_000);
    }

    static Phone.Window window() {
        for (Phone.Window w : Phone.windows) if (Bar.NAME.equals(w.title)) return w;
        return null;
    }

    static Rect bar() {
        return window() == null ? null : window().place();
    }

    /** The text with these words in it that can be seen there, or null. */
    static TextView see(View in, String words) {
        if (in.getVisibility() != View.VISIBLE) return null;
        if (in instanceof TextView t && t.text.toString().contains(words)) return t;
        if (in instanceof ViewGroup g) for (View v : g.kids) if (see(v, words) != null) return see(v, words);
        return null;
    }

    /** The button that says exactly that, or null. */
    static TextView button(View in, String text) {
        if (in.getVisibility() != View.VISIBLE) return null;
        if (in instanceof TextView t && t.text.toString().equals(text)) return t;
        if (in instanceof ViewGroup g) for (View v : g.kids) if (button(v, text) != null) return button(v, text);
        return null;
    }

    static void press(String button) {
        TextView t = button(page.root, button);
        must(t != null, "there is no " + button + " on the page");
        main(t::performClick);
    }

    static void bar(String button) {
        until("the bar", () -> bar().width() > 10);
        TextView t = button(window().root, button);
        must(t != null, "there is no " + button + " on the bar");
        Phone.finger(bar().left + 20, bar().top + t.top + t.high / 2f);
    }

    // ---- the bar
    static void theBar() {
        open();
        on();
        Phone.front(OTHER);
        until("only a dot while something else is in front", () -> bar().width() <= 1 && bar().height() <= 1);
        Phone.front(GAME);
        until("the bar", () -> bar().width() > 10);
        must(see(window().root, "Loading") != null, "it says that Python is loading");
        bar("START");
        Phone.sleep(100);
        must(asked.isEmpty(), "nothing can be started yet, but " + asked);
        loaded.countDown();
        until("ready", () -> see(window().root, "Loading") == null);
        Rect at = bar();
        must(at.right == Phone.wide && at.width() <= 0.105 * Phone.wide && at.top >= 0.12 * Phone.high && at.bottom <= 0.74 * Phone.high, "its place: " + at.left + " " + at.top + " " + at.right + " " + at.bottom);
        bar("START");
        until("it plays", () -> asked.contains("play [true]") && see(window().root, "STOP") != null && see(window().root, "Wave 1 of 15") != null);
        must(!Fingers.stopped && App.kept().getBoolean("playing", false), "it may tap now");
        bridge.awake(true);
        until("the screen stays on", () -> (window().now.flags & WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON) != 0);
        bar("STOP");
        until("STOP", () -> Fingers.stopped);
        until("it has stopped", () -> asked.contains("play [false]") && see(window().root, "START") != null);
        bridge.show("Waits: something is in front", true);                    // as many lines as there can be
        Phone.sleep(200);
        must(bar().bottom <= 0.74 * Phone.high, "it covers the jump button: " + bar().bottom);
        Phone.front(OTHER);
        until("a dot again", () -> bar().width() <= 1);
        must((window().now.flags & (WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON | WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE)) == WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE,
                "the screen may go off, and nothing gets in the way");
    }

    static void dragging() {
        ready();
        int top = bar().top;
        Phone.drag(bar().left + 20, bar().top + 80, bar().left + 25, bar().top + 280);               // by its button
        until("it has moved", () -> Math.abs(bar().top - top - 200) <= 3);
        must(asked.isEmpty(), "that was no press: " + asked);
        Phone.drag(bar().left + 20, bar().top + 20, bar().left + 20, 1070);
        until("it is at the bottom", () -> bar().bottom > 0.7 * Phone.high);
        must(bar().bottom <= 0.74 * Phone.high, "and no further: " + bar().bottom);
        must(App.kept().getFloat("bar", 0) == 1, "it stays there");
        Phone.finger(bar().left + 20, bar().top + 10);
        Phone.sleep(100);
        must(asked.isEmpty(), "the three dots are no button: " + asked);
        bar("START");
        until("it plays", () -> asked.contains("play [true]"));
    }

    private static float[] on(String button) {
        TextView t = button(window().root, button);
        return new float[] {bar().left + 20, bar().top + t.top + t.high / 2f};
    }

    private static void plays() {
        ready();
        bar("START");
        until("it plays", () -> !Fingers.stopped && button(window().root, "STOP") != null && see(window().root, "Wave 1 of 15") != null);
        Phone.sleep(100);
    }

    /** Up to Android 14 every tap of the app takes away a finger that is on the screen. */
    static void stopWhileItTaps() {
        plays();
        Phone.older = true;
        Phone.press(on("STOP")[0], on("STOP")[1]);
        bridge.tap(500, 600, 60);
        Phone.lift();
        Phone.sleep(300);
        must(Fingers.stopped, "STOP was pressed, and it goes on playing");
    }

    static void movingItWhileItTaps() {
        plays();
        Phone.older = true;
        int top = bar().top;
        float x = bar().left + 20, y = bar().top + 10;
        Phone.press(x, y);
        Phone.slide(x, y + 60);
        bridge.tap(500, 600, 60);
        Phone.slide(x, y + 200);
        Phone.lift();
        Phone.sleep(200);
        must(Math.abs(bar().top - top - 200) <= 3, "it was pulled down by 200, but went " + (bar().top - top));
        must(App.kept().getFloat("bar", 0.1f) > 0.2f, "it stays there: " + App.kept().getFloat("bar", 0.1f));
        must(bridge.tap(500, 600, 60), "and then it goes on");
    }

    /** The phone itself can take a finger away as well: that is no press, and it isn't on the bar any more. */
    static void takenAway() {
        ready();
        Phone.press(on("START")[0], on("START")[1]);
        Phone.cancel();
        Phone.sleep(300);
        must(Fingers.stopped && !asked.contains("play [true]"), "nobody has pressed START");
        bar("START");
        until("it plays", () -> !Fingers.stopped);
        Phone.sleep(100);
        must(bridge.tap(500, 600, 60), "and it can tap");
    }

    /** The game goes away under the finger, and nobody says when that one leaves the screen. */
    static void leftWithAFingerOnIt() {
        plays();
        Phone.press(on("STOP")[0], on("STOP")[1]);
        must(!bridge.tap(500, 600, 60), "not while the finger is there");
        Phone.front(OTHER);
        until("the bar is gone", () -> button(window().root, "STOP") == null);
        Phone.front(GAME);
        until("it is back", () -> button(window().root, "STOP") != null);
        until("and it taps", () -> bridge.tap(500, 600, 60));
    }

    /** One thumb walks, the other one presses START. */
    static void startWhileYouWalk() {
        ready();
        Phone.second(on("START")[0], on("START")[1]);
        Phone.sleep(300);
        must(!Fingers.stopped && asked.contains("play [true]"), "START was pressed, and nothing came of it: " + Phone.did);
    }

    static void smallScreen() {
        Phone.wide = 1280;
        Phone.high = 720;
        Phone.density = 2;
        ready();
        bridge.show("Walk into an elevator, and more", true);
        Phone.sleep(200);
        Rect at = bar();
        must(at.right == 1280 && at.left >= 0.89 * 1280 && at.top >= 0.12 * 720 && at.bottom <= 0.74 * 720, "its place: " + at.left + " " + at.top + " " + at.bottom);
    }

    static void turned() {
        ready();
        Phone.wide = 1080;
        Phone.high = 2340;
        main(() -> Phone.service.onConfigurationChanged(null));
        until("at the edge again", () -> bar().right == 1080);
    }

    // ---- pictures
    /** Roblox's chat was left open, and it has tapped on the line for typing there. */
    static void aKeyboardThatNobodyUses() {
        LooterService.back = 2000;
        ready();
        Brain.play(true);
        until("it plays", () -> !Fingers.stopped);
        Phone.finger(500, 600);
        Phone.above(2, "com.samsung.android.honeyboard", 90, 500, 2200, 1080);
        for (int i = 0; i < 5; i++) {
            Phone.sleep(1000);
            Phone.finger(500 + i, 900);
        }
        must(!bridge.front() && !Phone.did.contains("global action 1"), "you are typing: " + Phone.did);
        until("it closes the keyboard", () -> Phone.did.contains("global action 1"));
        until("it can go on", bridge::front);
        Phone.sleep(3000);
        must(Phone.did.stream().filter(d -> d.equals("global action 1")).count() == 1, "in the game that would open its menu: " + Phone.did);
    }

    static boolean staysOn() {
        return (window().now.flags & WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON) != 0;
    }

    /** An alert, or the box of an app that has crashed, and nobody is there. */
    static void comesByItself() {
        LooterService.back = 1000;
        ready();
        Brain.play(true);
        bridge.awake(true);
        until("it plays, and the screen stays on", () -> !Fingers.stopped && staysOn());
        Phone.sleep(3500);
        Phone.front(OTHER);
        until("the log says it", () -> log().contains("something else has come to the front by itself: another app, kind 1, "));
        must(!log().contains(OTHER), "which app that is is nobody's business");
        Phone.sleep(300);
        must(staysOn() && Phone.opened.isEmpty(), "the phone doesn't lock itself in the meantime");
        until("it opens the game again", () -> Phone.opened.stream().anyMatch(i -> i.action.equals("open " + GAME)));
        Phone.sleep(12_000);
        must(Phone.opened.size() == 10 && !staysOn(), "it gives up after ten times: " + Phone.opened.size());
        Phone.front(GAME);
        until("it goes on", bridge::front);
    }

    static void anAlert() {
        LooterService.back = 1000;
        ready();
        Brain.play(true);
        bridge.awake(true);
        until("it plays, and the screen stays on", () -> !Fingers.stopped && staysOn());
        Phone.sleep(3500);
        Phone.front("com.google.android.cellbroadcastreceiver");
        until("the log says it", () -> log().contains("by itself: com.google.android.cellbroadcastreceiver, kind 1, "));
        Phone.sleep(5000);
        must(Phone.opened.isEmpty() && staysOn(), "whoever comes sees it");
        Phone.front(GAME);
        until("it goes on", bridge::front);
    }

    static void youHaveOpenedIt() {
        LooterService.back = 2000;
        ready();
        Brain.play(true);
        bridge.awake(true);
        until("it plays, and the screen stays on", () -> !Fingers.stopped && staysOn());
        Phone.sleep(3500);
        Phone.finger(1100, 1075);
        Phone.sleep(300);
        Phone.front(OTHER);
        until("it knows", () -> log().contains("something else is in front"));
        Phone.sleep(5000);
        must(Phone.opened.isEmpty() && !staysOn(), "you are doing something else, so it leaves you alone");
    }

    static void theScreenWasLocked() {
        LooterService.back = 2000;
        ready();
        Brain.play(true);
        Phone.sleep(3500);
        Phone.locked = true;
        Phone.front("com.android.systemui");
        Phone.sleep(5000);
        must(Phone.opened.isEmpty(), "nothing is opened on a locked phone");
    }

    /** On Android 12 the list of windows is kept until the next event, also when it was old by the time it came. */
    static void oldListComing() {
        ready();
        Phone.front(OTHER);
        until("only a dot is left", () -> bar().width() <= 10);
        Phone.sleep(300);
        android.accessibilityservice.AccessibilityService.between = () -> {      // the phone has answered: the other app is in front
            Phone.front(GAME);                                                  // now you come back to the game
            Phone.sleep(30);
        };
        android.accessibilityservice.AccessibilityService.clearCache12();
        new Thread(() -> bridge.front(), "python").start();
        Phone.sleep(3000);
        must(bridge.front() && bar().width() > 10, "the game is in front, and there is no bar");
    }

    static void oldListLeaving() {
        ready();
        android.accessibilityservice.AccessibilityService.between = () -> {      // the phone has answered: the game is in front
            Phone.front(OTHER);
            Phone.sleep(30);
        };
        android.accessibilityservice.AccessibilityService.clearCache12();
        new Thread(() -> bridge.front(), "python").start();
        Phone.sleep(3000);
        must(!bridge.front(), "something else is in front, and it takes that for the game");
    }

    static void pictures() {
        open();
        on();
        until("Python is there", () -> Brain.ready);
        must(bridge.picture() == null && !bridge.front() && bridge.over() == null, "nothing of the home screen");
        Phone.front(GAME);
        until("in front", bridge::front);
        must(bridge.picture() == null, "the app before it can still be seen");
        Phone.sleep(1400);
        Phone.scene = 1;
        long late = Long.MAX_VALUE, apart = Long.MAX_VALUE;                      // in the best case: the PC may be busy in between, but not each time
        for (int i = 0; i < 4; i++) {
            Shot s = bridge.picture();
            int n = Phone.pictures.size();
            long real = Phone.now() - Phone.pictures.get(n - 1);
            must(s != null && s.wide == 2340 && s.high == 1080 && s.row == 4 * 2340 && s.left == 0 && s.top == 0 && "".equals(s.over), "picture " + i);
            must(s.age >= 20 && s.age <= real, "its age: " + s.age + ", but really " + real);
            late = Math.min(late, real - s.age);
            if (i > 0) apart = Math.min(apart, Phone.pictures.get(n - 1) - Phone.pictures.get(n - 2));
            int at = 700 * s.row + 4 * 1500;
            must((s.pixels[at] & 255) == (1500 & 255) && (s.pixels[at + 2] & 255) == (700 & 255) && s.pixels[at + 3] == 1, "its pixels");
        }
        must(late < 100 && apart >= 333 && apart < 450, "three a second, and their right age, but " + apart + " and " + late);
        int asks = android.view.accessibility.AccessibilityWindowInfo.asked.get();
        for (int i = 0; i < 50; i++) bridge.front();
        must(android.view.accessibility.AccessibilityWindowInfo.asked.get() == asks, "it asks Roblox again and again what it is");
        must(log().contains("pictures: 2340 x 1080, SRGB"), "the log says what they are like");
        Phone.front(OTHER);
        must(bridge.picture() == null && !bridge.front() && bridge.covered(100, 100), "nothing of another app");
    }

    static void somethingOnTop() {
        ready();
        must("".equals(bridge.over()) && !bridge.covered(1000, 500) && !bridge.covered(bar().left + 5, bar().top + 5), "its own bar doesn't count");
        Phone.Window message = Phone.above(3, "com.android.systemui", 600, 0, 1700, 200);
        must(bridge.front() && bridge.covered(700, 100) && !bridge.covered(700, 300) && !bridge.covered(500, 100), "a message at the top");
        must("600 0 1700 200".equals(bridge.over()) && "600 0 1700 200".equals(bridge.picture().over), "where it is: " + bridge.over());
        Phone.gone(message);
        must("".equals(bridge.picture().over), "it is gone");
        Phone.above(3, "com.samsung.android.app.cocktailbarservice", 2310, 300, 2340, 640);
        must("".equals(bridge.over()) && "".equals(bridge.picture().over) && bridge.covered(2320, 400), "nobody can read anything on a handle at the edge, but a tap there isn't for the game");
        Phone.Window chat = Phone.above(1, "com.example.chat", 100, 500, 250, 650);
        must("100 500 250 650".equals(bridge.over()), "the head of a chat");
        chat.touches = new Rect(80, 520, 250, 700);
        must("80 500 250 700".equals(bridge.over()) && bridge.covered(90, 690) && !bridge.covered(110, 510), "it can be seen where it can't be touched, and the other way round: " + bridge.over());
        must(log().contains("on top of the game: com.android.systemui, kind 3, [600,0][1700,200]") && log().contains("on top of the game: another app, kind 1, [100,500][250,650]")
                && log().split("on top of the game", -1).length == 4 && !log().contains("example"), "the log says it once for each");
        Phone.above(3, "com.example.dark", 0, 0, 2340, 1080).touches = new Rect(0, 0, 2340, 300);
        must(bridge.front() && bridge.over() == null && bridge.picture().over == null, "nobody knows where something can be seen in a window as large as the screen");
        Phone.above(2, "keyboard", 0, 500, 2340, 1080);
        must(!bridge.front() && bridge.over() == null, "somebody is typing");
    }

    /** Something comes up while the picture is taken. */
    static void somethingComes() {
        ready();
        must("".equals(bridge.picture().over), "nothing there");
        new Thread(() -> {
            Phone.sleep(345);
            Phone.above(3, "com.android.systemui", 600, 0, 1700, 200);
        }).start();
        int unsure = 0;
        for (int i = 0; i < 3; i++) if (bridge.picture().over == null) unsure++;
        must(unsure <= 1 && "600 0 1700 200".equals(bridge.picture().over), "only the one in the middle of it isn't sure, " + unsure);
    }

    /** Some keep it to themselves whose they are, and the app before it was the game. */
    static void somethingSecret() {
        ready();
        Phone.Window secret = Phone.secret("com.example.bank");
        Phone.sleep(700);
        must(!bridge.front() && bridge.picture() == null && !bridge.tap(500, 600, 60) && bridge.covered(500, 600), "that isn't the game");
        must(!Phone.did.contains("tap 500 600 on com.example.bank"), "a tap on it: " + Phone.did);
        must(log().split("the window in front doesn't say whose it is", -1).length == 2 && !log().contains("example"), "the log says it once");
        Phone.gone(secret);
        Phone.windows.removeIf(w -> !Bar.NAME.equals(w.title));
        Phone.Window game = Phone.secret(GAME);
        must(!bridge.front(), "nothing says that this is the game");
        Phone.tell(android.view.accessibility.AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED, GAME, game.id);
        until("the game has said so itself", bridge::front);
    }

    /** With another app beside it, it only has a part of the screen. */
    static void besideAnotherApp() {
        open();
        on();
        until("Python is there", () -> Brain.ready);
        Phone.windows.add(new Phone.Window(1, 0, OTHER, OTHER, new Rect(0, 0, 1160, 1080)));
        Phone.windows.get(Phone.windows.size() - 1).focused = false;
        Phone.windows.add(new Phone.Window(1, 0, GAME, GAME, new Rect(1180, 60, 2340, 1080)));
        until("in front", bridge::front);
        Phone.sleep(1500);
        Shot s = bridge.picture();
        must(s.wide == 1160 && s.high == 1020 && s.left == 1180 && s.top == 60 && s.row == 4 * 1160, "only the game: " + s.wide + " x " + s.high);
        must((s.pixels[0] & 255) == (1180 & 255) && s.pixels[2] == 60, "and from the right place");
        must(bridge.covered(500, 500) && !bridge.covered(1200, 500), "a tap on the other app isn't for the game");
    }

    static void otherColours() {
        Phone.colours = ColorSpace.get(ColorSpace.Named.DISPLAY_P3);
        ready();
        Shot s = bridge.picture();
        must(s != null && (s.pixels[4 * 77] & 255) == 77, "a picture all the same");
    }

    static void noPictures() {
        ready();
        Phone.failWith = 1;
        for (int i = 0; i < 3; i++) must(bridge.picture() == null, "there is none");
        must(log().split("no picture: 1", -1).length == 2, "it says so once");
        Phone.failWith = 0;
        must(bridge.picture() != null, "it goes on");
        Phone.silent = true;
        must(bridge.picture() == null && log().contains("Android didn't answer"), "it doesn't wait forever");
    }

    // ---- taps
    static void taps() {
        ready();
        must(!bridge.tap(500, 600, 60) && Phone.did.stream().noneMatch(d -> d.startsWith("tap")), "none before START");
        Brain.play(true);
        long began = Phone.now();
        must(bridge.tap(500, 600, 60) && Phone.now() - began >= 60, "it waits until it is over");
        must(Phone.did.contains("tap 500 600 on " + GAME), "a tap");
        must(bridge.swipe(1400, 500, 1200, 500, 300) && Phone.did.contains("swipe 1400 500 1200 500 on " + GAME), "a swipe");
        Phone.sleep(150);
        must(bridge.touched() > 1000, "its own ones aren't the player's: " + bridge.touched());

        int x = bar().left + 30, y = bar().top + 90;
        must(bridge.tap(x, y, 60) && Phone.did.contains("tap " + x + " " + y + " on " + GAME), "it taps through its own bar");
        Phone.sleep(100);
        must(asked.stream().filter(a -> a.startsWith("play")).count() == 1, "and doesn't press STOP");
        bar("STOP");
        until("the bar takes touches again", () -> asked.contains("play [false]"));
        must(!bridge.tap(500, 600, 60), "none after STOP");
    }

    static void thePlayer() {
        ready();
        Brain.play(true);
        until("it plays", () -> !Fingers.stopped);
        must(bridge.touched() > 1000, "nobody has touched it: " + bridge.touched());
        long before = Phone.now();
        Phone.finger(900, 700);
        until("it knows", () -> bridge.touched() <= Phone.now() - before);
        Phone.sleep(1200);
        must(bridge.touched() > 1000, "that is a while ago");
        Phone.cancel = 1;
        long again = Phone.now();
        must(!bridge.tap(500, 600, 60) && bridge.touched() <= Phone.now() - again, "a finger got in the way");
        Phone.refuse = true;
        must(!bridge.tap(500, 600, 60) && log().contains("Android refused a touch"), "Android can refuse it");
    }

    static void aFingerMeanwhile() {
        ready();
        Brain.play(true);
        until("it plays", () -> !Fingers.stopped);
        Phone.sleep(300);
        long before = Phone.now();
        new Thread(() -> { Phone.sleep(200); Phone.finger(900, 700); }).start();
        boolean went = bridge.swipe(1400, 500, 1200, 500, 500);
        Phone.sleep(100);
        long ago = bridge.touched(), all = Phone.now() - before;
        System.out.println("swipe says " + went + ", touched() " + ago + " ms, the whole thing took " + all + " ms, did " + Phone.did);
        must(ago < all, "the finger that came during the swipe went unnoticed");
        must(!went, "and the swipe counts as done");
    }

    static void aRemoteControl() {
        ready();
        Brain.play(true);
        until("it plays", () -> !Fingers.stopped);
        Phone.sleep(300);
        Rect at = bar();
        TextView stop = button(window().root, "STOP");
        float x = at.left + 20, y = at.top + stop.top + stop.high / 2f;
        for (int what : new int[] {android.view.MotionEvent.ACTION_DOWN, android.view.MotionEvent.ACTION_UP})
            main(() -> window().root.dispatch(new android.view.MotionEvent(what, x, y, x - at.left, y - at.top, Phone.now(), -1)));
        until("STOP works from a PC as well", () -> asked.contains("play [false]"));
    }

    // ---- when the phone does something to it
    static void switchedOff() {
        ready();
        Brain.play(true);
        until("it plays", () -> asked.contains("play [true]"));
        main(() -> Phone.service.onUnbind(null));
        until("it stops", () -> asked.contains("play [false]"));
        must(window() == null && LooterService.on == null && Fingers.stopped, "nothing is left");
        must(bridge.picture() == null && !bridge.front() && bridge.over() == null && bridge.covered(5, 5) && !bridge.tap(5, 5, 50) && bridge.touched() == 0 && bridge.density() == 1, "Python can go on asking");
        bridge.show("", false);
        bridge.awake(false);
        until("its threads end", () -> Thread.getAllStackTraces().keySet().stream().noneMatch(t -> t.getName().equals("fingers")));
        on();
        until("the bar again", () -> bar().width() > 10);
        Phone.sleep(1300);
        must(bridge.picture() != null && log().contains("switched off"), "and it works again");
    }

    static void heldUp() {
        ready();
        Brain.play(true);
        until("it plays", () -> asked.contains("play [true]") && Brain.playing);
        new android.os.Handler(Looper.getMainLooper()).post(() -> Phone.sleep(4200));
        Phone.sleep(3900);
        must(!bridge.tap(500, 600, 60), "no tap while STOP doesn't work");
        until("it notices", () -> asked.contains("wrong [the phone held the app up]"));
        must(log().contains("the phone held this app up for 4 seconds"), "in the log");
        Phone.sleep(200);
        must(!bridge.tap(500, 600, 60), "not before it has seen what is there now");
        must(bridge.picture() != null && bridge.tap(500, 600, 60), "then it goes on");
    }

    static void closedWhilePlaying() {
        Phone.prefs.put("playing", true);
        Phone.ends.add(new ApplicationExitInfo(ApplicationExitInfo.REASON_LOW_MEMORY, 77, null));
        open();
        until("it tells", () -> asked.contains("wrong [the app was closed while it played: too little memory]"));
        must(log().contains("closed this app while it played: too little memory") && !App.kept().getBoolean("playing", true), "in the log");
        asked.clear();
        open();
        Phone.sleep(300);
        must(asked.isEmpty(), "but only once: " + asked);
    }

    /** Nobody is there: Android has closed the app in the middle of a night, and opens it again by itself. */
    static void goesOnByItself() {
        Phone.prefs.put("playing", true);
        Phone.ends.add(new ApplicationExitInfo(ApplicationExitInfo.REASON_LOW_MEMORY, System.currentTimeMillis() - 3000, null));
        open();
        on();
        Phone.front(GAME);
        until("the screen stays on until Python is there", () -> window() != null && (window().now.flags & WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON) != 0);
        must(!Brain.ready && asked.isEmpty(), "that was too late: " + asked);
        loaded.countDown();
        until("it plays again", () -> asked.contains("play [true]") && Brain.playing && !Fingers.stopped);
        Phone.sleep(1300);
        until("the bar says so", () -> see(window().root, "STOP") != null);
        must(App.kept().getBoolean("playing", false) && log().contains("it was playing, so it goes on") && bridge.tap(500, 600, 60), "also the next time");
        main(() -> Phone.service.onUnbind(null));
        until("it stops", () -> asked.contains("play [false]"));
        asked.clear();
        on();
        Phone.sleep(600);
        must(!asked.contains("play [true]") && (window().now.flags & WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON) == 0, "only once: " + asked);
    }

    /** What the player has done himself, or what was long ago, starts nothing. */
    static void waitsAfterYouClosedIt() {
        long now = System.currentTimeMillis();
        for (ApplicationExitInfo one : new ApplicationExitInfo[] {new ApplicationExitInfo(ApplicationExitInfo.REASON_USER_REQUESTED, now - 3000, null),
                new ApplicationExitInfo(16, now - 2000, null), new ApplicationExitInfo(ApplicationExitInfo.REASON_CRASH_NATIVE, now - 31 * 60_000, null)}) {
            Phone.prefs.clear();
            Phone.prefs.put("playing", true);
            Phone.ends.clear();
            Phone.ends.add(one);
            open();
            must(!App.goesOn, "it would go on after " + one.getReason());
        }
        Phone.prefs.put("playing", false);
        Phone.prefs.put("ended", 0L);
        Phone.ends.clear();
        Phone.ends.add(new ApplicationExitInfo(ApplicationExitInfo.REASON_LOW_MEMORY, now - 1000, null));
        open();
        must(!App.goesOn, "it wasn't playing");
    }

    /** OpenCV and Python can end the app without a word. Android keeps where that was. */
    static void crashedOutsideOfJava() {
        byte[] frame = join(field(1, 0x1f2a40), field(4, "cv::Something::run()"), field(6, "/data/app/x/lib/arm64/cv2.so"));
        byte[] other = field(16, join(field(1, 7), field(2, join(field(2, "main"), field(4, join(field(1, 1), field(4, "poll")))))));
        byte[] stone = join(field(6, 1234), field(10, join(field(1, 11), field(2, "SIGSEGV"), field(4, "SEGV_MAPERR"))), other,
                field(16, join(field(1, 1234), field(2, join(field(2, "looter"), field(3, new byte[300]), field(4, frame))))));
        Phone.prefs.put("playing", true);
        Phone.ends.add(new ApplicationExitInfo(ApplicationExitInfo.REASON_CRASH_NATIVE, 77, "crash", stone));
        open();
        must(log().contains("while it played: a crash (crash)\nSIGSEGV SEGV_MAPERR , in looter\n  cv2.so 1f2a40 cv::Something::run()\n") && !log().contains("poll"), "where it was");
        until("it tells", () -> asked.contains("wrong [the app was closed while it played: a crash (crash)]"));
    }

    static void didNotAnswer() {
        String text = "----- pid 1 -----\nand much more\n\"Signal Catcher\" daemon prio=10\n\"main\" prio=5 tid=1 Blocked\n  at fntd.looter.Bar.place(Bar.java:1)\n";
        Phone.ends.add(new ApplicationExitInfo(6, 77, "input dispatching timed out", text.getBytes(StandardCharsets.UTF_8)));
        open();
        must(log().contains("it didn't answer any more (input dispatching timed out)\n\"main\" prio=5 tid=1 Blocked\n  at fntd.looter.Bar.place(") && !log().contains("Catcher"), "what it did");
    }

    static void brokenTrace() {
        Phone.ends.add(new ApplicationExitInfo(ApplicationExitInfo.REASON_CRASH_NATIVE, 77, null, new byte[] {(byte) 0x82, (byte) 0x81}));
        open();
        must(log().contains("closed this app: a crash\nits trace can't be read"), "it goes on all the same");
    }

    /** One field of a protobuf message: a number, a text, or another message. */
    private static byte[] field(int number, Object value) {
        java.io.ByteArrayOutputStream out = new java.io.ByteArrayOutputStream();
        byte[] many = value instanceof byte[] ? (byte[]) value : value instanceof String ? ((String) value).getBytes(StandardCharsets.UTF_8) : null;
        varint(out, (long) number << 3 | (many == null ? 0 : 2));
        varint(out, many == null ? ((Number) value).longValue() : many.length);
        if (many != null) out.writeBytes(many);
        return out.toByteArray();
    }

    private static void varint(java.io.ByteArrayOutputStream out, long value) {
        for (; value > 127; value >>>= 7) out.write((int) (value & 127 | 128));
        out.write((int) value);
    }

    private static byte[] join(byte[]... all) {
        java.io.ByteArrayOutputStream out = new java.io.ByteArrayOutputStream();
        for (byte[] one : all) out.writeBytes(one);
        return out.toByteArray();
    }

    /** When no bar comes, a report has to tell whether the game was ever found, and what the phone lets the app do. */
    static void whatIsAllowed() {
        ready();
        must(log().split("Roblox is in front", -1).length == 2, "found once, also while it doesn't play");
        Phone.saves = true;
        must(bridge.log().endsWith("\nnow: switched on, with battery limits, power saving, heat 0, 2048 MB free"), bridge.log());
        Phone.front(OTHER);
        Phone.sleep(1500);
        Phone.front(GAME);
        Phone.sleep(1500);
        must(log().split("Roblox is in front", -1).length == 2 && !log().contains("something else"), "but not each time");
    }

    static void notInFront() {
        Phone.frontRefused = true;
        ready();
        must(log().contains("it can't stay in front") && bridge.picture() != null, "it works all the same");
    }

    static void aMistake() {
        open();
        new android.os.Handler(Looper.getMainLooper()).post(() -> {
            throw new IllegalStateException("something new");
        });
        Phone.sleep(300);
        must(log().contains("a mistake on main closes the app: java.lang.IllegalStateException: something new"), "in the log");
        Phone.crash = null;
    }

    static void theLog() throws Exception {
        open();
        for (int i = 0; i < 30_000; i++) Notes.add("line " + i + " with a few more words in it");
        long size = new File(Phone.files, "log.txt").length();
        must(size < 1_100_000 && size > 400_000, "how long it is: " + size);
        String end = Notes.end(500);
        must(end.length() <= 500 && end.matches("(?s)\\d\\d-\\d\\d .*line 29999 with a few more words in it\n"), "whole lines: " + end);
    }

    // ---- Python doesn't run there
    static Map<String, String> got = new ConcurrentHashMap<>();

    static HttpServer server(Map<String, byte[]> files) throws Exception {
        HttpServer s = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        s.createContext("/", e -> {
            if (e.getRequestMethod().equals("POST")) got.put("report", new String(e.getRequestBody().readAllBytes(), StandardCharsets.UTF_8));
            got.put("agent", String.valueOf(e.getRequestHeaders().getFirst("User-Agent")));
            byte[] file = files.get(e.getRequestURI().getPath().substring(1));
            if (e.getRequestMethod().equals("POST")) e.sendResponseHeaders(204, -1);
            else if (file == null) e.sendResponseHeaders(404, -1);
            else {
                e.sendResponseHeaders(200, file.length);
                e.getResponseBody().write(file);
            }
            e.close();
        });
        s.start();
        return s;
    }

    static void noPython() throws Exception {
        Python.broken = new UnsatisfiedLinkError("dlopen failed: empty/missing DT_HASH");
        Sender.to = "http://127.0.0.1:" + server(Map.of()).getAddress().getPort() + "/";
        open();
        on();
        Phone.front(GAME);
        until("the bar says so", () -> see(window().root, "can't run it") != null);
        must(see(window().root, "START") == null, "nothing to press there");
        reportsItself("dlopen failed");
    }

    /** Otherwise it would crash again and again, and nobody could do anything about it. */
    static void crashedWhileLoading() throws Exception {
        Phone.prefs.put("loading", true);
        Phone.ends.add(new ApplicationExitInfo(ApplicationExitInfo.REASON_CRASH_NATIVE, 5, "signal 4"));
        Sender.to = "http://127.0.0.1:" + server(Map.of()).getAddress().getPort() + "/";
        open();
        reportsItself("it crashed while it was loading");
        must(!Python.isStarted() && !App.kept().getBoolean("loading", true), "it tries again the next time");
    }

    private static void reportsItself(String why) {
        page();
        until("the page says so", () -> see(page.root, "This phone can't run it yet: " + why) != null);
        press("Send a report");
        until("it is sent", () -> see(page.root, "Sent. Thank you!") != null);
        String r = got.get("report");
        must(r.contains("name=\"what\"\r\n\r\nsent by hand: " + why) && r.contains("name=\"about\"\r\n\r\nAndroid app 0.5, samsung SM-A556B, Android 17 (36), 2340 x 1080 at 450, 8192 MB, pages of 4 KB, Roblox 2.700\r\n")
                && r.contains("name=\"log\"; filename=\"log\"\r\n\r\n") && r.contains("==== opened") && r.endsWith("--\r\n"), "what is in it: " + r);
        must(got.get("agent").equals("fntd-looter"), "it doesn't say more about the phone than the text does");
    }

    // ---- the page
    static void thePage() {
        open();
        page();
        until("the choices", () -> see(page.root, "Units it may place") != null);
        must(see(page.root, "not Tap to Move") != null, "with that a tap on the floor makes you walk there");
        must(see(page.root, "Game 1, Night 1 on Easy") != null || until1("how it goes", "It will play Game 1, Night 1 on Easy.\nNights won: 3, lost: 1"), "how it goes");
        press("Open Accessibility");
        press("Open App info");
        press("Let it run");
        press("Open Roblox");
        must(Phone.opened.stream().map(i -> i.action).toList().equals(List.of("ACCESSIBILITY_SETTINGS", "APPLICATION_DETAILS_SETTINGS", "REQUEST_IGNORE_BATTERY_OPTIMIZATIONS", "open " + GAME)), "" + Phone.opened);
        must(Phone.opened.get(1).extras.get("uId").equals(10234) && Phone.opened.get(1).data.toString().equals("package:fntd.looter"), "without that number there is no Allow restricted settings");
        on();
        Phone.battery = true;
        until("both are done", () -> see(page.root, "\u2713 It is switched on") != null && see(page.root, "\u2713 It may run") != null);
        must(button(page.root, "Open Accessibility") == null && see(page.root, "Restricted setting") == null && button(page.root, "Let it run") == null, "nothing left to do");

        must(!button(page.root, "Yes").selected && !button(page.root, "No").selected, "nobody has said anything yet");
        until("it asks for it", () -> see(page.root, "Please say yes or no to problem reports") != null);
        press("Yes");
        until("yes", () -> asked.contains("change [reports, true]") && button(page.root, "Yes").selected && !button(page.root, "No").selected);
        until("no more of that", () -> see(page.root, "Please say yes or no") == null);
        choose("Night", "3", "change [night, 3]");
        choose("Difficulty", "Hard", "change [level, \"Hard\"]");
        choose("Units it may place", "6", "change [slots, [\"1\",\"2\",\"3\",\"4\",\"5\",\"6\"]]");
        choose("Units it may place", "2", "change [slots, [\"1\",\"3\",\"4\",\"5\",\"6\"]]");
        choose("Upgrade units", "Off", "change [upgrade, false]");
        press("Send a report");
        until("it is sent", () -> asked.contains("report [sent by hand]") && see(page.root, "Sent. Thank you!") != null);
        press("Share the log");
        Intent last = Phone.opened.get(Phone.opened.size() - 1);
        must(last.action.equals("SEND") && last.getStringExtra(Intent.EXTRA_TEXT).contains("samsung SM-A556B") && last.getStringExtra(Intent.EXTRA_TEXT).contains("==== opened"), "the log");
        main(page::leave);
        int many = asked.size();
        Phone.sleep(1500);
        must(asked.size() == many, "it asks nothing while nobody looks");
    }

    private static boolean until1(String what, String words) {
        until(what, () -> see(page.root, words) != null);
        return true;
    }

    /** The button in the row below that title. */
    private static void choose(String title, String button, String asks) {
        ViewGroup in = (ViewGroup) see(page.root, title).parent;
        int at = in.kids.indexOf(see(in, title)) + 1;
        TextView b = null;
        while (b == null) b = button(in.kids.get(at++), button);
        TextView it = b;
        boolean was = it.selected;
        main(it::performClick);
        until(asks, () -> asked.contains(asks) && it.selected != was);
    }

    /** Android only offers "Allow restricted settings" after somebody has tapped the grey entry, so that has to come first. */
    static void greyUnderAccessibility() {
        open();
        page();
        must(see(page.root, "Restricted setting") != null, "it says what that is");
        String says = see(page.root, "Restricted setting").text.toString();
        must(says.contains("grey") && says.indexOf("Tap FNTD Looter 2 there all the same") >= 0
                && says.indexOf("Tap FNTD Looter 2 there all the same") < says.indexOf("Allow restricted settings"), "first the grey entry, then the menu: " + says);
        must(!says.contains("goes off again at once"), "only OnePlus, OPPO and realme do that: " + says);
        must(says.contains("at the bottom of that page"), "Xiaomi with Android 13 and some Samsungs have it there, and no three dots: " + says);
    }

    /** Some phones close it for good when you clear the recent apps. It is still switched on in the settings then, and only off and on brings it back. */
    static void closedByThePhone() {
        open();
        page();
        until("nothing is switched on yet", () -> see(page.root, "Switch it on under Accessibility") != null);
        Phone.enabled = "com.other/.Reader:fntd.looter/fntd.looter.LooterService";
        Phone.sleep(2500);
        must(see(page.root, "Switch it on under Accessibility") != null, "a phone may need a moment to start it");
        View no = see(page.root, "Restricted setting");
        until("it says what to do", () -> see(page.root, "Switch it off there and on again") != null && see(page.root, "restart your phone") != null);
        must(no.getVisibility() == View.GONE && button(page.root, "Open Accessibility") != null, "and not what doesn't help");
        press("Open Roblox");
        must(Phone.did.stream().anyMatch(d -> d.startsWith("says: It isn't running")), "nobody waits for a bar that can't come: " + Phone.did);
        must(log().contains("switched on in the phone's settings, but it isn't running"), "in the log");
        on();
        until("it is back", () -> see(page.root, "\u2713 It is switched on") != null);
        must(see(page.root, "Autostart") == null, "only some phones have that");
    }

    /** Some phones switch it off by themselves, seconds after another app has come to the front. */
    static void switchedOffByThePhone() {
        open();
        page();
        until("the first time it says nothing about that", () -> see(page.root, "Switch it on under Accessibility") != null && see(page.root, "It was switched off at") == null);
        on();
        until("it is on", () -> see(page.root, "\u2713 It is switched on") != null);
        main(() -> Phone.service.onUnbind(null));
        until("it says when that was", () -> see(page.root, "It was switched off at") != null && see(page.root, "Switch it on under Accessibility") != null);
        must(see(page.root, "Phone Manager") == null, "only OnePlus, OPPO and realme have that");
        on();
        until("it is back", () -> see(page.root, "\u2713 It is switched on") != null && see(page.root, "It was switched off at") == null);
    }

    static void onAXiaomi() {
        open();
        page();
        press("Open Autostart");
        must(Phone.opened.get(0).action.equals("miui.intent.action.OP_AUTO_START"), "the phone's own page: " + Phone.opened);
        Phone.prefs.put("missing page", "miui.intent.action.OP_AUTO_START");
        press("Open Autostart");
        must(Phone.opened.get(1).action.equals("APPLICATION_DETAILS_SETTINGS"), "App info has it, too: " + Phone.opened);
    }

    static void onAOnePlus() {
        open();
        on();
        page();
        until("nothing is left of the first step", () -> see(page.root, "\u2713 It is switched on") != null);
        press("Open App info");
        must(Phone.opened.get(0).action.equals("APPLICATION_DETAILS_SETTINGS") && see(page.root, "auto launch") != null && see(page.root, "Autostart") == null, "" + Phone.opened);
        must(see(page.root, "Phone Manager") == null, "only if it was switched off");
        main(() -> Phone.service.onUnbind(null));
        until("it says where that phone lets it", () -> see(page.root, "It was switched off at") != null && see(page.root, "Block suspicious app activities") != null);
        must(see(page.root, "goes off again at once") != null, "with Android 15 some of them say nothing at all, and App info has no such entry");
    }

    static void onAnHonor() {
        open();
        page();
        must(see(page.root, "App launch") != null && see(page.root, "Autostart") == null, "what it is called on that phone");
        press("Open the settings");
        must(Phone.opened.get(0).action.equals("SETTINGS"), "" + Phone.opened);
    }

    static void onATecno() {
        open();
        page();
        must(see(page.root, "Autostart") != null && see(page.root, "App launch") == null, "what it is called on that phone");
        press("Open the settings");
        must(Phone.opened.get(0).action.equals("SETTINGS"), "" + Phone.opened);
    }

    static void missingPages() {
        open();
        page();
        for (String[] one : new String[][] {{"Open Accessibility", "ACCESSIBILITY_SETTINGS"}, {"Let it run", "REQUEST_IGNORE_BATTERY_OPTIMIZATIONS"}}) {
            Phone.prefs.put("missing page", one[1]);
            press(one[0]);
            must(Phone.did.get(Phone.did.size() - 1).startsWith("says: Your phone doesn't have that page"), "it says so: " + Phone.did);
        }
    }

    // ---- updates
    static final byte[] APK = new byte[300_000];

    /** version.json and the APK, as android/release.py puts them on GitHub. */
    static void published(int code, byte[] apk, byte[] announced) throws Exception {
        published(code, apk, announced, true);
    }

    static void published(int code, byte[] apk, byte[] announced, boolean page) throws Exception {
        for (int i = 0; i < APK.length; i++) APK[i] = (byte) (i * 7);
        StringBuilder sum = new StringBuilder();
        for (byte b : MessageDigest.getInstance("SHA-256").digest(announced)) sum.append(String.format("%02x", b));
        JSONObject v = new JSONObject().put("code", code).put("name", "0.6").put("size", announced.length).put("sha256", sum.toString()).put("news", "It turns better.");
        Updater.from = "http://127.0.0.1:" + server(Map.of("version.json", v.toString().getBytes(StandardCharsets.UTF_8), "FNTD-Looter-2.apk", apk)).getAddress().getPort() + "/";
        if (!page) return;
        open();
        page();
    }

    static void newer() throws Exception {
        published(6, APK, APK);
        until("the page says so", () -> see(page.root, "Version 0.6 is there. It turns better.") != null && button(page.root, "Update") != null);
        on();
        until("Python is there", () -> Brain.ready);
        Phone.front(GAME);
        until("the bar says so, too", () -> see(window().root, "Update: see the app") != null);
        bar("START");
        until("not while it plays", () -> see(window().root, "Wave 1 of 15") != null);
        press("Update");
        until("it warns", () -> see(page.root, "an update ends that night") != null && button(page.root, "Update") != null);
        must(PackageInstaller.sessions.isEmpty() && Brain.playing, "it goes on playing");
        press("Update");
        until("Android asks", () -> Phone.opened.stream().anyMatch(i -> i.action.equals("install?")));
        must(Arrays.equals(PackageInstaller.given.apk.toByteArray(), APK), "it got the right one");
        must(see(page.root, "Your phone will ask") != null || until1("what comes now", "Your phone will ask whether to install it."), "it says what comes now");
        PackageInstaller.given.say(PackageInstaller.STATUS_FAILURE_ABORTED, "INSTALL_FAILED_ABORTED: User rejected permissions");
        until("you said no", () -> see(page.root, "The update wasn't installed.") != null && button(page.root, "Update") != null);
        must(got.get("agent").equals("fntd-looter"), "it doesn't tell GitHub which phone this is");
    }

    /** Most people only see the bar. */
    static void newerWithoutThePage() throws Exception {
        published(6, APK, APK, false);
        ready();
        until("the bar says so", () -> see(window().root, "Update: see the app") != null);
    }

    static void newerWhileItPlays() throws Exception {
        Brain.playing = true;
        published(6, APK, APK, false);
        ready();
        until("it looks all the same", () -> got.containsKey("agent"));
        Phone.sleep(300);
        must(see(window().root, "Update: see the app") == null, "but the bar has other things to say");
        bridge.show("", false);
        until("until it doesn't play any more", () -> see(window().root, "Update: see the app") != null);
    }

    /** Android's own window belongs to the page, it never comes up over the game. */
    static void newerButYouLeft() throws Exception {
        published(6, APK, APK);
        until("the page says so", () -> see(page.root, "Version 0.6") != null);
        main(() -> {
            button(page.root, "Update").performClick();
            page.leave();
        });
        until("it is there", () -> PackageInstaller.given != null);
        Phone.sleep(300);
        must(Phone.opened.isEmpty(), "nothing comes up");
        main(page::back);
        until("Android asks", () -> Phone.opened.size() == 1);
    }

    static void same() throws Exception {
        published(5, APK, APK);
        Phone.sleep(500);
        must(see(page.root, "Version 0.6") == null && got.containsKey("agent"), "nothing new");
    }

    static void older() throws Exception {
        published(4, APK, APK);
        until("it has looked", () -> got.containsKey("agent"));
        Phone.sleep(500);
        must(see(page.root, "Version 0.6") == null, "nothing new");
    }

    static void wrongFile() throws Exception {
        byte[] other = APK.clone();
        for (int i = 0; i < other.length; i++) other[i] = (byte) (i * 7);
        other[1000]++;
        published(6, other, APK);
        until("the page says so", () -> see(page.root, "Version 0.6") != null);
        press("Update");
        until("it isn't used", () -> see(page.root, "isn't the update that was announced") != null);
        must(PackageInstaller.given == null && PackageInstaller.sessions.isEmpty(), "Android doesn't get it");
    }

    static void halfAFile() throws Exception {
        byte[] whole = new byte[APK.length];
        for (int i = 0; i < whole.length; i++) whole[i] = (byte) (i * 7);
        published(6, Arrays.copyOf(whole, 1000), APK);
        until("the page says so", () -> see(page.root, "Version 0.6") != null);
        press("Update");
        until("it isn't used", () -> see(page.root, "isn't the update that was announced") != null);
        must(PackageInstaller.given == null, "Android doesn't get it");
    }

    static void noInternet() throws Exception {
        published(6, APK, APK);
        until("the page says so", () -> see(page.root, "Version 0.6") != null);
        Updater.from = "http://127.0.0.1:9/";
        press("Update");
        until("it says so", () -> see(page.root, "The download stopped. Is the phone online?") != null && button(page.root, "Update") != null);
        must(PackageInstaller.sessions.isEmpty(), "nothing is left of it");
    }

    static void noRoom() throws Exception {
        PackageInstaller.free = 1000;
        published(6, APK, APK);
        until("the page says so", () -> see(page.root, "Version 0.6") != null);
        press("Update");
        until("it says so", () -> see(page.root, "There isn't enough room on your phone.") != null);
    }

    static void mayNotInstall() throws Exception {
        Phone.mayInstall = false;
        published(6, APK, APK);
        until("the page says so", () -> see(page.root, "Version 0.6") != null);
        press("Update");
        until("it says what to do", () -> see(page.root, "Allow FNTD Looter 2 to install apps") != null && see(page.root, "Unknown app blocked") != null);
        must(Phone.opened.get(0).action.equals("MANAGE_UNKNOWN_APP_SOURCES") && button(page.root, "Update") != null, "and opens the page for it");
        Phone.mayInstall = true;
        press("Update");
        until("Android asks", () -> Phone.opened.size() == 2);
        PackageInstaller.given.say(PackageInstaller.STATUS_FAILURE_ABORTED, "INSTALL_FAILED_VERIFICATION_FAILURE: Install not allowed");
        until("Play Protect", () -> see(page.root, "If that was Play Protect") != null && see(page.root, "If it has no such button") != null);
        PackageInstaller.given.more.put("android.content.pm.extra.DEVELOPER_VERIFICATION_FAILURE_REASON", 2);
        PackageInstaller.given.say(PackageInstaller.STATUS_FAILURE_ABORTED, "INSTALL_FAILED_VERIFICATION_FAILURE: Developer verification failed");
        until("Google's list of makers", () -> see(page.root, "registered with Google") != null && see(page.root, "Play Protect") == null);
        PackageInstaller.given.more.put("android.content.pm.extra.DEVELOPER_VERIFICATION_FAILURE_REASON", 1);
        PackageInstaller.given.say(PackageInstaller.STATUS_FAILURE_ABORTED, "INSTALL_FAILED_VERIFICATION_FAILURE: Verification cannot be completed because of unavailable network.");
        until("it only couldn't look that up", () -> see(page.root, "couldn't check who made the update") != null && see(page.root, "registered with Google") == null);
        PackageInstaller.given.more.clear();
        PackageInstaller.given.say(PackageInstaller.STATUS_FAILURE_CONFLICT, "INSTALL_FAILED_UPDATE_INCOMPATIBLE: signatures do not match");
        until("another key", () -> see(page.root, "Delete this app, and install it again") != null);
    }

    // ---- updates that don't go straight
    static final Map<String, byte[]> there = new ConcurrentHashMap<>();
    static final AtomicInteger apks = new AtomicInteger();

    static byte[] apk(int salt) {
        byte[] a = new byte[APK.length];
        for (int i = 0; i < a.length; i++) a[i] = (byte) (i * 7 + salt);
        return a;
    }

    static void put(int code, String name, byte[] apk) throws Exception {
        StringBuilder sum = new StringBuilder();
        for (byte b : MessageDigest.getInstance("SHA-256").digest(apk)) sum.append(String.format("%02x", b));
        there.put("version.json", new JSONObject().put("code", code).put("name", name).put("size", apk.length).put("sha256", sum.toString()).put("news", "News of " + name + ".").toString().getBytes(StandardCharsets.UTF_8));
        there.put("FNTD-Looter-2.apk", apk);
    }

    private static void serve() throws Exception {
        HttpServer s = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        s.createContext("/", e -> {
            String path = e.getRequestURI().getPath().substring(1);
            if (path.endsWith(".apk")) apks.incrementAndGet();
            byte[] file = there.get(path);
            if (file == null) e.sendResponseHeaders(404, -1);
            else {
                e.sendResponseHeaders(200, file.length);
                e.getResponseBody().write(file);
            }
            e.close();
        });
        s.start();
        Updater.from = "http://127.0.0.1:" + s.getAddress().getPort() + "/";
    }

    /** The line under the title. The log further down has much of it, too, but in small letters. */
    static String news() {
        View line = ((ViewGroup) see(page.root, "Plays nights of Five Nights TD Legacy by itself.").parent).kids.get(2);
        return line.getVisibility() == View.VISIBLE ? ((TextView) line).text.toString() : "";
    }

    static int asked() {
        return (int) Phone.opened.stream().filter(i -> i.action.equals("install?")).count();
    }

    static void begin(boolean service) throws Exception {
        put(6, "0.6", apk(0));
        serve();
        open();
        page();
        if (service) on();
        until("the page says so", () -> see(page.root, "Version 0.6") != null);
        if (service) until("Python is there", () -> Brain.ready);
    }

    static void askedAgain() throws Exception {
        begin(true);
        press("Update");
        until("Android asks", () -> asked() == 1);
        main(page::leave);
        Phone.sleep(700);
        main(page::back);
        Phone.sleep(700);
        must(asked() == 1, "not by itself: you may be saying no at this moment");
        press("Update");
        until("Android asks again", () -> asked() == 2);
        must(apks.get() == 1, "and it was not downloaded again: " + apks);
        PackageInstaller.given.say(PackageInstaller.STATUS_FAILURE_ABORTED, "INSTALL_FAILED_ABORTED: User rejected permissions");
        until("you said no", () -> see(page.root, "The update wasn't installed.") != null);
        press("Update");
        until("a new one after a no", () -> asked() == 3 && apks.get() == 2);
        PackageInstaller.sessions.clear();                                      // Android has thrown it away, after three days for example
        press("Update");
        until("a new one then, too", () -> asked() == 4 && apks.get() == 3);
    }

    static void publishedMeanwhile() throws Exception {
        begin(true);
        put(7, "0.7", apk(1));
        press("Update");
        until("Android asks", () -> asked() == 1);
        must(apks.get() == 1 && Arrays.equals(PackageInstaller.given.apk.toByteArray(), apk(1)), "it is the newest, and only that was downloaded");
    }

    static void wrongFileStays() throws Exception {
        begin(true);
        there.put("FNTD-Looter-2.apk", apk(1));
        press("Update");
        until("it isn't used", () -> news().contains("isn't the update that was announced"));
        Phone.sleep(3000);
        must(news().contains("isn't the update that was announced") && button(page.root, "Update") != null, "it stays there");
    }

    /** Many never press STOP, they just close the game. The bar isn't there then, so everything has to go from the page. */
    static void closedWithoutStop() throws Exception {
        put(5, "0.5", apk(0));
        serve();
        ready();
        bar("START");
        until("it plays", () -> Brain.playing);
        Phone.front(OTHER);                                                     // the night is over, and nobody comes back to the game
        put(6, "0.6", apk(1));
        java.lang.reflect.Field next = Updater.class.getDeclaredField("next");
        next.setAccessible(true);
        next.set(null, 0L);                                                     // an hour later
        page();
        until("the page says so", () -> news().startsWith("Version 0.6 is there.") && button(page.root, "Update") != null);
        press("Update");
        until("it warns first", () -> news().contains("an update ends that night"));
        press("Update");
        until("Android asks", () -> asked() == 1);
        must(!Brain.playing && !App.kept().getBoolean("playing", true), "it doesn't play any more, so nobody hears that something went wrong");
    }

    static void autoBlocker() throws Exception {
        begin(true);
        for (String what : new String[] {"INSTALL_FAILED_ABORTED: Self update is blocked by unknown source package", "INSTALL_FAILED_ABORTED: User rejected installing unknown source package"}) {
            int n = asked();
            press("Update");
            until("Android asks", () -> asked() == n + 1 && see(page.root, "Your phone will ask") != null);
            PackageInstaller.given.say(PackageInstaller.STATUS_FAILURE_ABORTED, what);
            until("it says who it was", () -> see(page.root, "Samsung's Auto Blocker has stopped the update.") != null);
        }
        PackageInstaller.given.say(PackageInstaller.STATUS_FAILURE_ABORTED, "INSTALL_FAILED_ABORTED: User rejected permissions");
        until("a no is a no", () -> see(page.root, "The update wasn't installed.") != null);
    }

    static void updated() throws Exception {
        put(5, "0.5", apk(0));
        serve();
        Phone.prefs.put("version", 4L);
        Phone.prefs.put("playing", true);
        Phone.ends.add(new ApplicationExitInfo(16, 77, "installPackageLI"));
        open();
        on();
        page();
        until("Python is there", () -> Brain.ready);
        Phone.sleep(2000);
        must(see(page.root, "This is version 0.5 now.") != null && button(page.root, "Update") == null, "it says so");
        must(asked.stream().noneMatch(a -> a.startsWith("wrong")), "that is no problem to report: " + asked);
        must(Long.valueOf(5).equals(Phone.prefs.get("version")), "it knows this one now");
        must(log().contains("it is another version than before"), "in the log");
    }
}
