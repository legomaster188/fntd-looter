// A stand-in for Roblox, built and used by windows_check.py. It goes through the game's screens with pictures made for its
// window: four clicks pick a night, each at the place that clicks.txt has for it, then the speed button, then a match. There the area
// round the cursor is tinted like a unit preview (red on the left half, green on the right), two units fit, each has three
// upgrades, and the next picture shows less money whenever something is bought. A unit takes a click anywhere on its body, which
// is as high as the preview was, and of two the one in front gets it. After the last upgrade the match is over: a
// pop-up as big as Roblox's own, then YES to play again.
// Every second match is Endless. It gets to wave 95 once two units stand, and is over when both are sold.
// Before the third one starts the connection is gone: Roblox's error message, with a button to reconnect.
//   RobloxPlayerBeta <pictures> <journal> <account> <x> <y> <width> <height>          width 0: the whole screen
// Like Roblox it writes a log with the account's name, and it closes when another one is open. Every key and click goes
// into the journal.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;

class Unit
{
    public Point At;
    public int Level = 1;
}

class Game : Form
{
    static EventWaitHandle only;
    static readonly Stopwatch clock = Stopwatch.StartNew();
    static StreamWriter journal;
    readonly Dictionary<string, double[]> places = new Dictionary<string, double[]>();      // left, top, right, bottom
    readonly Dictionary<string, Bitmap> pictures = new Dictionary<string, Bitmap>();
    readonly List<Unit> units = new List<Unit>();
    readonly float scale;
    string screen;
    int match, picks, page, bought;
    bool holding, lost;
    Unit chosen;
    Point mouse;

    [DllImport("kernel32.dll")] static extern int GetCurrentThreadId();
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();

    [STAThread]
    static void Main(string[] a)
    {
        SetProcessDPIAware();
        journal = new StreamWriter(new FileStream(a[1], FileMode.Append, FileAccess.Write, FileShare.ReadWrite));
        journal.AutoFlush = true;
        bool first;
        try { only = new EventWaitHandle(false, EventResetMode.AutoReset, "ROBLOX_singletonEvent", out first); }
        catch (WaitHandleCannotBeOpenedException) { first = true; }          // the name belongs to something else
        if (first) Application.Run(new Game(a));
        else Note("closed, another one is open");
    }

    Game(string[] a)
    {
        Text = "Roblox";
        DoubleBuffered = true;
        StartPosition = FormStartPosition.Manual;
        if (a[5] == "0")
        {
            FormBorderStyle = FormBorderStyle.None;
            Bounds = Screen.PrimaryScreen.Bounds;
        }
        else
        {
            Location = new Point(int.Parse(a[3]), int.Parse(a[4]));
            ClientSize = new Size(int.Parse(a[5]), int.Parse(a[6]));
        }
        scale = ClientSize.Height / 720f;
        foreach (string line in File.ReadAllLines(Path.Combine(a[0], "clicks.txt")))
        {
            string[] part = line.Split(' ');
            places[part[0]] = Array.ConvertAll(new[] { part[1], part[2], part[3], part[4] }, n => double.Parse(n, CultureInfo.InvariantCulture));
        }
        foreach (string file in Directory.GetFiles(a[0], "*.png"))
            using (Image image = Image.FromFile(file))
            {
                bool card = Path.GetFileName(file) == "card.png" || Path.GetFileName(file) == "price.png";
                pictures[Path.GetFileNameWithoutExtension(file)] = card
                    ? Resized(image, (int)(image.Width * scale * 1.4f), (int)(image.Height * scale * 1.4f))
                    : Resized(image, ClientSize.Width, ClientSize.Height);
            }
        WriteLog(a[2]);
        Note("open " + ClientSize.Width + "x" + ClientSize.Height);
        Go("choose");
    }

    static Bitmap Resized(Image image, int w, int h)
    {
        Bitmap made = new Bitmap(w, h);
        using (Graphics g = Graphics.FromImage(made))
        {
            g.InterpolationMode = InterpolationMode.HighQualityBicubic;
            g.PixelOffsetMode = PixelOffsetMode.HighQuality;
            g.DrawImage(image, 0, 0, w, h);
        }
        return made;
    }

    static void WriteLog(string account)
    {
        string folder = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Roblox", "logs");
        Directory.CreateDirectory(folder);
        DateTime now = DateTime.UtcNow;
        File.WriteAllText(
            Path.Combine(folder, "0.700.0.7000000_" + now.ToString("yyyyMMdd'T'HHmmss'Z'") + "_Player_"
                         + Process.GetCurrentProcess().Id.ToString("X5") + "_last.log"),
            now.ToString("yyyy-MM-dd'T'HH:mm:ss.fff'Z'") + ",0.050123," + GetCurrentThreadId().ToString("x")
            + ",6 [FLog::Output] A stand-in for Roblox\n%7b\"UserName\"%3a\"" + account + "\"%2c\"DisplayName\"%3a\"\"%7d\n");
    }

    static void Note(string line)
    {
        journal.WriteLine(clock.Elapsed.TotalSeconds.ToString("0.0", CultureInfo.InvariantCulture) + "\t" + line);
    }

    double sellsUntil;

    void Go(string next)
    {
        if (screen == "late") sellsUntil = clock.Elapsed.TotalSeconds + 3;                // a step of the app that has begun by then goes on
        screen = next;
        holding = false;
        chosen = null;
        if (next == "choose") { picks = page = 0; match++; }
        if (next == "page") page = picks;
        if (next == "votes") Later(3000, match == 3 && !lost ? "error" : match % 2 == 1 ? "slow" : "early");
        if (next == "error") lost = true;
        if (next == "slow" || next == "early") { units.Clear(); bought = 0; }
        Note("screen " + next);
        Invalidate();
    }

    void Later(int ms, string next)
    {
        System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer();
        timer.Interval = ms;
        timer.Tick += delegate { timer.Dispose(); Go(next); };
        timer.Start();
    }

    string CardName()                               // with what the next upgrade costs, or MAX
    {
        return screen == "match" && chosen.Level < 4 ? "price" : "card";
    }

    Rectangle Card()
    {
        Size size = pictures[CardName()].Size;
        return new Rectangle(chosen.At.X - size.Width / 2, chosen.At.Y - size.Height - (int)(12 * scale), size.Width, size.Height);
    }

    protected override void OnPaint(PaintEventArgs e)
    {
        e.Graphics.DrawImageUnscaled(pictures[screen == "match" || screen == "early" ? screen + bought
                                              : screen == "choose" || screen == "page" ? "choose" + page : screen], 0, 0);
        if (holding)
            using (Brush tint = new SolidBrush(Color.FromArgb(90, mouse.X < ClientSize.Width / 2 ? Color.Red : Color.Lime)))
            {
                int r = (int)(80 * scale);
                e.Graphics.FillEllipse(tint, mouse.X - r, mouse.Y - r, 2 * r, 2 * r);
            }
        if ((screen == "late" || screen == "match") && chosen != null)
            e.Graphics.DrawImageUnscaled(pictures[CardName()], Card().Location);
    }

    protected override void OnMouseMove(MouseEventArgs e)
    {
        mouse = e.Location;
        if (holding) Invalidate();
    }

    static bool Near(double a, double b, double by) { return Math.Abs(a - b) <= by; }

    bool On(string place, double x, double y)
    {
        double[] at = places[place];
        return x >= at[0] && y >= at[1] && x <= at[2] && y <= at[3];
    }

    protected override void OnMouseDown(MouseEventArgs e)
    {
        mouse = e.Location;
        if (e.Button != MouseButtons.Left) { Note("clicked with the other button"); return; }
        double x = (double)e.X / ClientSize.Width, y = (double)e.Y / ClientSize.Height;
        Note(string.Format(CultureInfo.InvariantCulture, "click {0:0.000} {1:0.000} {2}", x, y, screen));
        if (screen == "choose" || screen == "page")
        {
            if (page == picks && On("pick" + picks, x, y))          // it takes a moment to show
                if (++picks == 4) Go("votes"); else Later(500, "page");
        }
        else if (screen == "error") { if (On("reconnect", x, y)) { match--; Go("choose"); } }
        else if (screen == "slow") { if (Near(x, 0.035, 0.02) && Near(y, 0.80, 0.04)) Go("match"); }
        else if (screen == "popup") { if (Near(e.X, ClientSize.Width / 2 - 158, 14) && Near(e.Y, ClientSize.Height / 2 - 157, 14)) Go("end"); }
        else if (screen == "end") { if (Near(x, 0.425, 0.05) && Near(y, 0.84, 0.025)) Go("choose"); }
        else if (holding) Place();
        else if (screen == "late" && chosen != null && OnSell()) Sell();
        else chosen = Under(mouse);
        Invalidate();
    }

    Unit Under(Point p)                             // its feet are where it was placed, and its head is where the preview ended
    {
        Unit front = null;
        foreach (Unit u in units)
            if (Near(u.At.X, p.X, 22 * scale) && p.Y >= u.At.Y - 80 * scale && p.Y <= u.At.Y + 20 * scale
                    && (front == null || u.At.Y > front.At.Y))
                front = u;
        return front;
    }

    void Place()
    {
        if (mouse.X < ClientSize.Width / 2) { Note("clicked on red"); return; }
        units.Add(new Unit { At = mouse });
        holding = false;
        bought++;
        Note("placed");
        if (screen == "early" && units.Count == 2) Later(500, "late");
    }

    bool OnSell()                                   // the third button on the card
    {
        Rectangle card = Card();
        return Near(mouse.X, card.X + card.Width * 0.76, card.Width * 0.14) && Near(mouse.Y, card.Y + card.Height * 0.74, card.Height * 0.12);
    }

    void Sell()
    {
        units.Remove(chosen);
        chosen = null;
        Note("sold");
        if (units.Count == 0) Later(3000, "popup");
    }

    protected override void WndProc(ref Message m)
    {
        if ((m.Msg == 0x100 || m.Msg == 0x104) && m.WParam.ToInt64() != 0x12)      // a key goes down; Alt only switches windows
            Key((int)(m.LParam.ToInt64() >> 16) & 0xFF);
        base.WndProc(ref m);
    }

    void Key(int scan)
    {
        Note("key " + scan + " " + (int)ModifierKeys);
        if (scan >= 2 && scan <= 6) holding = (screen == "match" || screen == "early") && units.Count < 2;       // 1 to 5
        if (scan == 0x10) { holding = false; chosen = null; }                                                    // Q
        if (scan == 0x12 && screen == "match" && chosen != null && chosen.Level < 4)                             // E
        {
            chosen.Level++;
            bought++;
            Note("upgraded");
            if (bought == 8) Later(4000, "popup");
        }
        if (scan == 0x2D)                                                                                        // X
        {
            if (screen == "late") { if (chosen != null) Sell(); }
            else if (clock.Elapsed.TotalSeconds > sellsUntil) Note("pressed X too early");
        }
        Invalidate();
    }
}
