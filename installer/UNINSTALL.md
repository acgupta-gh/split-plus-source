# Split+ 2.0 installer: what uninstall removes, and the update hand-over

Spec for stage 5 (the installer build). Written 6 Dec 2026 from 1.5.3's
faults: its quiet uninstaller left `Uninstall_SplitPlus.exe` behind and left
the data folder `%LOCALAPPDATA%\SplitPlus` (42 MB), which had to be deleted by
hand.

Recommended tool: **Inno Setup**, per-user install (no admin prompt). It does
every item below natively: its uninstaller deletes itself, and
`[UninstallDelete]` removes the data folder. That is why there is no Python
helper for this: the uninstaller would otherwise have to carry Python with it.

## Uninstall MUST remove

| What | Where | Inno Setup |
|---|---|---|
| Program folder | `%LOCALAPPDATA%\Programs\SplitPlus\` | `{app}`, removed by default |
| The uninstaller itself | `unins000.exe` / `.dat` in the program folder | removes itself by default |
| Data folder's caches only: `cache\`, `joined\`, `updates\` (downloaded installers), `logs\`, `update_pending.json`. **Changed 7 Dec 2026, his decision: his work files STAY** (`settings.json`, `library.json` = History, `chapter_maps.json`, `corrections\`, `open\` = open books and unfinished changes, 19 Dec 2026): his own choices with no other copy; a reinstall picks them up | `%LOCALAPPDATA%\SplitPlus\` (`appinfo.data_dir()`) | `[UninstallDelete]` one line per cache folder |
| Scratch folder | `%TEMP%\SplitPlus\` (`appinfo.work_dir()`) | `[UninstallDelete] Type: filesandordirs; Name: "{%TEMP}\SplitPlus"` |
| Start menu and desktop shortcuts | Start menu folder and shortcut `Split+`, desktop `Split+` (his choice, 6 Dec 2026; 1.5.3 used `Split+ By AC GUPTA` — remove those too if found) | `[Icons]` entries are removed by default |
| Windows "Installed apps" entry | `HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\SplitPlus_is1` | removed by default |

A quiet uninstall (`unins000.exe /VERYSILENT`) must remove all of the above,
not just the program files. If Split+ is running, uninstall closes it first
(AppMutex), and never leaves half a program folder.

## Uninstall must NEVER remove

- **His books**, wherever they are (`COC\...\BOOKS\` or anywhere else).
- **His exported chapters**, wherever they were written. So the default export
  folder must NEVER be inside `%LOCALAPPDATA%\SplitPlus` or the program folder
  (stage 3 must keep this true).
- Anything outside the paths in the table above. Removal must not follow a link
  or junction out of those folders.

## Update install is NOT an uninstall

Installing a newer version over an older one never runs the uninstall cleanup:
the data folder (settings, the `update_pending.json` record that drives the
"Updated to X" message, and the previous installer kept as the way back) stays.

## Update hand-over (what `splitplus/update/client.py` passes to the installer)

The app starts the verified installer as:

    SplitPlus_Setup_<version>.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /WAITPID=<app pid> /RELAUNCH

then asks itself to close (it saves its state; he never closes it by hand).
The installer must:

1. **Wait for process `<pid>` to exit** (read `{param:WAITPID}` in
   `InitializeSetup`; give up after about 60 s WITHOUT touching any file, so a
   stuck app never gets half an update).
2. Install silently over the same folder (`{localappdata}\Programs\SplitPlus`).
3. **Reopen Split+ when `/RELAUNCH` is present** (a `[Run]` entry with a Check
   on that parameter, without `skipifsilent`). A reopen that fails is a bug.
4. Take its version from the build, never from a literal in the script: the
   build passes `/DMyAppVersion=<appinfo.VERSION>` to ISCC. `tests/test_release.py`
   fails if an `.iss`/`.nsi` here hard-codes a different version.
5. Be named `SplitPlus_Setup_<version>.exe`; `tools/release.py` refuses any
   other name.
