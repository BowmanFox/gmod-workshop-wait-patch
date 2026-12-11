"""Garry's Mod: skip the blocking "Waiting for Steam Workshop to finish..." wait.

CGameServer::SpawnServer (engine.dll, 64-bit) loops with Sleep(50) until the
addon task queue is empty before it loads a map. This flips the one conditional
jump in front of that loop so the map loads straight away. The addon queue keeps
running from CServerGameDLL::Think every frame, so downloads carry on in-game.

  python patch_engine.py            show state (changes nothing)
  python patch_engine.py apply      patch (game must be closed), keeps a backup
  python patch_engine.py restore    put the original byte back
  --dll <path>                      work on another copy of engine.dll

Steam "Verify integrity" or a game update puts the original file back.
"""
import os
import re
import shutil
import subprocess
import sys

DEFAULT_DLL = r"C:\Program Files (x86)\Steam\steamapps\common\GarrysMod\bin\win64\engine.dll"

# call [rax+390h]        filesystem->Addons()
# mov rcx,rax ; mov rdx,[rax]
# call [rdx+0A0h]        Addon::FileSystem::IsIdle()
# test al,al
# jne  <past the loop>   <- 75 becomes EB
SIG = re.compile(
    rb"\xFF\x90\x90\x03\x00\x00"
    rb"\x48\x8B\xC8\x48\x8B\x10"
    rb"\xFF\x92\xA0\x00\x00\x00"
    rb"\x84\xC0"
    rb"([\x75\xEB])."          # the jump
    rb"[\x00-\xFF]{0,16}?"     # loop alignment padding
    rb"\x48\x8B\x0D....\x48\x8B\x01\xFF\x90\x90\x03\x00\x00"
    rb"\x48\x8B\xC8\x48\x8B\x10\xFF\x52\x48",   # Addons()->Think()
    re.S,
)
MARKER = "Waiting for Steam Workshop to finish...".encode("utf-16le")


def locate(data):
    if MARKER not in data:
        sys.exit("This engine.dll has no Workshop wait dialog; nothing to patch.")
    hits = list(SIG.finditer(data))
    if len(hits) != 1:
        sys.exit(f"Expected the wait loop once, found it {len(hits)} times. "
                 "The game was probably updated; not touching the file.")
    return hits[0].start(1)


def game_running():
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq gmod*", "/FO", "CSV", "/NH"],
                         capture_output=True, text=True).stdout
    return "gmod" in out.lower()


def main():
    args = sys.argv[1:]
    dll = DEFAULT_DLL
    if "--dll" in args:
        i = args.index("--dll")
        dll = args[i + 1]
        del args[i:i + 2]
    mode = args[0] if args else "status"
    if mode not in ("status", "apply", "restore"):
        sys.exit(__doc__)

    with open(dll, "rb") as f:
        data = f.read()
    off = locate(data)
    state = {0x75: "original (waits for Workshop)", 0xEB: "patched (wait skipped)"}[data[off]]
    print(f"{dll}\n  jump at file offset {off:#x}: {state}")
    if mode == "status":
        return

    want = 0xEB if mode == "apply" else 0x75
    if data[off] == want:
        print("  already in that state, nothing written")
        return
    if os.path.normcase(dll) == os.path.normcase(DEFAULT_DLL) and game_running():
        sys.exit("  Garry's Mod is running. Close it first, then run this again.")

    backup = dll + ".workshopwait.bak"
    if mode == "apply" and not os.path.exists(backup):
        shutil.copy2(dll, backup)
        print(f"  backup: {backup}")
    with open(dll, "r+b") as f:
        f.seek(off)
        f.write(bytes([want]))
    print("  written: " + ("wait skipped" if want == 0xEB else "original restored"))


if __name__ == "__main__":
    main()
