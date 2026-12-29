"""Makes a small Fabric mod with a real class (written byte by byte: there's no Java compiler on this PC).
mkmod.py <out.jar> <json>   keys: id, version, name, depends, breaks, environment, java (class version, 49 = Java 5, 69 = Java 25),
  do: "nothing" | "throw" (at the start; with "when": only while that file is in the server's folder) | "client" (reaches for a class only players' computers have, at the start)
      | "tick-throw" | "tick-client" (the same while the server runs, once the file named in "when" is in the server's folder)
  wait: seconds before that (in tens); base: a real mod's .jar: the same mod with this class started first; say: the exception's words; lib: {id, java} a library packed in it (its class is used at the start); pkg: the class's package."""
import io, json, struct, sys, zipfile


class Class:
    def __init__(self, name, major, interfaces=()):
        self.pool, self.index, self.methods, self.major = [], {}, [], major
        self.this, self.sup, self.interfaces = self.cls(name), self.cls("java/lang/Object"), [self.cls(i) for i in interfaces]

    def add(self, key, data):
        if key not in self.index:
            self.pool.append(data); self.index[key] = len(self.pool)
        return self.index[key]

    def utf(self, s): b = s.encode(); return self.add(("u", s), b"\x01" + struct.pack(">H", len(b)) + b)
    def cls(self, s): n = self.utf(s); return self.add(("c", s), b"\x07" + struct.pack(">H", n))
    def string(self, s): n = self.utf(s); return self.add(("s", s), b"\x08" + struct.pack(">H", n))
    def ref(self, kind, c, n, d):
        a, u, v = self.cls(c), self.utf(n), self.utf(d); nt = self.add(("n", n, d), b"\x0c" + struct.pack(">HH", u, v))
        return self.add((kind, c, n, d), bytes([kind]) + struct.pack(">HH", a, nt))

    def field(self, *a): return self.ref(9, *a)
    def method(self, *a): return self.ref(10, *a)

    def define(self, name, desc, code, stack=4, local=4, flags=1):
        c = struct.pack(">HHI", stack, local, len(code)) + code + struct.pack(">HH", 0, 0)
        self.methods.append(struct.pack(">HHHH", flags, self.utf(name), self.utf(desc), 1) + struct.pack(">HI", self.utf("Code"), len(c)) + c)

    def bytes(self):
        return (struct.pack(">IHHH", 0xCAFEBABE, 0, self.major, len(self.pool) + 1) + b"".join(self.pool) + struct.pack(">HHHH", 0x21, self.this, self.sup, len(self.interfaces))
                + b"".join(struct.pack(">H", i) for i in self.interfaces) + struct.pack(">HH", 0, len(self.methods)) + b"".join(self.methods) + struct.pack(">H", 0))


h = lambda op, i: bytes([op]) + struct.pack(">H", i)
INIT = lambda c: c.define("<init>", "()V", b"\x2a" + h(0xB7, c.method("java/lang/Object", "<init>", "()V")) + b"\xb1", 1, 1)


def throw(c, say):  # new RuntimeException(say); athrow
    e = "java/lang/IllegalStateException"
    return h(0xBB, c.cls(e)) + b"\x59" + h(0x13, c.string(say)) + h(0xB7, c.method(e, "<init>", "(Ljava/lang/String;)V")) + b"\xbf"


def client(c):  # Minecraft.getInstance(); pop
    return h(0xB8, c.method("net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;")) + b"\x57"


def println(c, say):
    return h(0xB2, c.field("java/lang/System", "out", "Ljava/io/PrintStream;")) + h(0x13, c.string(say)) + h(0xB6, c.method("java/io/PrintStream", "println", "(Ljava/lang/String;)V"))


def library(lib):
    c = Class("release/testing/lib/Shared", lib.get("java", 49)); INIT(c)
    c.define("hello", "()V", println(c, "shared library is here") + b"\xb1", 2, 0, 9)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("fabric.mod.json", json.dumps({"schemaVersion": 1, "id": lib["id"], "version": lib.get("version", "1.0.0"), "name": lib.get("name", lib["id"])}))
        z.writestr("release/testing/lib/Shared.class", c.bytes())
    return out.getvalue()


def make(out, m):
    do, say, name = m.get("do", "nothing"), m.get("say", "this test mod stops the server"), m.get("pkg", "release/testing/" + m["id"].replace("-", "_")) + "/Start"
    tick = "net/fabricmc/fabric/api/event/lifecycle/v1/ServerTickEvents"
    c = Class(name, m.get("java", 49), ["net/fabricmc/api/ModInitializer"] + ([tick + "$EndTick"] if do.startswith("tick") else [])); INIT(c)
    body = println(c, f"{m['id']} {m.get('version', '1.0.0')} is loaded")
    if m.get("lib"):
        body += h(0xB8, c.method("release/testing/lib/Shared", "hello", "()V"))
    for _ in range(int(m.get("wait", 0)) // 10):  # that many seconds later: Thread.sleep(10000)
        body += h(0x11, 10000) + b"\x85" + h(0xB8, c.method("java/lang/Thread", "sleep", "(J)V"))
    if do == "throw" and m.get("when"):  # only while this file is there (e.g. mods/lithium-....jar)
        look = h(0xBB, c.cls("java/io/File")) + b"\x59" + h(0x13, c.string(m["when"])) + h(0xB7, c.method("java/io/File", "<init>", "(Ljava/lang/String;)V")) + h(0xB6, c.method("java/io/File", "exists", "()Z"))
        act = throw(c, say); body += look + b"\x99" + struct.pack(">h", 3 + len(act)) + act + b"\xb1"
    elif do == "throw":
        body += throw(c, say)
    elif do == "client":
        body += client(c) + b"\xb1"
    elif do.startswith("tick"):  # ServerTickEvents.END_SERVER_TICK.register(this)
        ev = "net/fabricmc/fabric/api/event/Event"
        body += h(0xB2, c.field(tick, "END_SERVER_TICK", f"L{ev};")) + b"\x2a" + h(0xB6, c.method(ev, "register", "(Ljava/lang/Object;)V")) + b"\xb1"
        look = h(0xBB, c.cls("java/io/File")) + b"\x59" + h(0x13, c.string(m.get("when", "crash-now"))) + h(0xB7, c.method("java/io/File", "<init>", "(Ljava/lang/String;)V"))
        look += h(0xB6, c.method("java/io/File", "delete", "()Z"))  # (deleted as it's seen: it crashes once for each time the file is put there)
        act = throw(c, say) if do == "tick-throw" else client(c)
        c.define("onEndTick", "(Lnet/minecraft/server/MinecraftServer;)V", look + b"\x99" + struct.pack(">h", 3 + len(act)) + act + b"\xb1")
    else:
        body += b"\xb1"
    c.define("onInitialize", "()V", body)
    info = {"schemaVersion": 1, "id": m["id"], "version": m.get("version", "1.0.0"), "name": m.get("name", m["id"]), "environment": m.get("environment", "*"),
            "entrypoints": {"main": [name.replace("/", ".")]}, "depends": m.get("depends", {}), **({"breaks": m["breaks"]} if m.get("breaks") else {}),
            **({"jars": [{"file": "META-INF/jars/lib.jar"}]} if m.get("lib") else {})}
    if m.get("base"):  # a real mod's file with this class put in front of its own start: the same mod, but broken
        with zipfile.ZipFile(m["base"]) as real, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for x in real.infolist():
                data = real.read(x)
                if x.filename == "fabric.mod.json":
                    d = json.loads(data, strict=False); d.setdefault("entrypoints", {}); d["entrypoints"]["main"] = [name.replace("/", "."), *d["entrypoints"].get("main", [])]
                    d.update({k: m[k] for k in ("breaks", "depends", "version") if k in m and k != "version"}); data = json.dumps(d, indent=2).encode()
                z.writestr(x, data)
            z.writestr(name + ".class", c.bytes())
        return
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("fabric.mod.json", json.dumps(info, indent=2)); z.writestr(name + ".class", c.bytes())
        if m.get("lib"):
            z.writestr("META-INF/jars/lib.jar", library(m["lib"]))


if __name__ == "__main__":
    make(sys.argv[1], json.loads(sys.argv[2]))
