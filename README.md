<p align="center"><img src="branding/SU2Flow.png" alt="SU2Flow" width="160"></p>

# SU2Flow

SU2Flow is a free, open-source desktop window for the flow solver [SU2](https://su2code.github.io), version 8.6.0.
It prepares, runs and reads SU2 cases. On Windows SU2 runs inside WSL. On Linux it runs directly.

## What it does

- Loads SU2 and CGNS meshes, shows and checks them.
- Sets up physics, materials, boundary conditions, zones, numerics and output, and writes the SU2 configuration.
- Checks the settings before a run and explains what is wrong.
- Runs the solver, adjoints, mesh deformation and shape optimization, with live residuals.
- Shows results: contours, vectors, streamlines, sections, plots, forces, images, films and reports.
- Has a local interface for scripts, described in `ApiReference.html`.

## Start

**Windows, without Python:** download `SU2Flow-1.0.4-windows.zip` from the
[Releases](https://github.com/TheErevnaa/Su2Flow/releases) page, extract it and start `SU2Flow.exe`.

**From the source, Windows or Linux:** you need 64-bit Python 3.11. SU2 itself is never included.

    git clone https://github.com/TheErevnaa/Su2Flow.git
    cd Su2Flow
    py -3.11 install_client.py        (Windows)
    python3.11 install_client.py      (Linux)

Setup creates a private Python environment in the folder and tests the window. Then start `SU2Flow.cmd` on Windows
or `sh SU2Flow.sh` on Linux. [INSTALL.md](INSTALL.md) has the details and shows how to connect SU2.

## Read more

- [Desktop guide](DesktopGuide.md), with a first tutorial
- [Release notes](RELEASE_NOTES.md), with the known limits

## Limits of this version

- The Linux window was tested in Ubuntu under WSL, not on a PC that runs Linux itself.
- Stop, Continue and runs on several cores were tested with SU2 8.6.0 in WSL. The other solver runs passed on earlier versions.
- The source copy holds no FoamMesh key and cannot open `.foammesh` and `.foamesh` files. The packages on the Releases page can.

## Licence

SU2Flow is under the GNU General Public License, version 3 or later, see [LICENSE](LICENSE). It is a modified version of
FoamFlow, which is derived from BARAM of NEXTFOAM Inc. [NOTICE](NOTICE) lists all included work. The material library has
its own [sources and terms](app/classic/resources/material_library/ATTRIBUTION.md).

SU2Flow is an independent program. It is not made or endorsed by the SU2 project.
