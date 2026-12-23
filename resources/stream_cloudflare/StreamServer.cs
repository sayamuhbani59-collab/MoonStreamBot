// Kleiner HTTP/WebSocket-Server fuer den Browser-Stream.
// Wird beim Start von PowerShell im Speicher kompiliert (keine .exe auf der Platte).
// Der Streamer schickt fertig kodierte Video/Audio-Pakete, der Server verteilt sie an die Zuschauer.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Net.WebSockets;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Web.Script.Serialization;

namespace BrowserStream
{
    public class Conn
    {
        public int Id;
        public string Role = "viewer";
        public string Name = "";
        public string Slot = "main";
        public string HostName = "";
        public object[] HostTracks;
        public TcpClient Client;
        public NetworkStream Stream;
        public HashSet<int> Subs = new HashSet<int>();
        public HashSet<int> WaitKey = new HashSet<int>();
        public HashSet<int> KeyAsked = new HashSet<int>();

        private readonly object qlock = new object();
        private readonly Queue<byte[]> queue = new Queue<byte[]>();
        private readonly Queue<long> times = new Queue<long>();
        private long queued;
        private long writingSince;   // 0 = schreibt gerade nicht
        private bool closed;
        public long LastSlow;

        public static long NowMs { get { return Stopwatch.GetTimestamp() * 1000 / Stopwatch.Frequency; } }

        public long QueuedBytes { get { lock (qlock) { return queued; } } }

        // Wie alt ist das aelteste Paket, das noch nicht beim Zuschauer raus ist? (= Verzoegerung durch Stau)
        public long AgeMs
        {
            get
            {
                lock (qlock)
                {
                    long now = NowMs, age = 0;
                    if (writingSince != 0) age = now - writingSince;
                    if (times.Count > 0) age = Math.Max(age, now - times.Peek());
                    return age;
                }
            }
        }
        public bool Closed { get { return closed; } }

        public void Enqueue(byte[] frame)
        {
            lock (qlock)
            {
                if (closed) return;
                queue.Enqueue(frame);
                times.Enqueue(NowMs);
                queued += frame.Length;
                Monitor.Pulse(qlock);
            }
        }

        public void SenderLoop()
        {
            try
            {
                while (true)
                {
                    byte[] f;
                    lock (qlock)
                    {
                        while (queue.Count == 0 && !closed) Monitor.Wait(qlock);
                        if (closed) return;
                        f = queue.Dequeue();
                        writingSince = times.Dequeue();
                        queued -= f.Length;
                    }
                    Stream.Write(f, 0, f.Length);
                    lock (qlock) { writingSince = 0; }
                }
            }
            catch { Close(); }
        }

        public void Close()
        {
            lock (qlock)
            {
                if (closed) return;
                closed = true;
                queue.Clear();
                times.Clear();
                queued = 0;
                Monitor.PulseAll(qlock);
            }
            try { Client.Close(); } catch { }
        }
    }

    public static class Server
    {
        public static string WebRoot;
        public static string HostKey;
        public static int Port;
        public static string Password = "";   // leer = kein Passwort fuer Zuschauer
        public static string StopCode = "";   // Code fuer den "Stream beenden"-Knopf in Discord (leer = Knopf aus)
        public static volatile bool RemoteStop;
        public static string RemoteStopBy = "";

        // Stopp-Code pruefen: streng begrenzt (5 Fehlversuche pro Absender, 15 insgesamt, je 10 Minuten)
        private static readonly Dictionary<string, int[]> stopFails = new Dictionary<string, int[]>();
        public static int CheckStop(string code, string ip)
        {
            if (string.IsNullOrEmpty(StopCode)) return 3;
            int now = (int)(clock.ElapsedMilliseconds / 1000);
            lock (stopFails)
            {
                foreach (var k in new List<string>(stopFails.Keys)) if (now - stopFails[k][1] > 600) stopFails.Remove(k);
                int total = 0; foreach (var v in stopFails.Values) total += v[0];
                int[] f; stopFails.TryGetValue(ip, out f);
                if ((f != null && f[0] >= 5) || total >= 15) return 2;
                if (code == StopCode) return 0;
                if (f == null) { f = new int[] { 0, now }; stopFails[ip] = f; }
                f[0]++;
                return f[0] >= 5 ? 2 : 1;
            }
        }

        // Schutz gegen Durchprobieren: nach 8 Fehlversuchen 10 Minuten Sperre (pro Absender-IP)
        private static readonly Dictionary<string, int[]> failures = new Dictionary<string, int[]>();

        // 0 = ok, 1 = falsch, 2 = gesperrt
        public static int CheckPassword(string pw, string ip)
        {
            if (string.IsNullOrEmpty(Password)) return 0;
            int now = (int)(clock.ElapsedMilliseconds / 1000);
            lock (failures)
            {
                int[] f;
                if (failures.TryGetValue(ip, out f) && now - f[1] > 600) { failures.Remove(ip); f = null; }
                // ohne echte IP (Ersatz-Tunnel) teilen sich alle Zuschauer einen Zaehler: dann grosszuegiger
                int limit = ip == "extern" ? 30 : 8;
                if (f != null && f[0] >= limit) return 2;
                if (pw == Password) return 0;
                if (string.IsNullOrEmpty(pw)) return 1;   // leere Abfrage zaehlt nicht als Versuch
                if (f == null) { f = new int[] { 0, now }; failures[ip] = f; }
                f[0]++;
                if (f[0] == limit) Log("Zu viele falsche Passwoerter von " + ip + " - 10 Minuten gesperrt.");
                return f[0] >= limit ? 2 : 1;
            }
        }

        private static string publicUrl;
        private static TcpListener listener;
        private static readonly object lk = new object();
        private static readonly List<Conn> viewers = new List<Conn>();
        private static readonly Dictionary<string, Conn> hosts = new Dictionary<string, Conn>();
        private static readonly Dictionary<int, Conn> owner = new Dictionary<int, Conn>();
        private static string lastTracks;
        private static string hostAllTracks;
        private static int nextId = 1;
        private static readonly Dictionary<int, long> lastKeyReq = new Dictionary<int, long>();
        private static readonly Stopwatch clock = Stopwatch.StartNew();

        // Ab hier werden Videobilder fuer langsame Zuschauer verworfen (bis zum naechsten Keyframe):
        // lieber kurz springen als immer weiter hinterherhinken.
        private const long VideoQueueLimit = 1024 * 1024;
        private const long VideoMaxAgeMs = 300;
        private const long AudioQueueLimit = 2 * 1024 * 1024;
        private const long AudioMaxAgeMs = 800;

        public static int Start(string webRoot, int preferredPort)
        {
            WebRoot = webRoot;
            byte[] rnd = new byte[16];
            using (var rng = RandomNumberGenerator.Create()) rng.GetBytes(rnd);
            HostKey = BitConverter.ToString(rnd).Replace("-", "").ToLowerInvariant();

            for (int p = preferredPort; p < preferredPort + 50; p++)
            {
                try
                {
                    var l = new TcpListener(IPAddress.Loopback, p);
                    l.Start();
                    listener = l;
                    Port = p;
                    break;
                }
                catch (SocketException) { }
            }
            if (listener == null) throw new Exception("Kein freier Port gefunden.");

            var t = new Thread(AcceptLoop);
            t.IsBackground = true;
            t.Start();
            return Port;
        }

        public static int ViewerCount { get { lock (lk) { return viewers.Count; } } }
        public static bool HostOnline { get { lock (lk) { return hosts.Count > 0; } } }

        // Neuer Link ist bereit: Zuschauer, die noch ueber den alten Link schauen, wechseln automatisch
        public static void AnnounceMove(string url)
        {
            Conn[] vs;
            lock (lk) { vs = viewers.ToArray(); }
            foreach (var v in vs) SendJson(v, new Dictionary<string, object> { { "t", "moved" }, { "url", url } });
        }

        public static void SetPublicUrl(string url)
        {
            Conn[] hs;
            lock (lk) { publicUrl = url; hs = new List<Conn>(hosts.Values).ToArray(); }
            foreach (var h in hs) SendJson(h, new Dictionary<string, object> { { "t", "url" }, { "url", url } });
        }

        private static void AcceptLoop()
        {
            while (true)
            {
                try
                {
                    TcpClient c = listener.AcceptTcpClient();
                    var t = new Thread(HandleClient);
                    t.IsBackground = true;
                    t.Start(c);
                }
                catch { Thread.Sleep(50); }
            }
        }

        // ---------------------------------------------------------------- HTTP

        private static void HandleClient(object o)
        {
            TcpClient c = (TcpClient)o;
            try
            {
                c.NoDelay = true;
                c.SendBufferSize = 128 * 1024;
                c.SendTimeout = 20000;   // tote Verbindungen nach 20 s aufraeumen
                NetworkStream s = c.GetStream();
                byte[] buf = new byte[16384];
                int len = 0, end = -1;
                s.ReadTimeout = 15000;
                while (end < 0)
                {
                    if (len >= buf.Length) { c.Close(); return; }
                    int n = s.Read(buf, len, buf.Length - len);
                    if (n <= 0) { c.Close(); return; }
                    len += n;
                    end = FindHeaderEnd(buf, len);
                }
                s.ReadTimeout = Timeout.Infinite;

                string head = Encoding.ASCII.GetString(buf, 0, end);
                string[] lines = head.Split(new[] { "\r\n" }, StringSplitOptions.None);
                string[] rl = lines[0].Split(' ');
                if (rl.Length < 2) { c.Close(); return; }
                string method = rl[0];
                string target = rl[1];
                var headers = new Dictionary<string, string>();
                for (int i = 1; i < lines.Length; i++)
                {
                    int ci = lines[i].IndexOf(':');
                    if (ci > 0) headers[lines[i].Substring(0, ci).Trim().ToLowerInvariant()] = lines[i].Substring(ci + 1).Trim();
                }
                string path = target, qs = "";
                int qi = target.IndexOf('?');
                if (qi >= 0) { path = target.Substring(0, qi); qs = target.Substring(qi + 1); }
                var query = ParseQuery(qs);

                // Anfragen ueber einen Tunnel (Cloudflare oder localhost.run) erkennt man an den Cloudflare-Headern
                // bzw. am Hostnamen - lokal heisst der Host immer localhost/127.0.0.1.
                string hostHdr;
                headers.TryGetValue("host", out hostHdr);
                hostHdr = (hostHdr ?? "").ToLowerInvariant();
                bool localHost = hostHdr.StartsWith("localhost") || hostHdr.StartsWith("127.0.0.1") || hostHdr.StartsWith("[::1]");
                bool viaTunnel = headers.ContainsKey("cf-connecting-ip") || headers.ContainsKey("cf-ray") || headers.ContainsKey("cdn-loop") || !localHost;
                string clientIp, xff;
                if (!headers.TryGetValue("cf-connecting-ip", out clientIp))
                {
                    if (headers.TryGetValue("x-forwarded-for", out xff) && xff.Length > 0) clientIp = xff.Split(',')[0].Trim();
                    else clientIp = viaTunnel ? "extern" : "lokal";
                }
                string givenPw = query.ContainsKey("pw") ? query["pw"] : "";

                string upgrade;
                if (headers.TryGetValue("upgrade", out upgrade) && upgrade.ToLowerInvariant() == "websocket" && path == "/ws")
                {
                    string role = query.ContainsKey("role") ? query["role"] : "viewer";
                    if (role == "host")
                    {
                        string key;
                        if (viaTunnel || !query.TryGetValue("key", out key) || key != HostKey)
                        {
                            WriteSimple(s, 403, "Forbidden", "text/plain", Encoding.UTF8.GetBytes("Nur lokal erlaubt."));
                            c.Close();
                            return;
                        }
                    }
                    else
                    {
                        role = "viewer";
                        if (CheckPassword(givenPw, clientIp) != 0)
                        {
                            WriteSimple(s, 403, "Forbidden", "text/plain", Encoding.UTF8.GetBytes("Passwort falsch."));
                            c.Close();
                            return;
                        }
                    }
                    string slot = query.ContainsKey("slot") ? Regex.Replace(query["slot"], "[^a-z0-9]", "") : "main";
                    if (slot.Length == 0 || slot.Length > 10) slot = "main";

                    string wsKey;
                    if (!headers.TryGetValue("sec-websocket-key", out wsKey)) { c.Close(); return; }
                    string accept;
                    using (var sha = SHA1.Create())
                        accept = Convert.ToBase64String(sha.ComputeHash(Encoding.ASCII.GetBytes(wsKey + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")));
                    byte[] resp = Encoding.ASCII.GetBytes("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: " + accept + "\r\n\r\n");
                    s.Write(resp, 0, resp.Length);
                    RunWebSocket(c, s, role, slot);
                    return;
                }

                if (method != "GET" && method != "HEAD") { WriteSimple(s, 405, "Method Not Allowed", "text/plain", new byte[0]); c.Close(); return; }

                string file = null, ctype = "text/html; charset=utf-8";
                if (path == "/" || path == "/index.html" || path == "/watch") file = "viewer.html";
                else if (path == "/host" && !viaTunnel) file = "host.html";
                else if (path == "/auth")
                {
                    // Antwort fuer die Zuschauer-Seite: 200 = ok / kein Passwort noetig, 401 = falsch, 429 = gesperrt
                    int r = CheckPassword(givenPw, clientIp);
                    if (r == 0) WriteSimple(s, 200, "OK", "text/plain", Encoding.UTF8.GetBytes("ok"), -1, true);
                    else if (r == 1) WriteSimple(s, 401, "Unauthorized", "text/plain", Encoding.UTF8.GetBytes("falsch"), -1, true);
                    else WriteSimple(s, 429, "Too Many Requests", "text/plain", Encoding.UTF8.GetBytes("gesperrt"), -1, true);
                    c.Close();
                    return;
                }
                else if (path == "/stop") file = "stop.html";
                else if (path == "/stopnow")
                {
                    // "Stream beenden"-Knopf aus Discord: 200 = wird beendet, 401 = Code falsch, 429 = gesperrt, 404 = Knopf aus
                    string code = query.ContainsKey("code") ? query["code"].Trim() : "";
                    int r = CheckStop(code, clientIp);
                    if (r == 0)
                    {
                        string by = query.ContainsKey("n") ? Regex.Replace(query["n"], @"[^\p{L}\p{N} ._-]", "").Trim() : "";
                        RemoteStopBy = by.Length > 32 ? by.Substring(0, 32) : by;
                        RemoteStop = true;
                        Log("Stream wird ueber den Discord-Knopf beendet" + (RemoteStopBy.Length > 0 ? " (von " + RemoteStopBy + ")" : "") + ".");
                        WriteSimple(s, 200, "OK", "text/plain", Encoding.UTF8.GetBytes("ok"));
                    }
                    else if (r == 1) WriteSimple(s, 401, "Unauthorized", "text/plain", Encoding.UTF8.GetBytes("falsch"));
                    else if (r == 2) WriteSimple(s, 429, "Too Many Requests", "text/plain", Encoding.UTF8.GetBytes("gesperrt"));
                    else WriteSimple(s, 404, "Not Found", "text/plain", Encoding.UTF8.GetBytes("aus"));
                    c.Close();
                    return;
                }
                else if (path == "/favicon.ico") { WriteSimple(s, 204, "No Content", "text/plain", new byte[0]); c.Close(); return; }

                if (file == null) { WriteSimple(s, 404, "Not Found", "text/plain; charset=utf-8", Encoding.UTF8.GetBytes("Nicht gefunden")); c.Close(); return; }
                byte[] body = File.ReadAllBytes(Path.Combine(WebRoot, file));
                WriteSimple(s, 200, "OK", ctype, method == "HEAD" ? null : body, body.Length);
                c.Close();
            }
            catch
            {
                try { c.Close(); } catch { }
            }
        }

        private static void WriteSimple(Stream s, int code, string text, string ctype, byte[] body, int length = -1, bool cors = false)
        {
            if (length < 0) length = body == null ? 0 : body.Length;
            string h = "HTTP/1.1 " + code + " " + text + "\r\nContent-Type: " + ctype + "\r\nContent-Length: " + length +
                       (cors ? "\r\nAccess-Control-Allow-Origin: *" : "") +
                       "\r\nCache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\nConnection: close\r\n\r\n";
            byte[] hb = Encoding.ASCII.GetBytes(h);
            s.Write(hb, 0, hb.Length);
            if (body != null && body.Length > 0) s.Write(body, 0, body.Length);
            s.Flush();
        }

        private static int FindHeaderEnd(byte[] b, int len)
        {
            for (int i = 3; i < len; i++)
                if (b[i - 3] == 13 && b[i - 2] == 10 && b[i - 1] == 13 && b[i] == 10) return i - 3;
            return -1;
        }

        private static Dictionary<string, string> ParseQuery(string qs)
        {
            var d = new Dictionary<string, string>();
            foreach (string part in qs.Split('&'))
            {
                if (part.Length == 0) continue;
                int e = part.IndexOf('=');
                try
                {
                    if (e < 0) d[Uri.UnescapeDataString(part)] = "";
                    else d[Uri.UnescapeDataString(part.Substring(0, e))] = Uri.UnescapeDataString(part.Substring(e + 1).Replace('+', ' '));
                }
                catch { }
            }
            return d;
        }

        // ---------------------------------------------------------------- WebSocket

        private static void RunWebSocket(TcpClient client, NetworkStream s, string role, string slot)
        {
            var c = new Conn();
            c.Slot = slot;
            c.Client = client;
            c.Stream = s;
            c.Role = role;
            var sender = new Thread(c.SenderLoop);
            sender.IsBackground = true;
            sender.Start();

            Register(c);
            try { ReadLoop(c); }
            catch { }
            finally
            {
                c.Close();
                Unregister(c);
            }
        }

        private static void ReadExact(Stream s, byte[] b, int off, int count)
        {
            while (count > 0)
            {
                int n = s.Read(b, off, count);
                if (n <= 0) throw new IOException("closed");
                off += n;
                count -= n;
            }
        }

        private static void ReadLoop(Conn c)
        {
            NetworkStream s = c.Stream;
            int maxMsg = c.Role == "host" ? 32 * 1024 * 1024 : 64 * 1024;
            byte[] hdr = new byte[8];
            byte[] mask = new byte[4];
            MemoryStream frag = null;
            int fragOp = 0;
            while (!c.Closed)
            {
                ReadExact(s, hdr, 0, 2);
                bool fin = (hdr[0] & 0x80) != 0;
                int op = hdr[0] & 0x0F;
                bool masked = (hdr[1] & 0x80) != 0;
                long plen = hdr[1] & 0x7F;
                if (plen == 126) { ReadExact(s, hdr, 0, 2); plen = (hdr[0] << 8) | hdr[1]; }
                else if (plen == 127)
                {
                    ReadExact(s, hdr, 0, 8);
                    plen = 0;
                    for (int i = 0; i < 8; i++) plen = (plen << 8) | hdr[i];
                }
                if (plen < 0 || plen > maxMsg) throw new IOException("too big");
                if (masked) ReadExact(s, mask, 0, 4);
                byte[] payload = new byte[plen];
                ReadExact(s, payload, 0, (int)plen);
                if (masked) for (int i = 0; i < payload.Length; i++) payload[i] ^= mask[i & 3];

                if (op == 8) { c.Enqueue(Frame(8, new byte[0])); Thread.Sleep(50); return; }
                if (op == 9) { c.Enqueue(Frame(10, payload)); continue; }
                if (op == 10) continue;
                if (op == 0)
                {
                    if (frag == null) throw new IOException("bad continuation");
                    frag.Write(payload, 0, payload.Length);
                    if (frag.Length > maxMsg) throw new IOException("too big");
                    if (!fin) continue;
                    payload = frag.ToArray();
                    op = fragOp;
                    frag = null;
                }
                else if (!fin)
                {
                    frag = new MemoryStream();
                    frag.Write(payload, 0, payload.Length);
                    fragOp = op;
                    continue;
                }

                if (op == 1) OnText(c, Encoding.UTF8.GetString(payload));
                else if (op == 2 && c.Role == "host") OnBinary(payload);
            }
        }

        public static byte[] Frame(int op, byte[] data)
        {
            int count = data.Length;
            int hl = count < 126 ? 2 : (count < 65536 ? 4 : 10);
            byte[] f = new byte[hl + count];
            f[0] = (byte)(0x80 | op);
            if (count < 126) f[1] = (byte)count;
            else if (count < 65536) { f[1] = 126; f[2] = (byte)(count >> 8); f[3] = (byte)count; }
            else
            {
                f[1] = 127;
                long L = count;
                for (int i = 0; i < 8; i++) f[2 + i] = (byte)(L >> (56 - 8 * i));
            }
            Buffer.BlockCopy(data, 0, f, hl, count);
            return f;
        }

        private static void SendText(Conn c, string text)
        {
            if (c == null) return;
            c.Enqueue(Frame(1, Encoding.UTF8.GetBytes(text)));
        }

        private static void SendJson(Conn c, object o)
        {
            SendText(c, new JavaScriptSerializer().Serialize(o));
        }

        // ---------------------------------------------------------------- Logik
        // Es kann mehrere Streamer-Seiten geben (je eine pro Monitor + eine fuer Desktop-Ton).
        // Jede hat einen eigenen "slot" und eigene Spur-IDs; der Server fuegt ihre Spuren zusammen.

        private static int SlotOrder(string slot)
        {
            if (slot == "main") return 0;
            int n;
            if (int.TryParse(slot, out n)) return n;
            return 1000;
        }

        private static void Register(Conn c)
        {
            Conn oldHost = null;
            lock (lk)
            {
                c.Id = nextId++;
                if (c.Role == "host")
                {
                    hosts.TryGetValue(c.Slot, out oldHost);
                    hosts[c.Slot] = c;
                }
                else viewers.Add(c);
            }
            if (oldHost != null) oldHost.Close();

            if (c.Role == "host")
            {
                Log(c.Slot == "main" ? "Streamer-Seite verbunden." : (c.Slot == "audio" ? "Desktop-Ton-Erfassung verbunden." : "Erfassung Monitor " + c.Slot + " verbunden."));
                SendJson(c, new Dictionary<string, object> { { "t", "url" }, { "url", publicUrl } });
                SendHostState();
                string all;
                lock (lk) { all = hostAllTracks; }
                if (all != null) SendText(c, all);
            }
            else
            {
                string tracks;
                lock (lk) { tracks = lastTracks; }
                SendJson(c, new Dictionary<string, object> { { "t", "welcome" }, { "id", c.Id } });
                if (tracks != null) SendText(c, tracks);
                else SendJson(c, new Dictionary<string, object> { { "t", "offline" } });
                BroadcastCount();
                SendHostState();
            }
        }

        private static void Unregister(Conn c)
        {
            bool wasHost = false;
            lock (lk)
            {
                if (c.Role == "host")
                {
                    Conn cur;
                    if (hosts.TryGetValue(c.Slot, out cur) && cur == c) { hosts.Remove(c.Slot); wasHost = true; }
                }
                else viewers.Remove(c);
            }
            if (wasHost)
            {
                Log(c.Slot == "main" ? "Streamer-Seite getrennt." : "Erfassung " + c.Slot + " getrennt.");
                RebuildTracks();
            }
            else if (c.Role == "viewer")
            {
                if (c.Name.Length > 0) Log("Zuschauer weg: " + c.Name);
                BroadcastCount();
                SendHostState();
            }
        }

        // Spuren aller Streamer-Seiten zusammenfuegen und an alle verteilen
        private static void RebuildTracks()
        {
            string forViewers = null, forHosts = null;
            Conn[] hs;
            lock (lk)
            {
                hs = new List<Conn>(hosts.Values).ToArray();
                Array.Sort(hs, (a, b) => SlotOrder(a.Slot).CompareTo(SlotOrder(b.Slot)));
                owner.Clear();
                var all = new List<object>();
                string name = "";
                foreach (var h in hs)
                {
                    if (h.HostName.Length > 0 && (name.Length == 0 || h.Slot == "main")) name = h.HostName;
                    if (h.HostTracks == null) continue;
                    foreach (var o in h.HostTracks)
                    {
                        var d = o as Dictionary<string, object>;
                        if (d == null || !d.ContainsKey("id")) continue;
                        int id = ToInt(d["id"]);
                        if (id < 0 || id > 255 || owner.ContainsKey(id)) continue;
                        owner[id] = h;
                        all.Add(d);
                    }
                }
                var ser = new JavaScriptSerializer();
                if (hs.Length == 0) { lastTracks = null; hostAllTracks = null; }
                else
                {
                    lastTracks = ser.Serialize(new Dictionary<string, object> { { "t", "tracks" }, { "name", name }, { "tracks", all } });
                    hostAllTracks = ser.Serialize(new Dictionary<string, object> { { "t", "all" }, { "tracks", all } });
                }
                forViewers = lastTracks;
                forHosts = hostAllTracks;
            }
            BroadcastAll(forViewers ?? "{\"t\":\"offline\"}");
            if (forHosts != null) foreach (var h in hs) SendText(h, forHosts);
        }

        private static void BroadcastAll(string text)
        {
            Conn[] vs;
            lock (lk) { vs = viewers.ToArray(); }
            byte[] f = Frame(1, Encoding.UTF8.GetBytes(text));
            foreach (var v in vs) v.Enqueue(f);
        }

        private static void BroadcastCount()
        {
            int n;
            lock (lk) { n = viewers.Count; }
            BroadcastAll("{\"t\":\"count\",\"n\":" + n + "}");
        }

        private static void SendHostState()
        {
            Conn[] hs;
            var list = new List<object>();
            lock (lk)
            {
                hs = new List<Conn>(hosts.Values).ToArray();
                if (hs.Length == 0) return;
                foreach (var v in viewers)
                {
                    var subs = new List<int>(v.Subs);
                    list.Add(new Dictionary<string, object> { { "id", v.Id }, { "name", v.Name }, { "subs", subs } });
                }
            }
            string msg = new JavaScriptSerializer().Serialize(new Dictionary<string, object> { { "t", "state" }, { "viewers", list } });
            foreach (var h in hs) SendText(h, msg);
        }

        private static void RequestKey(int track)
        {
            Conn h;
            lock (lk)
            {
                owner.TryGetValue(track, out h);
                long now = clock.ElapsedMilliseconds;
                long last;
                if (lastKeyReq.TryGetValue(track, out last) && now - last < 500) return;
                lastKeyReq[track] = now;
            }
            if (h != null) SendText(h, "{\"t\":\"key\",\"track\":" + track + "}");
        }

        private static int ToInt(object o)
        {
            try { return Convert.ToInt32(o); } catch { return -1; }
        }

        private static void OnText(Conn c, string text)
        {
            Dictionary<string, object> d;
            try { d = new JavaScriptSerializer().DeserializeObject(text) as Dictionary<string, object>; }
            catch { return; }
            if (d == null || !d.ContainsKey("t")) return;
            string t = d["t"] as string;
            if (t == "ping") { SendText(c, "{\"t\":\"pong\",\"ts\":" + new JavaScriptSerializer().Serialize(d.ContainsKey("ts") ? d["ts"] : 0) + "}"); return; }

            if (c.Role == "host")
            {
                if (t == "tracks")
                {
                    c.HostTracks = d.ContainsKey("tracks") ? d["tracks"] as object[] : null;
                    string nm = d.ContainsKey("name") ? d["name"] as string : null;
                    c.HostName = (nm ?? "").Trim();
                    if (c.HostName.Length > 32) c.HostName = c.HostName.Substring(0, 32);
                    RebuildTracks();
                }
                return;
            }

            // Zuschauer
            if (t == "hello")
            {
                string name = (d.ContainsKey("name") ? d["name"] as string : null) ?? "";
                name = name.Trim();
                if (name.Length > 32) name = name.Substring(0, 32);
                if (name.Length == 0) name = "Zuschauer " + c.Id;
                bool first = c.Name.Length == 0;
                c.Name = name;
                if (first) Log("Zuschauer da: " + name);
                SendHostState();
            }
            else if (t == "sub")
            {
                var added = new List<int>();
                object[] arr = d.ContainsKey("tracks") ? d["tracks"] as object[] : null;
                lock (lk)
                {
                    var now = new HashSet<int>();
                    if (arr != null) foreach (var o in arr) { int id = ToInt(o); if (id >= 0 && id < 256 && now.Count < 16) now.Add(id); }
                    foreach (int id in now) if (!c.Subs.Contains(id)) { added.Add(id); c.WaitKey.Add(id); c.KeyAsked.Add(id); }
                    c.Subs = now;
                    c.WaitKey.IntersectWith(now);
                }
                foreach (int id in added) RequestKey(id);
                SendHostState();
            }
            else if (t == "key")
            {
                int id = d.ContainsKey("track") ? ToInt(d["track"]) : -1;
                if (id < 0) return;
                lock (lk) { if (c.Subs.Contains(id)) c.WaitKey.Add(id); else return; }
                RequestKey(id);
            }
        }

        // Paketformat vom Streamer: [Spur-ID][Flags: 1=Keyframe, 2=Video][8 Byte Zeitstempel][Daten]
        private static void OnBinary(byte[] payload)
        {
            if (payload.Length < 10) return;
            int track = payload[0];
            int flags = payload[1];
            bool key = (flags & 1) != 0;
            bool video = (flags & 2) != 0;
            byte[] frame = null;
            bool needKey = false;
            List<Conn> slow = null;
            long nowMs = Conn.NowMs;
            lock (lk)
            {
                foreach (var v in viewers)
                {
                    if (!v.Subs.Contains(track)) continue;
                    long q = v.QueuedBytes;
                    if (video)
                    {
                        long age = v.AgeMs;
                        bool jammed = q > VideoQueueLimit || age > VideoMaxAgeMs;
                        if (v.WaitKey.Contains(track))
                        {
                            if (!key || jammed)
                            {
                                // Leitung wieder frei: sofort ein frisches Vollbild anfordern (einmal)
                                if (!jammed && !v.KeyAsked.Contains(track)) { v.KeyAsked.Add(track); needKey = true; }
                                continue;
                            }
                            v.WaitKey.Remove(track);
                            v.KeyAsked.Remove(track);
                        }
                        else if (jammed)
                        {
                            // Zuschauer kommt nicht hinterher: bis zum naechsten Keyframe ueberspringen
                            v.WaitKey.Add(track);
                            v.KeyAsked.Remove(track);
                            if (nowMs - v.LastSlow > 1000)
                            {
                                v.LastSlow = nowMs;
                                if (slow == null) slow = new List<Conn>();
                                slow.Add(v);
                            }
                            continue;
                        }
                    }
                    else if (q > AudioQueueLimit || v.AgeMs > AudioMaxAgeMs) continue;

                    if (frame == null) frame = Frame(2, payload);
                    v.Enqueue(frame);
                }
            }
            if (needKey) RequestKey(track);
            // dem Zuschauer Bescheid geben: er schaltet dann ggf. automatisch auf die sparsame Qualitaet
            if (slow != null) foreach (var v in slow) SendText(v, "{\"t\":\"slow\",\"track\":" + track + "}");
        }

        public static void Log(string msg)
        {
            try { Console.WriteLine("  [" + DateTime.Now.ToString("HH:mm:ss") + "] " + msg); } catch { }
        }
    }

    // Alle gestarteten Programme haengen an diesem Job: schliesst man das schwarze Fenster, beendet Windows sie mit.
    public static class Jobs
    {
        [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
        private static extern IntPtr CreateJobObject(IntPtr attrs, string name);
        [DllImport("kernel32.dll")]
        private static extern bool SetInformationJobObject(IntPtr job, int infoClass, IntPtr info, uint len);
        [DllImport("kernel32.dll")]
        private static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);

        [StructLayout(LayoutKind.Sequential)]
        private struct BasicLimit
        {
            public long PerProcessUserTimeLimit;
            public long PerJobUserTimeLimit;
            public uint LimitFlags;
            public UIntPtr MinimumWorkingSetSize;
            public UIntPtr MaximumWorkingSetSize;
            public uint ActiveProcessLimit;
            public UIntPtr Affinity;
            public uint PriorityClass;
            public uint SchedulingClass;
        }
        [StructLayout(LayoutKind.Sequential)]
        private struct IoCounters
        {
            public ulong a, b, c, d, e, f;
        }
        [StructLayout(LayoutKind.Sequential)]
        private struct ExtendedLimit
        {
            public BasicLimit Basic;
            public IoCounters Io;
            public UIntPtr ProcessMemoryLimit;
            public UIntPtr JobMemoryLimit;
            public UIntPtr PeakProcessMemoryUsed;
            public UIntPtr PeakJobMemoryUsed;
        }

        private static IntPtr job = IntPtr.Zero;

        public static void Add(Process p)
        {
            lock (typeof(Jobs))
            {
                if (job == IntPtr.Zero)
                {
                    job = CreateJobObject(IntPtr.Zero, null);
                    var info = new ExtendedLimit();
                    info.Basic.LimitFlags = 0x2000 | 0x800; // KILL_ON_JOB_CLOSE | BREAKAWAY_OK (Browser-Sandbox darf eigene Jobs anlegen)
                    int len = Marshal.SizeOf(typeof(ExtendedLimit));
                    IntPtr ptr = Marshal.AllocHGlobal(len);
                    Marshal.StructureToPtr(info, ptr, false);
                    SetInformationJobObject(job, 9, ptr, (uint)len);
                    Marshal.FreeHGlobal(ptr);
                }
            }
            try { AssignProcessToJobObject(job, p.Handle); } catch { }
        }
    }

    // Haelt die Browser-Fenster aus dem Bild: Erfassungsfenster und "...teilt Ihren Bildschirm"-Leisten werden versteckt,
    // das Hauptfenster einmal minimiert.
    public static class Win
    {
        private delegate bool EnumProc(IntPtr h, IntPtr l);
        [DllImport("user32.dll")] private static extern bool EnumWindows(EnumProc f, IntPtr l);
        [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
        [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr h);
        [DllImport("user32.dll")] private static extern bool IsIconic(IntPtr h);
        [DllImport("user32.dll")] private static extern bool ShowWindow(IntPtr h, int cmd);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern int GetClassName(IntPtr h, StringBuilder s, int n);

        private static readonly Dictionary<int, string> watched = new Dictionary<int, string>();
        private static readonly HashSet<IntPtr> done = new HashSet<IntPtr>();
        private static Thread thread, hookThread;

        // Ereignis "Fenster wird sichtbar": versteckt neue Browserfenster sofort (kein Aufblitzen in der Taskleiste)
        private delegate void WinEventProc(IntPtr hook, uint ev, IntPtr h, int idObj, int idChild, uint thread, uint time);
        [DllImport("user32.dll")] private static extern IntPtr SetWinEventHook(uint min, uint max, IntPtr mod, WinEventProc proc, uint pid, uint tid, uint flags);
        [DllImport("user32.dll")] private static extern int GetMessage(out MSG m, IntPtr h, uint min, uint max);
        [DllImport("user32.dll")] private static extern IntPtr GetAncestor(IntPtr h, uint flags);
        [StructLayout(LayoutKind.Sequential)] private struct MSG { public IntPtr h; public uint msg; public IntPtr w, l; public uint time; public int x, y; }
        private static WinEventProc hookProc;

        private static void HookLoop()
        {
            hookProc = (hook, ev, h, idObj, idChild, tid, time) =>
            {
                try
                {
                    if (idObj != 0 || h == IntPtr.Zero || GetAncestor(h, 2) != h) return;   // nur Hauptfenster
                    uint pid;
                    GetWindowThreadProcessId(h, out pid);
                    string mode;
                    lock (watched) { if (!watched.TryGetValue((int)pid, out mode)) return; }
                    if (mode == "hide") { ShowWindow(h, 0); return; }
                    var sb = new StringBuilder(300);
                    GetWindowText(h, sb, 300);
                    string title = sb.ToString();
                    if (title.IndexOf("sharing", StringComparison.OrdinalIgnoreCase) >= 0 || title.IndexOf("teilt", StringComparison.OrdinalIgnoreCase) >= 0) ShowWindow(h, 0);
                }
                catch { }
            };
            // EVENT_OBJECT_CREATE (0x8000) .. EVENT_OBJECT_SHOW (0x8002), WINEVENT_OUTOFCONTEXT
            SetWinEventHook(0x8000, 0x8002, IntPtr.Zero, hookProc, 0, 0, 0);
            MSG m;
            while (GetMessage(out m, IntPtr.Zero, 0, 0) > 0) { }
        }

        public static void Watch(int pid, string mode)
        {
            lock (watched)
            {
                watched[pid] = mode;
                if (thread == null)
                {
                    thread = new Thread(Loop);
                    thread.IsBackground = true;
                    thread.Start();
                    hookThread = new Thread(HookLoop);
                    hookThread.IsBackground = true;
                    hookThread.Start();
                }
            }
        }

        private static void Loop()
        {
            while (true)
            {
                try { Tick(); } catch { }
                Thread.Sleep(150);
            }
        }

        private static void Tick()
        {
            Dictionary<int, string> w;
            lock (watched) { w = new Dictionary<int, string>(watched); }
            EnumWindows((h, l) =>
            {
                uint pid;
                GetWindowThreadProcessId(h, out pid);
                string mode;
                if (!w.TryGetValue((int)pid, out mode) || !IsWindowVisible(h)) return true;
                var sb = new StringBuilder(300);
                GetWindowText(h, sb, 300);
                string title = sb.ToString();
                var cb = new StringBuilder(100);
                GetClassName(h, cb, 100);
                bool shareBar = title.IndexOf("sharing", StringComparison.OrdinalIgnoreCase) >= 0 || title.IndexOf("teilt", StringComparison.OrdinalIgnoreCase) >= 0;
                if (mode == "hide" || shareBar) ShowWindow(h, 0); // SW_HIDE
                else if (mode == "min" && cb.ToString() == "Chrome_WidgetWin_1" && title.Length > 0 && !done.Contains(h))
                {
                    done.Add(h);
                    if (!IsIconic(h)) ShowWindow(h, 7); // SW_SHOWMINNOACTIVE
                }
                return true;
            }, IntPtr.Zero);
        }
    }

    // ==================================================================== Discord-Bot
    // Schickt den Link per Bot in den Discord-Server und markiert die Nachricht beim Beenden als "beendet".
    public static class Discord
    {
        public static string Token = "", Guild = "", Channel = "", Password = "", StateFile = "";
        public static string Webhook = "";                       // Alternative zum Bot (fuer Freunde: kann nur in einen Kanal posten)
        public static string StreamerName = "", Device = "", Ip = "";
        public static string LastError = "", ChannelName = "";
        private static string msgChannel, msgId;
        private static readonly object dlk = new object();

        private delegate bool CtrlHandler(int type);
        private static CtrlHandler handler;
        [DllImport("kernel32.dll")] private static extern bool SetConsoleCtrlHandler(CtrlHandler h, bool add);

        public static bool Enabled { get { return (Token.Length > 0 && Guild.Length > 0) || UseWebhook; } }
        private static bool UseWebhook { get { return Webhook.StartsWith("https://") && Webhook.Contains("/api/webhooks/"); } }
        private static string Who { get { return StreamerName.Length > 0 ? StreamerName : "Jemand"; } }

        // Nachricht neu posten bzw. bearbeiten - ueber den Bot oder den Webhook
        private static string Post(string channel, Dictionary<string, object> body)
        {
            if (channel == "webhook")
            {
                body["username"] = "Stream · " + Who;
                var m = (Dictionary<string, object>)Api("POST", Webhook.TrimEnd('/') + "?wait=true&with_components=true", body, 10000);
                return Convert.ToString(m["id"]);
            }
            var r = (Dictionary<string, object>)Api("POST", "/channels/" + channel + "/messages", body, 10000);
            return Convert.ToString(r["id"]);
        }
        private static void Patch(string channel, string id, Dictionary<string, object> body, int timeoutMs)
        {
            if (channel == "webhook") Api("PATCH", Webhook.TrimEnd('/') + "/messages/" + id + "?with_components=true", body, timeoutMs);
            else Api("PATCH", "/channels/" + channel + "/messages/" + id, body, timeoutMs);
        }

        private static object Api(string method, string path, object body, int timeoutMs)
        {
            for (int attempt = 0; attempt < 3; attempt++)
            {
                bool full = path.StartsWith("https://");   // Webhook-Adresse: braucht keinen Bot-Token
                var req = (HttpWebRequest)WebRequest.Create(full ? path : "https://discord.com/api/v10" + path);
                req.Method = method;
                req.Timeout = timeoutMs; req.ReadWriteTimeout = timeoutMs;
                req.UserAgent = "DiscordBot (https://localhost, 1.0)";
                if (!full) req.Headers["Authorization"] = "Bot " + Token;
                if (body != null)
                {
                    byte[] b = Encoding.UTF8.GetBytes(new JavaScriptSerializer().Serialize(body));
                    req.ContentType = "application/json";
                    req.ContentLength = b.Length;
                    using (var rs = req.GetRequestStream()) rs.Write(b, 0, b.Length);
                }
                try
                {
                    using (var resp = (HttpWebResponse)req.GetResponse())
                    using (var sr = new StreamReader(resp.GetResponseStream(), Encoding.UTF8))
                    {
                        string txt = sr.ReadToEnd();
                        return txt.Length > 0 ? new JavaScriptSerializer().DeserializeObject(txt) : null;
                    }
                }
                catch (WebException ex)
                {
                    var r = ex.Response as HttpWebResponse;
                    if (r == null) throw;
                    string txt = "";
                    try { using (var sr = new StreamReader(r.GetResponseStream(), Encoding.UTF8)) txt = sr.ReadToEnd(); } catch { }
                    if ((int)r.StatusCode == 429 && attempt < 2)
                    {
                        double wait = 1;
                        try { var d = (Dictionary<string, object>)new JavaScriptSerializer().DeserializeObject(txt); wait = Convert.ToDouble(d["retry_after"]); } catch { }
                        Thread.Sleep((int)Math.Min(5000, wait * 1000 + 100));
                        continue;
                    }
                    throw new Exception("Discord " + (int)r.StatusCode + ": " + txt);
                }
            }
            throw new Exception("Discord: zu viele Anfragen");
        }

        private static Dictionary<string, object> Embed(string title, string desc, int color)
        {
            return new Dictionary<string, object> {
                { "title", title }, { "description", desc }, { "color", color },
                { "timestamp", DateTime.UtcNow.ToString("yyyy-MM-ddTHH:mm:ss.fffZ") } };
        }

        // Kandidaten: gewaehlter Kanal, sonst Kanal mit "stream" im Namen, sonst Systemkanal, sonst der Reihe nach
        private static List<KeyValuePair<string, string>> Candidates()
        {
            var list = new List<KeyValuePair<string, string>>();
            if (UseWebhook) { list.Add(new KeyValuePair<string, string>("webhook", "stream-Kanal (Webhook)")); return list; }
            var chans = Api("GET", "/guilds/" + Guild + "/channels", null, 10000) as object[];
            string sys = "";
            try { var g = (Dictionary<string, object>)Api("GET", "/guilds/" + Guild, null, 10000); sys = Convert.ToString(g["system_channel_id"]); } catch { }
            var text = new List<Dictionary<string, object>>();
            if (chans != null)
                foreach (var o in chans)
                {
                    var c = o as Dictionary<string, object>;
                    if (c == null) continue;
                    int type = Convert.ToInt32(c["type"]);
                    if (type == 0 || type == 5) text.Add(c);
                }
            text.Sort((a, b) => Convert.ToInt32(a["position"]).CompareTo(Convert.ToInt32(b["position"])));
            string want = Channel.Trim().TrimStart('#').ToLowerInvariant();
            Action<Func<Dictionary<string, object>, bool>> add = pred =>
            {
                foreach (var c in text)
                {
                    string id = Convert.ToString(c["id"]);
                    if (pred(c) && !list.Exists(k => k.Key == id)) list.Add(new KeyValuePair<string, string>(id, Convert.ToString(c["name"])));
                }
            };
            if (want.Length > 0)
            {
                add(c => Convert.ToString(c["id"]) == want || Convert.ToString(c["name"]).ToLowerInvariant() == want);
                if (list.Count == 0) throw new Exception("Kanal '" + Channel + "' nicht gefunden");
                return list;
            }
            add(c => Convert.ToString(c["name"]).ToLowerInvariant().Contains("stream"));
            add(c => Convert.ToString(c["id"]) == sys);
            add(c => true);
            return list;
        }

        private static string curUrl;          // Link in der aktuellen Nachricht
        private static long startedUnix;       // seit wann der Stream laeuft
        public static string PendingReason;    // Grund, der noch nicht nach Discord geschickt werden konnte
        public static DateTime LastSuspend = DateTime.MinValue, LastResume = DateTime.MinValue;

        private static long NowUnix() { return (long)(DateTime.UtcNow - new DateTime(1970, 1, 1, 0, 0, 0, DateTimeKind.Utc)).TotalSeconds; }

        private static string Duration(long from, long to)
        {
            long m = Math.Max(0, (to - from) / 60);
            return m >= 60 ? (m / 60) + " h " + (m % 60) + " min" : m + " min";
        }

        // Live-Nachricht: Link, Passwort und ein Lebenszeichen ("zuletzt bestaetigt vor ..." zaehlt Discord selbst hoch)
        private static Dictionary<string, object> LiveBody(string url, int viewers)
        {
            string desc = "\uD83D\uDC64 **Streamer:** " + Who + "\n";
            if (Device.Length > 0) desc += "\uD83D\uDCBB **Ger\u00e4t:** " + Device + "\n";
            if (Ip.Length > 0) desc += "\uD83C\uDF10 **IP:** ||" + Ip + "||\n";
            desc += "\n**Link:** " + url + "\n";
            if (Password.Length > 0) desc += "**Passwort:** ||" + Password + "||\n";
            desc += "\nEinfach \u00f6ffnen, Namen" + (Password.Length > 0 ? " und Passwort" : "") + " eingeben \u2013 fertig.\n" +
                    "Monitor, Mikro, Desktop-Ton und Webcam kannst du selbst an- und ausschalten.\n\n" +
                    "\uD83D\uDFE2 **L\u00e4uft** seit <t:" + startedUnix + ":t> \u00b7 zuletzt best\u00e4tigt <t:" + NowUnix() + ":R>" +
                    (viewers >= 0 ? " \u00b7 \uD83D\uDC40 " + viewers + " Zuschauer" : "") +
                    "\n*Steht hier l\u00e4nger als 3 Minuten nichts Neues, ist der PC des Streamers wahrscheinlich aus oder offline.*";
            return new Dictionary<string, object> {
                { "content", "\uD83D\uDD34 **" + Who + " ist live!** " + url },
                { "embeds", new object[] { Embed("\uD83D\uDCFA Jetzt zuschauen", desc, 0xE53935) } },
                { "components", Buttons(url) },
                { "allowed_mentions", new Dictionary<string, object> { { "parse", new object[0] } } } };
        }

        // Knoepfe: Zuschauen + Stream beenden (fragt nach dem Stopp-Code, den nur der Streamer kennt)
        private static object[] Buttons(string url)
        {
            var row = new List<object> { new Dictionary<string, object> { { "type", 2 }, { "style", 5 }, { "label", "Zuschauen" }, { "emoji", new Dictionary<string, object> { { "name", "\uD83D\uDCFA" } } }, { "url", url } } };
            if (Server.StopCode.Length > 0)
                row.Add(new Dictionary<string, object> { { "type", 2 }, { "style", 5 }, { "label", "Stream beenden" }, { "emoji", new Dictionary<string, object> { { "name", "\u23F9\uFE0F" } } }, { "url", url.TrimEnd('/') + "/stop" } });
            return new object[] { new Dictionary<string, object> { { "type", 1 }, { "components", row.ToArray() } } };
        }

        // Link posten. oldReason = warum der vorige Link nicht mehr gilt (falls es einen gab).
        // Gibt den Kanalnamen zurueck oder null (Fehler steht in LastError).
        public static string Announce(string url, string oldReason)
        {
            if (!Enabled) return null;
            lock (dlk)
            {
                try
                {
                    string why = PendingReason ?? (string.IsNullOrEmpty(oldReason) ? null : Umlaute(oldReason)) ?? "Der Link wurde gewechselt";
                    if (MarkLocked(why, 1)) PendingReason = null;
                    if (startedUnix == 0) startedUnix = NowUnix();
                    var body = LiveBody(url, Server.ViewerCount);
                    Exception last = null;
                    foreach (var cand in Candidates())
                    {
                        try
                        {
                            msgId = Post(cand.Key, body);
                            msgChannel = cand.Key; curUrl = url;
                            ChannelName = cand.Value;
                            SaveState();
                            LastError = "";
                            return cand.Value;
                        }
                        catch (Exception ex) { last = ex; }   // z. B. keine Schreibrechte: naechsten Kanal probieren
                    }
                    throw last ?? new Exception("kein Textkanal gefunden");
                }
                catch (Exception ex) { LastError = ex.Message; return null; }
            }
        }

        // Lebenszeichen: Nachricht kurz aktualisieren (Zeitstempel + Zuschauerzahl)
        public static bool Heartbeat()
        {
            if (!Enabled) return true;
            lock (dlk)
            {
                if (msgId == null || curUrl == null) return true;
                try { Patch(msgChannel, msgId, LiveBody(curUrl, Server.ViewerCount), 8000); return true; }
                catch (Exception ex) { LastError = ex.Message; return false; }
            }
        }

        public static void MarkEnded() { MarkEnded("Der Streamer hat den Stream beendet."); }
        public static void MarkEnded(string reason) { lock (dlk) { MarkLocked(reason, 0); } }

        // Beim Start: Nachricht eines frueheren, nicht sauber beendeten Streams nachtraeglich korrigieren
        public static bool HasStale() { lock (dlk) { if (msgId == null) LoadState(); return msgId != null; } }
        public static void FinalizeStale(string reason, DateTime lastSeen)
        {
            lock (dlk)
            {
                if (msgId == null) LoadState();
                if (msgId == null) return;
                MarkLocked(reason, 0, (long)(lastSeen.ToUniversalTime() - new DateTime(1970, 1, 1, 0, 0, 0, DateTimeKind.Utc)).TotalSeconds);
                startedUnix = 0;
            }
        }

        // mode 0 = beendet, 1 = Link ersetzt (Stream laeuft weiter), 2 = Ruhezustand (pausiert)
        // Texte aus dem (reinen ASCII-)Startskript mit echten Umlauten
        private static string Umlaute(string t)
        {
            if (t == null) return null;
            foreach (var kv in new[] { new[] { "ueber", "\u00fcber" }, new[] { "ploetzlich", "pl\u00f6tzlich" }, new[] { "Stoerung", "St\u00f6rung" }, new[] { " - ", " \u2013 " } })
                t = t.Replace(kv[0], kv[1]);
            return t;
        }

        private static bool MarkLocked(string reason, int mode, long endUnix = 0)
        {
            reason = Umlaute(reason);
            if (!Enabled) return true;
            if (msgId == null) LoadState();   // z. B. nach Absturz/Neustart des PCs: alte Nachricht nachtraeglich korrigieren
            if (msgId == null) return true;
            if (endUnix == 0) endUnix = NowUnix();
            string lief = startedUnix > 0 ? "\n**Lief:** <t:" + startedUnix + ":t> \u2013 <t:" + endUnix + ":t> (" + Duration(startedUnix, endUnix) + ")" : "";
            Dictionary<string, object> body;
            if (mode == 1)
                body = new Dictionary<string, object> {
                    { "content", "\u26AB ~~Stream-Link von " + Who + "~~ \u2013 " + reason + " \u2192 neuer Link in der n\u00e4chsten Nachricht." },
                    { "embeds", new object[] { Embed("\uD83D\uDD04 Link veraltet", "**Grund:** " + reason + "\n\nDer Stream l\u00e4uft weiter \u2013 nimm den Link aus der neuesten Nachricht.", 0xF9A825) } } };
            else if (mode == 2)
                body = new Dictionary<string, object> {
                    { "content", "\uD83D\uDE34 **Stream von " + Who + " pausiert** \u2013 " + reason },
                    { "embeds", new object[] { Embed("\uD83D\uDE34 Stream pausiert", "**Grund:** " + reason + lief +
                        "\n\nSobald der PC wieder aufwacht, schickt der Bot automatisch einen neuen Link.", 0x5C6BC0) } } };
            else
                body = new Dictionary<string, object> {
                    { "content", "\u26AB **Stream von " + Who + " beendet** \u2013 " + reason },
                    { "embeds", new object[] { Embed("\u26AB Stream beendet", "\uD83D\uDC64 **Streamer:** " + Who + "\n**Grund:** " + reason + lief +
                        "\n\nDieser Link funktioniert nicht mehr. Beim n\u00e4chsten Start schickt der Bot automatisch einen neuen.", 0x5F6368) } } };
            body["components"] = new object[0];
            try
            {
                Patch(msgChannel, msgId, body, mode == 2 ? 2500 : 4000);
                msgChannel = msgId = curUrl = null;
                try { if (StateFile.Length > 0) File.Delete(StateFile); } catch { }
                return true;
            }
            catch { return false; }   // z. B. Internet weg: Nachricht bleibt, Grund wird spaeter nachgetragen
        }

        private static void SaveState() { try { if (StateFile.Length > 0) File.WriteAllText(StateFile, msgChannel + " " + msgId + " " + startedUnix); } catch { } }
        private static void LoadState()
        {
            try
            {
                if (StateFile.Length == 0 || !File.Exists(StateFile)) return;
                string[] p = File.ReadAllText(StateFile).Trim().Split(' ');
                if (p.Length >= 2) { msgChannel = p[0]; msgId = p[1]; }
                if (p.Length >= 3 && startedUnix == 0) long.TryParse(p[2], out startedUnix);
            }
            catch { }
        }

        // Windows meldet: Strg+C / Fenster zu / Abmelden / Herunterfahren -> Nachricht mit Grund aktualisieren
        public static void InstallCloseHandler()
        {
            if (handler != null) return;
            handler = type =>
            {
                string r = type == 6 ? "Der PC des Streamers wird heruntergefahren oder neu gestartet."
                         : type == 5 ? "Der Streamer hat sich bei Windows abgemeldet."
                         : type == 2 ? "Das Stream-Programm wurde geschlossen."
                         : "Der Streamer hat den Stream beendet.";
                try { MarkEnded(r); } catch { }
                return false;
            };
            SetConsoleCtrlHandler(handler, true);
            InstallPowerHandler();
        }

        // Ruhezustand / Energiesparmodus erkennen
        private delegate uint PowerCallback(IntPtr context, uint type, IntPtr setting);
        [StructLayout(LayoutKind.Sequential)] private struct PowerSubscribe { public PowerCallback Callback; public IntPtr Context; }
        [DllImport("powrprof.dll")] private static extern uint PowerRegisterSuspendResumeNotification(uint flags, ref PowerSubscribe recipient, out IntPtr handle);
        private static PowerCallback powerCb;
        private static IntPtr powerHandle;

        private static void InstallPowerHandler()
        {
            try
            {
                powerCb = (ctx, type, setting) =>
                {
                    if (type == 4)   // PBT_APMSUSPEND: PC geht schlafen
                    {
                        LastSuspend = DateTime.Now;
                        const string r = "Der PC des Streamers ist in den Ruhezustand / Energiesparmodus gegangen.";
                        bool ok = false;
                        try { lock (dlk) { ok = MarkLocked(r, 2); } } catch { }
                        if (!ok) PendingReason = r;
                        else PendingReason = null;
                    }
                    else if (type == 18 || type == 7)   // wieder wach
                    {
                        LastResume = DateTime.Now;
                        if (PendingReason == null) PendingReason = "Der PC des Streamers war im Ruhezustand und ist wieder wach.";
                    }
                    return 0;
                };
                var p = new PowerSubscribe { Callback = powerCb, Context = IntPtr.Zero };
                PowerRegisterSuspendResumeNotification(2, ref p, out powerHandle);   // 2 = DEVICE_NOTIFY_CALLBACK
            }
            catch { }
        }

        // ---- Steuer-Nachricht mit Start/Stop-Knoepfen (vom immer-laufenden Bot) ----
        public static string ControlStateFile = "";
        private static string ctrlChannel, ctrlId;

        public static object ApiPublic(string method, string path, object body, int timeoutMs) { return Api(method, path, body, timeoutMs); }

        private static Dictionary<string, object> ControlBody(string status)
        {
            var row = new List<object> {
                new Dictionary<string, object> { { "type", 2 }, { "style", 3 }, { "label", "Stream starten" }, { "emoji", new Dictionary<string, object> { { "name", "\uD83D\uDD34" } } }, { "custom_id", "bs_start" } },
                new Dictionary<string, object> { { "type", 2 }, { "style", 4 }, { "label", "Stream beenden" }, { "emoji", new Dictionary<string, object> { { "name", "\u23F9\uFE0F" } } }, { "custom_id", "bs_stop" } } };
            return new Dictionary<string, object> {
                { "content", "" },
                { "embeds", new object[] { Embed("\uD83C\uDFAE Stream-Steuerung", status, 0x5865F2) } },
                { "components", new object[] { new Dictionary<string, object> { { "type", 1 }, { "components", row.ToArray() } } } } };
        }

        // Steuer-Nachricht anlegen oder aktualisieren. Bleibt dauerhaft im Kanal stehen.
        public static void SetControl(string status)
        {
            if (!Enabled) return;
            lock (dlk)
            {
                try
                {
                    if (ctrlId == null) LoadControl();
                    var body = ControlBody(status);
                    if (ctrlId != null)
                    {
                        try { Patch(ctrlChannel, ctrlId, body, 6000); return; }
                        catch { ctrlId = null; }   // Nachricht wurde geloescht -> neu posten
                    }
                    Exception last = null;
                    foreach (var cand in Candidates())
                    {
                        try { ctrlId = Post(cand.Key, body); ctrlChannel = cand.Key; SaveControl(); LastError = ""; return; }
                        catch (Exception ex) { last = ex; }
                    }
                    if (last != null) LastError = last.Message;
                }
                catch (Exception ex) { LastError = ex.Message; }
            }
        }

        private static void SaveControl() { try { if (ControlStateFile.Length > 0) File.WriteAllText(ControlStateFile, ctrlChannel + " " + ctrlId); } catch { } }
        private static void LoadControl()
        {
            try
            {
                if (ControlStateFile.Length == 0 || !File.Exists(ControlStateFile)) return;
                string[] p = File.ReadAllText(ControlStateFile).Trim().Split(' ');
                if (p.Length == 2) { ctrlChannel = p[0]; ctrlId = p[1]; }
            }
            catch { }
        }

        // Kurze, nur fuer den Klickenden sichtbare Antwort auf einen Knopfdruck (Gateway-Interaktion)
        public static void InteractionReply(string id, string token, string content)
        {
            var body = new Dictionary<string, object> {
                { "type", 4 },
                { "data", new Dictionary<string, object> { { "content", content }, { "flags", 64 } } } };   // 64 = nur sichtbar fuer den Klickenden
            Api("POST", "https://discord.com/api/v10/interactions/" + id + "/" + token + "/callback", body, 5000);
        }
    }

    // ==================================================================== Immer-laufender Bot (Gateway)
    // Haelt eine dauerhafte Verbindung zu Discord (Bot bleibt "online") und empfaengt Knopf-Klicks.
    // Startet/stoppt den Stream NICHT selbst - es legt die Befehle in eine Warteschlange, die der Agent (agent.ps1) abarbeitet.
    public static class Bot
    {
        public static volatile bool Online = false;
        public static volatile bool Running = false;
        public static string Name = "";
        public static string LastError = "";

        private static string token;
        private static ClientWebSocket ws;
        private static readonly object sendLk = new object();
        private static readonly object qlk = new object();
        private static readonly Queue<string[]> cmds = new Queue<string[]>();   // [action, user]
        private static int seq = -1; private static bool haveSeq = false;
        private static int hbInterval = 30000;
        private static volatile bool acked = true;

        public static void Start(string botToken)
        {
            if (Running) return;
            token = botToken; Running = true;
            var t = new Thread(Loop); t.IsBackground = true; t.Start();
        }

        public static void Shutdown() { Running = false; try { if (ws != null) ws.Abort(); } catch { } }

        // Der Agent holt sich hier die naechste Aktion ("start"/"stop") ab, oder null.
        public static string[] NextCommand() { lock (qlk) { return cmds.Count > 0 ? cmds.Dequeue() : null; } }

        private static void Loop()
        {
            int backoff = 2;
            while (Running)
            {
                try { Connect(); backoff = 2; }
                catch (Exception ex) { LastError = ex.Message; }
                Online = false;
                if (!Running) break;
                Thread.Sleep(Math.Min(60, backoff) * 1000);
                backoff *= 2;
            }
        }

        private static void Connect()
        {
            ws = new ClientWebSocket();
            ws.ConnectAsync(new Uri("wss://gateway.discord.gg/?v=10&encoding=json"), CancellationToken.None).Wait();
            haveSeq = false; acked = true;
            var hb = new Thread(HeartbeatLoop); hb.IsBackground = true; bool hbStarted = false;
            var buf = new byte[65536];
            var sb = new StringBuilder();
            while (Running && ws.State == WebSocketState.Open)
            {
                sb.Length = 0;
                WebSocketReceiveResult r;
                do
                {
                    r = ws.ReceiveAsync(new ArraySegment<byte>(buf), CancellationToken.None).Result;
                    if (r.MessageType == WebSocketMessageType.Close) { try { ws.Abort(); } catch { } return; }
                    sb.Append(Encoding.UTF8.GetString(buf, 0, r.Count));
                } while (!r.EndOfMessage);

                var msg = (Dictionary<string, object>)new JavaScriptSerializer().DeserializeObject(sb.ToString());
                int op = Convert.ToInt32(msg["op"]);
                object so; if (msg.TryGetValue("s", out so) && so != null) { seq = Convert.ToInt32(so); haveSeq = true; }

                if (op == 10)   // HELLO
                {
                    hbInterval = Convert.ToInt32(((Dictionary<string, object>)msg["d"])["heartbeat_interval"]);
                    acked = true;
                    if (!hbStarted) { hbStarted = true; hb.Start(); }
                    Identify();
                }
                else if (op == 11) acked = true;          // Heartbeat bestaetigt
                else if (op == 1) SendHeartbeat();        // Discord bittet um Heartbeat
                else if (op == 7 || op == 9) { try { ws.Abort(); } catch { } return; }   // reconnect / invalid session
                else if (op == 0)                         // Ereignis
                {
                    string t = Convert.ToString(msg["t"]);
                    if (t == "READY")
                    {
                        Online = true;
                        try { Name = Convert.ToString(((Dictionary<string, object>)((Dictionary<string, object>)msg["d"])["user"])["username"]); }
                        catch { }
                    }
                    else if (t == "INTERACTION_CREATE") HandleInteraction((Dictionary<string, object>)msg["d"]);
                }
            }
        }

        private static void HeartbeatLoop()
        {
            while (Running && ws != null && ws.State == WebSocketState.Open)
            {
                Thread.Sleep(Math.Max(1000, hbInterval));
                if (!Running || ws.State != WebSocketState.Open) return;
                if (!acked) { try { ws.Abort(); } catch { } return; }   // keine Antwort -> Verbindung tot, neu aufbauen
                acked = false;
                try { SendHeartbeat(); } catch { return; }
            }
        }

        private static void SendHeartbeat()
        {
            SendJson(new Dictionary<string, object> { { "op", 1 }, { "d", haveSeq ? (object)seq : null } });
        }

        private static void Identify()
        {
            SendJson(new Dictionary<string, object> {
                { "op", 2 },
                { "d", new Dictionary<string, object> {
                    { "token", token },
                    { "intents", 0 },
                    { "properties", new Dictionary<string, object> { { "os", "windows" }, { "browser", "browser-stream" }, { "device", "browser-stream" } } },
                    { "presence", new Dictionary<string, object> {
                        { "status", "online" },
                        { "afk", false },
                        { "activities", new object[] { new Dictionary<string, object> { { "name", "Stream-Steuerung" }, { "type", 3 } } } } } } } } });
        }

        private static void SendJson(object o)
        {
            byte[] b = Encoding.UTF8.GetBytes(new JavaScriptSerializer().Serialize(o));
            lock (sendLk) { ws.SendAsync(new ArraySegment<byte>(b), WebSocketMessageType.Text, true, CancellationToken.None).Wait(); }
        }

        private static void HandleInteraction(Dictionary<string, object> d)
        {
            string id = Convert.ToString(d["id"]);
            string tok = Convert.ToString(d["token"]);
            int type = Convert.ToInt32(d["type"]);
            if (type != 3) return;   // nur Knopf-Klicks; Slash-Befehle (type 2) beantwortet der Collector-Bot

            string cid = "";
            try { cid = Convert.ToString(((Dictionary<string, object>)d["data"])["custom_id"]); } catch { }
            string user = "jemand";
            try
            {
                Dictionary<string, object> u = null;
                object mo;
                if (d.TryGetValue("member", out mo) && mo != null) u = (Dictionary<string, object>)((Dictionary<string, object>)mo)["user"];
                else { object uo; if (d.TryGetValue("user", out uo) && uo != null) u = (Dictionary<string, object>)uo; }
                if (u != null)
                {
                    object gn; string name = (u.TryGetValue("global_name", out gn) && gn != null) ? Convert.ToString(gn) : Convert.ToString(u["username"]);
                    if (!string.IsNullOrEmpty(name)) user = name;
                }
            }
            catch { }

            string action, reply;
            if (cid == "bs_start") { action = "start"; reply = "\u25B6\uFE0F Alles klar! Der Stream wird gestartet \u2013 der Link kommt gleich hier in den Kanal. Das kann ein paar Sekunden dauern."; }
            else if (cid == "bs_stop") { action = "stop"; reply = "\u23F9\uFE0F Der Stream wird beendet."; }
            else { try { Discord.InteractionReply(id, tok, "Unbekannter Knopf."); } catch { } return; }

            try { Discord.InteractionReply(id, tok, reply); } catch (Exception ex) { LastError = ex.Message; }
            lock (qlk) { cmds.Enqueue(new string[] { action, user }); }
        }
    }

    // ---------------------------------------------------------------- Cloudflare-Tunnel
    public static class Tunnel
    {
        private static Process proc;
        private static Regex urlRx;
        private static bool followChanges;   // localhost.run wechselt die Adresse ab und zu
        private static readonly Regex cfRx = new Regex(@"https://[a-z0-9-]+\.trycloudflare\.com", RegexOptions.IgnoreCase);
        private static readonly Regex pinggyRx = new Regex(@"https://[a-z0-9-]+\.free\.pinggy\.net", RegexOptions.IgnoreCase);
        private static Process oldProc;      // alter Tunnel, der bei einer Uebergabe noch kurz weiterlaeuft
        public static string Provider = "";
        public static DateTime StartedAt = DateTime.Now;
        private static readonly object lk = new object();
        private static readonly Queue<string> lastLines = new Queue<string>();

        public static string Url;

        public static void Start(string exe, int port, bool keepOld)
        {
            Launch(exe, "tunnel --no-autoupdate --url http://127.0.0.1:" + port, cfRx, false, "Cloudflare", keepOld);
        }

        // Ersatz, wenn Cloudflare keinen Link gibt: Pinggy ueber das in Windows eingebaute ssh (kein Konto noetig, Link gilt 60 min)
        public static void StartPinggy(string ssh, int port, string knownHosts, string key, bool keepOld)
        {
            Launch(ssh, "-T -p 443 -i \"" + key + "\" -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=accept-new -o \"UserKnownHostsFile=" + knownHosts + "\" -o ServerAliveInterval=15 -o ServerAliveCountMax=3 " +
                        "-o ExitOnForwardFailure=yes -R0:127.0.0.1:" + port + " free.pinggy.io", pinggyRx, false, "Pinggy", keepOld);
        }

        // alten Tunnel nach einer Uebergabe beenden
        public static void DropOld()
        {
            try { if (oldProc != null && !oldProc.HasExited) oldProc.Kill(); } catch { }
            oldProc = null;
        }

        private static void Launch(string exe, string args, Regex rx, bool follow, string provider, bool keepOld)
        {
            bool alive = false;
            try { alive = proc != null && !proc.HasExited; } catch { }
            if (keepOld && alive && Url != null) { DropOld(); oldProc = proc; proc = null; }   // laufenden Tunnel fuer die Uebergabe behalten
            else Stop();
            Url = null;
            StartedAt = DateTime.Now;
            urlRx = rx; followChanges = follow; Provider = provider;
            lock (lk) { lastLines.Clear(); }
            var psi = new ProcessStartInfo();
            psi.FileName = exe;
            psi.Arguments = args;
            psi.RedirectStandardInput = true;
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            psi.RedirectStandardError = true;
            psi.RedirectStandardOutput = true;
            var p = new Process();
            p.StartInfo = psi;
            p.ErrorDataReceived += OnLine;
            p.OutputDataReceived += OnLine;
            p.Start();
            proc = p;   // vor dem Lesen setzen, sonst koennte die erste Zeile (mit dem Link) verworfen werden
            Jobs.Add(p);
            p.BeginErrorReadLine();
            p.BeginOutputReadLine();
        }

        private static void OnLine(object sender, DataReceivedEventArgs e)
        {
            if (e.Data == null) return;
            lock (lk)
            {
                lastLines.Enqueue(e.Data);
                while (lastLines.Count > 12) lastLines.Dequeue();
            }
            if (sender != proc || urlRx == null) return;   // Ausgabe eines alten Tunnels ignorieren
            if (Url == null || followChanges)
            {
                Match m = urlRx.Match(e.Data);
                if (m.Success && !m.Value.StartsWith("https://api.", StringComparison.OrdinalIgnoreCase) &&
                    !m.Value.StartsWith("https://admin.", StringComparison.OrdinalIgnoreCase) && m.Value != Url)
                {
                    Url = m.Value;
                    Server.SetPublicUrl(Url);
                }
            }
        }

        public static bool Running { get { try { return proc != null && !proc.HasExited; } catch { return false; } } }

        public static string[] LastLines { get { lock (lk) { return lastLines.ToArray(); } } }

        public static void Stop()
        {
            try { if (proc != null && !proc.HasExited) proc.Kill(); } catch { }
            proc = null;
        }

        public static void StopAll() { Stop(); DropOld(); }
    }
}
