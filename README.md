# gmod-workshop-wait-patch

Skips the blocking **"Waiting for Steam Workshop to finish..."** dialog in Garry's Mod, so a map loads straight away and Workshop addons keep downloading while you play, the way older versions behaved.

## What it changes

When you start a map, the engine (`engine.dll`, `CGameServer::SpawnServer`) sleeps in a loop until the addon queue is empty, meaning every subscription has been fetched, downloaded and mounted. With a large subscription list that can take hours.

This tool flips the one conditional jump in front of that loop (`75` to `EB`), one byte per build. Nothing else is touched. The addon queue is still advanced every frame once you are in a map, so downloads carry on in-game.

It finds the jump by a byte signature and refuses to write if it does not find it exactly once, so after a game update it either still works or does nothing.

## Use

Close Garry's Mod first. Needs Python 3, no extra packages.

```
python patch_engine.py            show state, changes nothing
python patch_engine.py apply      patch, keeps engine.dll.workshopwait.bak beside each file
python patch_engine.py restore    put the original byte back
```

Both builds are handled, and by default every build found is patched:

| Build | Started by | File |
| --- | --- | --- |
| 64-bit | `gmod_win64.exe` | `bin\win64\engine.dll` |
| 32-bit | `gmod.exe` | `bin\engine.dll` |

Options:

```
--64 / --32                  only that build
--game <GarrysMod folder>    game installed outside the default Steam folder
--dll <path>                 one specific engine.dll (32/64-bit is detected)
```

For example:

```
python patch_engine.py apply --game "D:\SteamLibrary\steamapps\common\GarrysMod"
```

## Things to know

- **Late addons.** An addon that finishes downloading mid-game mounts with a short hitch, and its Lua autorun does not run until the next map load.
- **Starting too early.** If you start a map while the subscription list is still being fetched, the map loads without Workshop addons until that finishes.
- **VAC.** This modifies a game binary. Run `restore` before joining VAC-secured servers; no promise is made about how VAC treats a modified `engine.dll`.
- **Updates.** A game update or Steam's "Verify integrity of game files" puts the original files back. Run `apply` again afterwards.

Byte patch checked against both builds of version 2026.04.29. No game files are included in this repository.
