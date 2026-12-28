# Install SU2Flow

SU2Flow is an independent window for SU2 8.6.0. The same package serves Windows and Linux. On Windows SU2 runs inside WSL. On Linux it runs directly. The Linux desktop was tested in Ubuntu under WSL, not on a PC that runs Linux itself.

The package does not contain Python, SU2 or tutorial cases. `PACKAGE.json` records its versions.

## What you need

- 64-bit Python 3.11.
- A desktop session with OpenGL.
- An internet connection during setup. Setup downloads Python packages.
- For solver runs: SU2 8.6.0 on Linux or in WSL, and Linux `python3` with numpy and scipy.

You can look at settings, meshes and results without SU2.

## 1. Get the files

Clone the repository, or choose **Code → Download ZIP** and extract the complete archive.

    git clone https://github.com/TheErevnaa/Su2Flow.git

Use a folder on a local drive where you have write access. Keep the folder in this place after setup. Keep your cases outside it.

## 2. Set up the window

**Windows.** Open PowerShell in the extracted folder.

    py -3.11 install_client.py

**Linux.** Install Python 3.11 with venv support and the OpenGL and Qt desktop libraries. On Ubuntu and Debian these are python3.11-venv, libgl1, libegl1, libxkbcommon-x11-0, libdbus-1-3 and libxcb-cursor0. Not every release offers Python 3.11 in its own package source. SU2Flow opens images and folders with xdg-open from xdg-utils. A fixed-width font such as DejaVu Sans Mono keeps the configuration preview aligned. On a desktop with Wayland, SU2Flow runs through Xwayland, which most distributions install.

    python3.11 install_client.py

Setup checks the package files, creates the private folder `.venv`, installs the Python packages and opens the window for a short test. The test makes a one-cell mesh and draws it. It does not start a solver. At the end you have a shortcut in the extracted folder: `SU2Flow.lnk` on Windows, `SU2Flow.desktop` on Linux.

## 3. Prepare SU2

SU2Flow accepts SU2 8.6.0 only. The SU2 project offers source code and Linux programs on https://su2code.github.io/download.html. That page says that its ready-made programs cannot run the discrete adjoint. For adjoint and optimization build SU2 yourself with `-Denable-autodiff=true`. Formulas at boundaries and other Python drivers need the Python module of SU2, option `-Denable-pywrapper=true`. For several processes you need a build with MPI (see **Several processes** below).

SU2Flow looks for `SU2_CFD` in this order:

1. The folder in the variable `SU2FLOW_WSL_RUN` on Windows or `SU2_RUN` on Linux.
2. The Linux path. WSL starts the solver directly, so changes in `.bashrc` may not count.
3. `~/su2_v8.6.0/install/bin`.

**Several processes.** A build without MPI runs on one core only. Keep it for runs on one core and put a build with MPI beside it. Runs with two or more processes then use `~/su2_v8.6.0/install-mpi/bin`, while no folder is chosen and `install` has no MPI. In the Linux system you need Open MPI (`mpirun`) and a compiler. In the folder with the SU2 8.6.0 sources:

    cd ~/su2_v8.6.0/src
    python3 ./meson.py setup build-mpi --buildtype=release --prefix=$HOME/su2_v8.6.0/install-mpi -Dwith-mpi=enabled -Dwith-omp=false -Denable-autodiff=true
    ./ninja -C build-mpi install

Set the number of processes under **Parallel, Environment**. **Apply** checks that SU2 has MPI, that `mpirun` is there and that the processor has enough cores.

**Windows.** Set the distribution name and the Linux folder with `SU2_CFD`. The first command lists the names. The default is `Ubuntu-22.04`.

    wsl.exe --list --quiet
    $env:SU2FLOW_WSL_DISTRO = 'Ubuntu-22.04'
    $env:SU2FLOW_WSL_RUN = '/opt/su2-8.6.0/bin'
    wsl.exe --distribution $env:SU2FLOW_WSL_DISTRO --exec test -x "$env:SU2FLOW_WSL_RUN/SU2_CFD"
    if ($LASTEXITCODE) { throw 'Check the Linux SU2 folder.' }
    wsl.exe --distribution $env:SU2FLOW_WSL_DISTRO --exec python3 -c "import sys, numpy, scipy; print(sys.executable, numpy.__version__, scipy.__version__)"

These variables last until you close PowerShell. To keep them for the shortcut, set both in the Windows user environment and sign in again.

**Linux.** Set the folder with `SU2_CFD`.

    export SU2_RUN=/opt/su2-8.6.0/bin
    test -x "$SU2_RUN/SU2_CFD" || echo "Check the SU2 folder"
    python3 -c "import sys, numpy, scipy; print(sys.executable, numpy.__version__, scipy.__version__)"

The solver uses the Linux `python3`. It can differ from the Python of the window. A desktop shortcut must see the same variables.

## 4. Start

Windows, in the same PowerShell window:

    .\SU2Flow.cmd

Linux, in the same terminal:

    sh SU2Flow.sh

Open **Settings → Solver Environment** and choose **Check SU2**. When the check passes, do the first tutorial in section 1 of `DesktopGuide.md`. It says which two files you need from the SU2 tutorials.

To open a project at the start, give its `.su2flow` folder in quotes after the command.

## Check the installation again

- Files only: `py -3.11 install_client.py --verify-files` on Windows, `python3.11 install_client.py --verify-files` on Linux.
- Window: `.\SU2Flow.cmd --check-install` on Windows, `sh SU2Flow.sh --check-install` on Linux. It needs a working display. It does not start a solver or change your projects.

## Older projects

Projects of earlier SU2Flow versions open and keep their content. A project that you save with this version does not open in an earlier version. Keep a copy if you need both.

## Licences

`LICENSE` holds the licence of SU2Flow. `NOTICE` lists the other included work and its licences. Packages that setup installs, among them imageio-ffmpeg with its FFmpeg program, bring their own licences.

## Optional FoamMesh Open With entry

The source copy holds no FoamMesh key, so it cannot open .foammesh and .foamesh files. Answer no here unless you added a key. Export the mesh from FoamMesh as .su2 instead.

Setup asks whether to add SU2Flow to the "Open with" list of .foammesh and .foamesh files. Type y for yes. Enter means no. The button **Open in SU2Flow** in FoamMesh finds this copy of SU2Flow through the entry. SU2Flow does not become the default program, and the entry is for your user account only. To answer in advance, add `--open-with` or `--no-open-with` to the setup command. When setup runs without a keyboard, it adds nothing and prints the command.

To add the entry later, run one of the following from the extracted SU2Flow directory.

On Windows use PowerShell.

    .\.venv\Scripts\python.exe app\register_open_with.py

On Linux install the desktop utilities shared-mime-info and desktop-file-utils if missing. Run as the desktop user.

    .venv/bin/python app/register_open_with.py

To remove this Linux entry before moving or deleting the installation, run the following command from the same directory.

    .venv/bin/python app/register_open_with.py --remove

These commands never set the preferred application. If the desktop has no existing handler, its file manager may offer its only registered application automatically. You can also load either spelling directly from File → Load Mesh.
