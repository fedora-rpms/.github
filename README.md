# Fedora RPM Packages

I’m [@vertigo-red](https://github.com/vertigo-red), the primary maintainer of [fedora-rpms](https://github.com/fedora-rpms). I maintain the RPM build recipes, downstream patches, and release tracking tools for this collection. I publish unofficial Fedora packages through [Fedora Copr](https://copr.fedorainfracloud.org/coprs/vertigo-red/packages/) so users can install and update applications with DNF.

[Package versions and sources](profile/README.md) · [Copr build history](https://copr.fedorainfracloud.org/coprs/vertigo-red/packages/builds/) · [Release tracking workflow](https://github.com/fedora-rpms/.github/actions/workflows/packages.yml)

## What I maintain

I track upstream releases, prepare source RPMs, and investigate build failures across Fedora releases and Rawhide. I also maintain packages for [openSUSE Tumbleweed](https://build.opensuse.org/project/show/home:Vertigo.Red:openSUSE). Working on both distributions helps me identify when a compiler or dependency change affects the same application in different build environments.

### Selected packaging fixes

- **Telegram Desktop.** GCC 16 crashed while compiling Telegram on Fedora and during link-time optimization on Tumbleweed. I [disabled identical function folding for Telegram’s C++ code](https://github.com/fedora-rpms/telegram-desktop/commit/a9912894afc51aa580ed7d4e13d6e46fe410df81) while keeping link-time optimization enabled. The [Tumbleweed packaging](https://src.opensuse.org/Vertigo.Red/telegram-desktop) is maintained separately.
- **Suwayomi.** I [moved the server to a per-user systemd service](https://github.com/fedora-rpms/suwayomi-server/commit/c3dc829c4c10dac16d2fd69a245c2ae097b3aed3) so users can start it without administrator privileges. I also [updated the tray application](https://github.com/fedora-rpms/suwayomi-server-tray/commit/57ff894858baeda96ae7d3e35cf248680e0d7cfd) to follow the service through the user’s D-Bus session.
- **Vortex.** I [switched the package to Fedora’s LevelDB and xxHash libraries](https://github.com/fedora-rpms/vortex/commit/8b4d4eaf54a5b7daa9823f6635016ae1822c4fab) and added checks for the packaged runtime and profile migrations. I also [fixed first-run migration errors](https://github.com/fedora-rpms/vortex/commit/495128f5a0618f4f1dd41524bb2101f382be3338) when no previous profile version exists.
- **AyuGram Desktop.** I [added checks for DWARF debug information in both executables](https://github.com/fedora-rpms/ayugram-desktop/commit/6b6068041bd7b3f5705f69be94e8cd1b08de15fa) so a build can catch missing debug information in the Rust widget helper as well as the main application.

## How this repository tracks releases

Every six hours, [GitHub Actions](.github/workflows/packages.yml) runs the [tests](test_overview.py) and refreshes the [package overview](profile/README.md). The [tracker](overview.py) compares upstream releases, including prereleases, with the versions in the RPM spec files and the packages available from Copr.

If a newer build fails, the overview keeps the installable version visible and flags the failed attempt. Users can see what DNF can install, and I can follow the build links to investigate what broke.

The [package list](packages.toml) defines what the tracker monitors. Each package has its own source repository linked from the overview.
