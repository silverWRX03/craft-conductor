// A program without a window that writes down how it was started (stands where the browser, Explorer, the Minecraft Launcher
// or Prism would be opened on the owner's screen) and ends with 0.
using System; using System.IO;
static class Stub {
  static int Main(string[] a) {
    string me = System.Reflection.Assembly.GetExecutingAssembly().Location;
    string log = Environment.GetEnvironmentVariable("STUB_LOG"); if (string.IsNullOrEmpty(log)) log = me + ".log";
    for (int i = 0; i < 20; i++) { try { File.AppendAllText(log, DateTime.Now.ToString("HH:mm:ss") + "\t" + Path.GetFileName(me) + "\t" + string.Join("\t", a) + "\n"); break; } catch (IOException) { System.Threading.Thread.Sleep(50); } }
    return 0;
  }
}
