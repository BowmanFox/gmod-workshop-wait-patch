"""Garry's Mod: skip the blocking "Waiting for Steam Workshop to finish..." wait.

CGameServer::SpawnServer in engine.dll loops with Sleep(50) until the addon
task queue is empty before it loads a map. This flips the one conditional jump
in front of that loop so the map loads straight away. The addon queue keeps
running from CServerGameDLL::Think every frame, so downloads carry on in-game.

Handles both builds: bin\\win64\\engine.dll (gmod_win64.exe, 64-bit) and
bin\\engine.dll (gmod.exe, 32-bit).

  python patch_engine.py            show state (changes nothing)
  python patch_engine.py apply      patch (game must be closed), keeps a backup
  python patch_engine.py restore    put the original byte back

  --64 / --32                       only that build (default: every build found)
  --game <GarrysMod folder>         game installed somewhere else
  --dll <path>                      one specific engine.dll (build is detected)

Steam "Verify integrity" or a game update puts the original files back.
"""
import os
import re
import shutil
import struct
import subprocess
import sys

DEFAULT_GAME = r"C:\Program Files (x86)\Steam\steamapps\common\GarrysMod"
BUILDS = {64: r"bin\win64\engine.dll", 32: r"bin\engine.dll"}

# Both builds have the same shape:
#   filesystem->Addons()->IsIdle() ; test al,al ; jne <past the loop>   <- 75 becomes EB
#   loop: filesystem->Addons()->Think() ; ... ; Sleep(50) ; IsIdle() ; je loop
SIGS = {
    64: re.compile(
        rb"\xFF\x90\x90\x03\x00\x00"            # call [rax+390h]   Addons()
        rb"\x48\x8B\xC8\x48\x8B\x10"
        rb"\xFF\x92\xA0\x00\x00\x00"            # call [rdx+0A0h]   IsIdle()
        rb"\x84\xC0"
        rb"([\x75\xEB])."                       # the jump
        rb"[\x00-\xFF]{0,16}?"                  # loop alignment padding
        rb"\x48\x8B\x0D....\x48\x8B\x01\xFF\x90\x90\x03\x00\x00"
        rb"\x48\x8B\xC8\x48\x8B\x10\xFF\x52\x48",   # call [rdx+48h]  Think()
        re.S,
    ),
    32: re.compile(
        rb"\xFF\x90\xC8\x01\x00\x00"            # call [eax+1C8h]   Addons()
        rb"\x8B\xC8\x8B\x10"
        rb"\x8B\x42\x50\xFF\xD0"                # call [edx+50h]    IsIdle()
        rb"\x84\xC0"
        rb"([\x75\xEB])."                       # the jump
        rb"[\x00-\xFF]{0,24}?"                  # Sleep pointer load + padding
        rb"\x8B\x0D....\x8B\x01\xFF\x90\xC8\x01\x00\x00"
        rb"\x8B\xC8\x8B\x10\xFF\x52\x24",       # call [edx+24h]    Think()
        re.S,
    ),
}
MARKER = "Waiting for Steam Workshop to finish...".encode("utf-16le")


def bits_of(data):
    """32 or 64, read from the PE header."""
    try:
        pe = struct.unpack_from("<I", data, 0x3C)[0]
        if data[:2] != b"MZ" or data[pe:pe + 4] != b"PE\0\0":
            raise ValueError
        machine = struct.unpack_from("<H", data, pe + 4)[0]
        return {0x8664: 64, 0x014C: 32}[machine]
    except (struct.error, ValueError, KeyError):
        return None


def locate(data, bits):
    """File offset of the jump byte, or an error string."""
    if MARKER not in data:
        return "no Workshop wait dialog in this file; nothing to patch"
    hits = list(SIGS[bits].finditer(data))
    if len(hits) != 1:
        return (f"expected the wait loop once, found it {len(hits)} times; "
                "the game was probably updated, file left alone")
    return hits[0].start(1)


def game_running():
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq gmod*", "/FO", "CSV", "/NH"],
                         capture_output=True, text=True).stdout
    return "gmod" in out.lower()


def take(args, flag, has_value=False):
    if flag not in args:
        return None
    i = args.index(flag)
    if not has_value:
        del args[i]
        return True
    if i + 1 >= len(args):
        sys.exit(f"{flag} needs a value")
    value = args[i + 1]
    del args[i:i + 2]
    return value


def process(dll, mode, installed):
    """Returns True when the file ended up in (or already was in) a sane state."""
    print(dll)
    try:
        with open(dll, "rb") as f:
            data = f.read()
    except OSError as e:
        print(f"  cannot read: {e.strerror}")
        return False
    bits = bits_of(data)
    if bits is None:
        print("  not a 32- or 64-bit Windows DLL")
        return False
    off = locate(data, bits)
    if isinstance(off, str):
        print(f"  {bits}-bit: {off}")
        return False
    state = {0x75: "original (waits for Workshop)", 0xEB: "patched (wait skipped)"}[data[off]]
    print(f"  {bits}-bit, jump at file offset {off:#x}: {state}")
    if mode == "status":
        return True

    want = 0xEB if mode == "apply" else 0x75
    if data[off] == want:
        print("  already in that state, nothing written")
        return True
    if installed and game_running():
        print("  Garry's Mod is running. Close it first, then run this again.")
        return False

    try:
        backup = dll + ".workshopwait.bak"
        if mode == "apply" and not os.path.exists(backup):
            shutil.copy2(dll, backup)
            print(f"  backup: {backup}")
        with open(dll, "r+b") as f:
            f.seek(off)
            f.write(bytes([want]))
    except OSError as e:
        print(f"  cannot write: {e.strerror}")
        return False
    print("  written: " + ("wait skipped" if want == 0xEB else "original restored"))
    return True


def main():
    args = sys.argv[1:]
    dll = take(args, "--dll", True)
    game = take(args, "--game", True)
    only64 = take(args, "--64")
    only32 = take(args, "--32")
    mode = args.pop(0) if args else "status"
    if args or mode not in ("status", "apply", "restore"):
        sys.exit(__doc__)

    if dll:
        targets, installed = [dll], False
    else:
        game = game or DEFAULT_GAME
        pick = {64: only64, 32: only32}
        want = [b for b in (64, 32) if pick[b] or not (only64 or only32)]
        targets = [os.path.join(game, BUILDS[b]) for b in want]
        missing = [t for t in targets if not os.path.isfile(t)]
        targets = [t for t in targets if os.path.isfile(t)]
        for t in missing:
            print(f"{t}\n  not found, skipped")
        if not targets:
            sys.exit("No engine.dll found. Point at the game with --game <GarrysMod folder>.")
        installed = True

    ok = [process(t, mode, installed) for t in targets]
    sys.exit(0 if all(ok) else 1)


if __name__ == "__main__":
    main()
