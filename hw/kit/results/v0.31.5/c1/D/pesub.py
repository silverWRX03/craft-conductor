import struct, sys
for f in sys.argv[1:]:
    b = open(f, "rb").read(4096); pe = struct.unpack_from("<I", b, 0x3c)[0]; s = struct.unpack_from("<H", b, pe + 24 + 68)[0]
    print({2: "windowed", 3: "console"}.get(s, s), f)
