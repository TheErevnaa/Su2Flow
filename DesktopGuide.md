# SU2Flow desktop guide

SU2Flow is an independent window for SU2 8.6.0. You prepare a case, run it and look at the result in one program. SU2 itself is not included.

Names in **bold** are the texts on the screen. On Windows SU2 runs inside WSL. On Linux it runs directly. The Linux desktop was tested in Ubuntu under WSL, not on a PC that runs Linux itself.

New here? Install with `INSTALL.md`, then do the first tutorial in section 1.

## 1. Start

### Install

Follow `INSTALL.md`. Then start the program with `SU2Flow.cmd` on Windows or `sh SU2Flow.sh` on Linux, in the folder where you extracted it.

### Tell SU2Flow where SU2 is

Open **Settings → Solver environment**. Enter the **WSL distribution** (Windows) and the **SU2 program folder**, choose **Check SU2** to test them, then **Save**. Every run uses the saved values.

An empty box uses the environment variable, then the default. You can set these variables before you start the program.

| System | Variable | Value |
|---|---|---|
| Windows | `SU2FLOW_WSL_DISTRO` | Name of the WSL distribution. Default: `Ubuntu-22.04` |
| Windows | `SU2FLOW_WSL_RUN` | Linux folder that holds `SU2_CFD` |
| Linux | `SU2_RUN` | Folder that holds `SU2_CFD` |

Without a saved folder or variable SU2Flow looks for `SU2_CFD` on the Linux path and then in `~/su2_v8.6.0/install/bin`. Runs with several processes use `~/su2_v8.6.0/install-mpi/bin` when that build exists and the first one has no MPI. Another SU2 version is refused.

### First tutorial: flow over a bump in a channel

This is the SU2 tutorial *Inviscid Bump in a Channel*. It is small and needs one processor.

**Get the files.** Choose **Help → Tutorials** to open the SU2 tutorial pages. From the folder `compressible_flow/Inviscid_Bump` of the SU2 tutorials you need two files: `inv_channel.cfg` and `mesh_channel_256x128.su2`. Put both into one folder of your own. SU2Flow does not change them.

1. Start SU2Flow. It opens with an empty case. Choose **File → New project…**, give a name and a folder.
2. Choose **File → Import case settings file (.cfg)…** and select `inv_channel.cfg`. The pages now show the settings of the tutorial. SU2Flow also loads the mesh that the file names, when the mesh is beside it.
3. If the 3D view does not show the channel, choose **File → Load mesh → SU2 mesh (\*.su2)…** and select `mesh_channel_256x128.su2`.
4. Open **Run Conditions**. Under **Time Control** set the number of iterations (`ITER`) to `300` and press Enter. Choose **Apply** at the bottom of the page. The file asks for 999999, which means: run until the residual is small enough. 300 steps are enough for a first look.
5. Open **Run**. Choose **Validate** under **Configuration tools** to check the case.
6. Choose **Generate & Run**. SU2Flow saves the project first. The console and the residual chart show the progress. When the run ends, a message over the view says how it ended. It goes with a click in the view.
7. The result loads by itself. Open **Results** to see it, with a first contour. For a run of an older session, choose **File → Load latest run result**.
8. Choose **View → Point field → Pressure**. The colors show the pressure in the channel. **Clear field** in the same menu takes them away.
9. Choose **File → Save**.

If something stops you:

| Message or sign | What to do |
|---|---|
| SU2 is not found | Correct the boxes in **Settings → Solver environment**, use **Check SU2** and **Save**. If a box is empty, check the variables above |
| A missing case input is named | Choose **Browse…** beside the file under **Input Files** on the Run page. For an optimization use **Optimization → Run Optimization** |
| Pressure is not in the list | The restart was loaded and not the volume file. A notification gives the reason. See **Result after a run** in section 3 |
| The run asks for one rank | Your SU2 build has no MPI. Set one process under **Parallel → Environment** |

### A case of your own

1. Choose **File → New project…** and a folder.
2. Choose **File → Load mesh** and load a mesh.
3. Set the solver under **General**, the models under **Models** and the material under **Materials**.
4. Give each boundary a condition under **Boundary Conditions**.
5. Set the iterations under **Run Conditions**.
6. Choose **Run → Validate**, then **Generate & Run**.
7. After the run the result loads by itself. Open the Results pages.

## 2. The window

- **Outline**, on the left: the pages in the groups Setup, Solution and Results. Type in **Filter outline…** to find a page. Some pages are grey until a mesh is loaded.
- **Settings sheet**: the page that you chose.
- **3D view**: the mesh or the result.
- **Output**: console, residuals, monitors and charts.
- **Bottom bar**: cells, boundaries, 2D or 3D, the last mesh check and the length unit.

You can change the arrangement in the View menu. See section 3. In a small window the outline becomes narrow first, then the output area, last the settings sheet. Menus and picture tools that do not fit are under a **>>** button.

### How a page works

- Rows are in groups. Each value has its own box, with its unit. Type one number into each box. A pasted list such as `1,0,0` is marked and not split.
- A page shows only the rows that act in your case, that are already set, or that you are editing. Each setting has one page. Another page that needs it shows the value and a link.
- The closed group **More settings** at the end of a page holds the settings of that topic that have no box elsewhere.
- One line at the bottom of the page has **Apply** and **Revert**. It stays in sight. **Apply** writes your changes to the configuration and names what was applied. **Revert** discards them after a question. A box that waits for **Apply** has a colored edge.
- A choice that you have not set shows the value that SU2 uses, marked **(default)**. An empty box takes the gray value beside it.
- With several zones, a selector at the top chooses **Whole case** or a zone. Your edits go to that configuration.
- A value that SU2 cannot use is refused. The reason stands directly below the box and your text stays. **Apply** takes you to the first value that needs a correction. An amber border marks a value outside the documented range. You can still use it.
- Point at a box to read a short explanation. The SU2 name is in the last line.
- The Tab key goes to the next box in reading order.
- If a page says **Choose a solver in General → More settings to see applicable options.**, set the solver first.

## 3. Menus

### File

| Entry | Use |
|---|---|
| **New project…**, **Open project…**, **Open recent** | Start or open a project. A project is a folder that ends in `.su2flow` |
| **Save** | Save the project |
| **Copy project with results…** | Copy the whole project to a new folder |
| **Save setup as new project…** | Save the settings, the mesh, surface outputs, macros and picture settings as a new project, and continue there. A case input folder in the project is copied too. Runs and results stay in the old project |
| **Load mesh** | See the next table |
| **Close project** | Close the project |
| **Load point solution** | Load one result file |
| **Load time series…** | Load several times of a run |
| **Load latest run result** | Load the newest run of this project, of any kind |
| **New case settings file (.cfg)…**, **Import case settings file (.cfg)…** | Start or open a .cfg file. Import also loads the mesh that the file names |
| **Zones and meshes…** | Add or unlink zone configurations and choose a mesh for each zone |
| **Export case settings file (.cfg)…** | Write the .cfg file. A file of the whole case also writes its zone files |
| **Exit** | Close the program |

| **Load mesh** entry | Use |
|---|---|
| **SU2 mesh (\*.su2)…** | A text mesh for SU2. A file with comments or blank lines inside its points, elements or boundaries is refused, because SU2 reads them as data |
| **Convert CGNS mesh (.su2)…** | Makes an .su2 mesh from a CGNS file and loads it |
| **Zone meshes…** | One mesh file for each zone, chosen in a table |
| **FoamMesh (.foammesh)…** | An SU2 export of FoamMesh |

**Result after a run.** The result of a run appears by itself when the run has finished, with a first contour. The Results page names the run that it shows. If you are looking at an older run, a line offers the new result.

SU2 writes short restart files by default. They hold only the solution variables. SU2Flow opens the volume file when the values that the restart and the volume file both hold agree, and adds the fields that only the restart has. Otherwise it opens the restart. A notification gives the reason and names the output to switch on. **Continue From Latest Time** always uses the restart.

**Load latest run result** also shows the last finished design of an optimization and the result of an adjoint run. The times and zones that a stopped run has saved can be loaded. **Continue** also uses the files of a stopped run.

**Time series.** Choose the files and give the time of each one. For a run of this project the times are filled from the run settings. **Fill times** makes a regular interval. **Join restarted runs…** puts several runs on one time axis. A later run replaces the frames of the earlier one. **Add index files…** reads .vtm, .pvd and .series files when you load several zones. With several zones, **Choose index…** does the same for one time.

**CGNS.** SU2Flow reads files with linear cells and explicit boundary sections. Structured zones become quadrilaterals or hexahedra. Zones are taken in alphabetical order. The console prints the order.

**FoamMesh.** The import fills in only the values that the file carries. It never guesses a boundary condition from a name. Afterwards use **Case Tools → FoamMesh boundary settings…**. When the mesh has a new revision, SU2Flow shows the differences first. It also names the mesh changes that you made in SU2Flow, because the new mesh comes without them. Your edits stay for boundaries that still exist. The import summary shows the grade that FoamMesh gives the mesh: good, fair or poor. For fair and poor it also gives the reason. A poor mesh still loads.

When SU2Flow is already open, **Open in SU2Flow** in FoamMesh sends the file to the open window and the window comes to the front.

- Same case, new mesh. You see the differences first and choose **Import revision** or **Cancel**.
- Same case, same mesh. SU2Flow says that the file is already loaded and keeps your settings.
- Another case. SU2Flow asks whether to open it as a new project. If the open project has unsaved changes, it asks about them first.
- A dialog is open or a mesh is being read. The file waits until that is finished.
- SU2 is running. The mesh stays as it is. Wait for the run or stop it, then press the button again.

A FoamMesh file holds one Gmsh zone with linear elements. It cannot hold conjugate heat transfer or a rotating stage of several zones. Region names are not carried. A mesh for another solver, a project that was meshed again without a new handover, a damaged file and names that SU2 cannot use are refused with the reason and what to do in FoamMesh. SU2Flow never changes a boundary name.

### Mesh

| Entry | Use |
|---|---|
| **Info.** | Counts, size and boundaries |
| **FoamMesh import summary…** | What the import brought |
| **Scale**, **Translate**, **Rotate** | Change the coordinates. A list then shows the settings that depend on the position. Tick the ones to update |
| **Undo mesh transform** | Take back the last change |
| **Export mesh…** | Write a new .su2 file |

The file that you imported is not changed.

### Case Tools

| Entry | Use |
|---|---|
| **Check mesh** | Quality and geometry checks. See section 4 |
| **Clean intermediate results** | Delete output between the first and the last step of finished runs |
| **Clean post-processing data** | Delete surface files, history files and reports of finished runs |
| **Open case folder** | Open the project folder |
| **Validate case before run** | One list of errors and notes. Double-click an entry, or choose **Go to Page**, to open its page. A case that SU2 would refuse does not start |
| **Preview generated files…** | Show the configuration that a run would use |
| **Solver package…** | Review the inputs of a check or a direct run, start it, or write its files for a run elsewhere |
| **FoamMesh boundary settings…** | Conditions of an imported FoamMesh mesh |
| **Undo**, **Redo** | Take back or repeat the last applied setting (Ctrl+Z, Ctrl+Y). The entry names the setting. Gray when there is nothing to do |
| **Generate mesh-quality fields** | Quality values for each cell |
| **Surface files…** | Tables of the surface output of a run |
| **Run tables…** | History tables, station profiles and spectra |

The two clean entries show the number and the size of the files and ask first. Deleted files cannot be restored.

### View

| Entry | Use |
|---|---|
| **Terminal** | A terminal in the case folder. On Windows it opens the WSL distribution that runs SU2 |
| **Restore project view** | Leave a mesh preview |
| **Result zone** | Choose the zone in the view |
| **Point field**, **Cell field** | Choose the field on the model |
| **Result time** | Choose the time |
| **Fluctuating pressure level…** | Reference pressure of the level in dB |
| **Relative velocity from grid velocity** | Adds the velocity minus the grid velocity as a field |
| **Co-rotating view** | Shows a turning mesh at rest |
| **Show resource usage** | Processor and memory load in the title bar |
| **Customize layout…** | Change the window arrangement |
| **Focus mode** (F11) | Show only the model |

Views are named by the side that you look from, for example **Front, from +Z**. In a flat case the views that would show nothing are gray. **Fit to the body**, also on a right-click of **Fit**, shows the walls of a case with a large far field. Entries that need a mesh, a result or a graphic are gray until it is there, and their tip says what is missing.

The layouts **Classic**, **Setup**, **Run**, **Results** and **Focus** have the keys Alt+1 to Alt+5, in this order. **Collapse or expand the outline** is Ctrl+B. **Minimized to a tab** (Ctrl+\\) puts the settings sheet away. **Minimized to a chip** (Ctrl+\`) puts the output area away.

**Fluctuating pressure level.** The field appears in the field lists when three things are true: the run is time dependent, **TIME_AVERAGE** is in the volume output, and the pressure is in Pa. The level is 10 log10 of the mean square pressure fluctuation divided by the square of **Reference pressure (Pa)**. The value at the start is 0.00002 Pa. It is a local value and includes the pressure of vortices. It is not far-field sound. SU2 8.6.0 cannot calculate far-field sound.

**Time averages.** They start at `WINDOW_START_ITER`. The names `RMS[…]` are the mean of the square, not a fluctuation. In runs with stochastic backscatter, SU2 8.6.0 adds the xz values to `StochasticReynoldsStress_XY` and never fills `StochasticReynoldsStress_XZ`. The tooltip says so.

### Parallel

**Environment** sets the number of processes for a run. Choose **Serial — one SU2 process** or **Local MPI — multiple processes on this workstation**. Enter **MPI Processes** and choose **Apply**. SU2 divides the mesh itself. A serial SU2 build works with one process only. More processes than processor cores need Open MPI. Runs with several processes were not tested, because the SU2 build on the test computer has no MPI.

### Settings

| Entry | Use |
|---|---|
| **Theme** | Follow the system, light or dark |
| **3D view quality…** | Smoothing and transparency of the 3D view, and the graphics processor SU2Flow uses. On Windows, OK saves the processor in the Windows graphics settings. It applies the next time SU2Flow starts. **System default** puts back what was there before |
| **Local API, on at every start…** | Let a program that this build trusts use the window. The choice is kept. See section 9 |
| **Solver environment…** | Where SU2 is: **WSL distribution**, **SU2 program folder**, **Check SU2**, **Save** |
| **Start program API for this session…** | Open the API of the open project for a trusted program, until you stop it. See section 9 |

### Help

**About** shows the version, credits and licences. **Tutorials** opens the SU2 tutorials in the browser.

## 4. Mesh check

Choose **Case Tools → Check mesh**.

1. Set **Internal face angle threshold** and **Skewness threshold**.
2. Choose **Run mesh checks**.
3. Read the table. It also covers cell and boundary orientation, periodic pairs, zone interfaces, actuator disks and folded cells.
4. Tick **Highlight flagged cells and offer surface export** to see the cells on the model.

**Export table (CSV)…** saves the table. **Record quality on next run…** asks SU2 to write its own quality values in the next run. They belong to points and differ from the cell values of this table.

SU2 can turn reversed cells itself when `REORIENT_ELEMENTS` is on. The check shows how many it would turn. It does not change the mesh.

## 5. Setup pages

### General

**Solver** sets **Flow Type** (**Incompressible** or **Compressible**), **Mach number**, **Time** (**Steady** or **Transient**) and **Solver Algorithm**. **Kind of Physics** has one choice, **Physics**: **Flow**, **Flow with heat**, **Structure**, **Heat in a solid** or **Several zones**. A change lists the settings that it removes.

**Transient** moves the number in `ITER` to `INNER_ITER`, because SU2 refuses `ITER` in a time-dependent run. **Review Flow Scheme** shows what a change of the scheme does. **Math Problem** is under **Advanced**.

Under **Solver** start with **Flow Type**. It is active on a new case. After a change, General lists the settings that SU2 refuses for the new type. **Use defaults for these** sets them to SU2 defaults, **Keep** leaves them. One Undo takes back the change and the defaults. A heat, structural or multizone case shows its solver there instead.

**Gravity and Buoyancy** switches gravity on. SU2 has a standard gravity and a body force with your own components.

**Operating Conditions** holds the free-stream or initial state of the flow.

**Generated SU2 8.6.0 Case Settings (read-only)** shows what the present configuration will run.

### Models

Select a model and choose **Edit**, or double-click it.

| Model | What you set |
|---|---|
| **Energy** | **Include** or **Off** for the energy equation. When SU2 decides it, the window gives the reason |
| **Viscous Model** | Model and corrections, free-stream values, transition, hybrid RANS–LES, rough walls and wall functions |
| **Radiation** | Off or P1. For P1: absorption, scattering, solver, start values and wall emissivity |
| **Species & Combustion** | Off, species transport or mixture. Species, start fractions, diffusion and inlet fractions |
| **Structural Mechanics** | **Analysis type**, **Thermal stress**, **Plane stress** |
| **User-defined Scalars** | Extra transported quantities with source terms |

Choices that do not fit the case are gray, with the reason.

Notes:

- The LM2015 correction of the transition model needs a 3D case.
- Emissivity of a wall is from 0 to 1. Without a value the solver uses 0, and the wall reflects all radiation. The solver does not use an emissivity on a wall with convection.
- A heat source for the radiation or heat solver has a strength, a centre, three axes and a rotation about Z.
- The wall function choices depend on the solver. SU2Flow shows only the ones that act.

### Materials

There is one card for each configuration, because SU2 has one material per configuration. Open the card to see density, heat capacity, viscosity and conductivity.

**Add Material...** and the pencil of a card open the **Material window**. You can leave it open while you work on other pages.

1. Search the library on the left, or narrow it with **Phase**, **Quality** and **Only kinds that this case can use**.
2. Select a material. **Details** and **Plot** on the right show its data.
3. Set the phase, the pressure and the temperature range under **Operating range**.
4. Look at **Values for the case**. It shows the value now, the new value and the error for each property. Untick what you do not want.
5. If an error is above 5 %, narrow the temperature range, use a polynomial, or tick **Use these values anyway**.
6. Choose **Add to case**. One Undo takes it back.

**One value or a polynomial.** One constant value is exact only at the temperature of the case. **Show in plot** marks that value and your range on the library curve, and says how far SU2 is off at both ends. For viscosity and conductivity in incompressible flow with the energy equation on, **Use a polynomial** takes five coefficients that follow the temperature. For water from 299 to 360 K, one viscosity value is up to 162 % off and the polynomial 0.11 %. The polynomial is made from the library data in your range, and SU2 also uses it outside that range, where it can be far off. The dashed line in the plot shows this.

**Values in the case** shows what your case holds now, not the material that is selected in the library. Until you add a material or type a value, these are the SU2 defaults, which are values of air.

**Save Case Material...** in My Library keeps the material of the case for other projects. Settings that the chosen models do not read are not offered.

Grey entries do not fit the present case, for example a solid in a fluid zone. SU2Flow gives the reason for each property.

**More imports** holds the single imports, **Fit measured data** and **Save to My Library…**. **Manage My Library...** opens your own materials. You can import, export, duplicate and delete them.

SU2 takes constants or polynomials, not tables of temperature and pressure. SU2Flow fits the data and shows the error. It refuses temperatures outside the stored range and an error above your limit. **My Library** does not take cases in US units.

Buttons beside some settings import single properties, for example **Import transport properties…**, **Import liquid density and Cp…** and **Import solid thermal properties…**. For the structural solver the supplied solids give the modulus of elasticity, the Poisson ratio and the density.

### Zone Conditions

This page sets conditions for a whole zone.

- **Rotating Frame of the Whole Zone**: origin, rotation rate and translation rate.
- **Source Terms**: heat source, source formulas and vorticity confinement.
- **Periodic Flow**: pressure drop or mass flow in streamwise periodic flow.

The rotation of a zone is set on **Dynamic Mesh**. This page shows it with a link.

**Copy to Zone…** copies the settings pages of a zone, such as sources and motion, to another zone with the same solver. It does not copy materials, boundaries or file names. It lists every change first. It is gray while there is one zone.

### Boundary Conditions

The list shows every boundary of the mesh with its kind, its values with units, the direction and its uses. **Filter boundaries** narrows it.

1. Select a boundary and choose **Edit**, or double-click it.
2. Choose the condition under **Condition**.
3. Fill the boxes. The window shows only the boxes of the chosen kind, in groups such as **Momentum** and **Thermal**. Optional values have a tick in front.
4. Choose the boundaries for forces, surface output and averages on **Solution → Monitors** and **Run Conditions**. The window has a link to Monitors.

**Change Type...** changes the condition only. It opens a small list of the types, also on a right-click of a boundary. **Copy** gives the condition of one boundary to others. Search for the boundaries, check them one by one or with **Check All**, and choose **Copy**. A direction normal to the boundary, a flow rate, a total heat and a built profile are worked out again for each boundary from the mesh, and the window shows the result. Typed numbers are copied as they are. **Ctrl+Z** takes the whole copy back. Conditions that need two boundaries cannot be copied. The window of a boundary says if a Python program sets its values. Change that list under **More settings** on this page, under **Boundaries with extra functions**.

**Values from** of an inlet is **Typed numbers**, **Profile file** or **Built profile**. With a file or a built profile the solver takes the values of the inlet from it, and the typed velocity is not used. An inlet that is missing in a file stays at zero. The turbulence values of an inlet always show. Gray numbers are the free-stream values that SU2 uses when a box stays empty. For a pair of boundaries, **Partner boundary** shows only boundaries that can be the partner. For an interface between two zones, SU2Flow adds the pair to the Zone Interface list. The window of an actuator disk starts with the **Kind** of disk and has **Browse…** for the load or blade file.

| Group | Conditions |
|---|---|
| Walls | **No-slip wall (adiabatic)**, **No-slip wall (heat flux)**, **No-slip wall (temperature)**, **No-slip wall (convection)**, **Slip wall (Euler)**, **Slip wall, rarefied gas (Smoluchowski/Maxwell)** |
| Open boundaries | **Far-field**, **Inlet**, **Outlet**, **Supersonic inlet**, **Supersonic outlet**, **Inlet or outlet (Riemann)**, **Turbomachine in/outlet (Giles)** |
| Engines | **Engine inflow (fan face)**, **Engine exhaust (nozzle)**, **Actuator disk** |
| Symmetry and pairs | **Symmetry plane**, **Periodic**, **Near-field pressure surface**, **Internal surface** |
| Between zones | **Fluid interface**, **CHT interface** |
| Structure | **Clamped**, **Normal displacement**, **Displacement**, **Pressure load**, **Load**, **Damper** |
| Other | **Verification case (custom)** |

Some conditions have extra values: **Wall function**, **Sand-grain roughness height**, **Wall emissivity**, **Inlet turbulence values**, **Inlet species values** and **Wall species conditions**. They appear when your solver reads them, or when they are already set.

**Walls.** The flow stops at every no-slip wall. Take **No-slip wall (adiabatic)** for a normal wall without heat. It needs no number. A slip wall has no friction. SU2Flow warns when a viscous case has slip walls only. In a solid the walls are called **Insulated**, **Heat flux**, **Fixed temperature** and **Convection**. A wall with heat flux has the list **Heat given as**: **Heat flux** or **Total heat of this wall**. For the total, SU2Flow measures the area of the wall in the loaded mesh and shows the heat flux. If you load another mesh, open the wall and choose **OK** again.

**Velocity of an inlet.** **Velocity given as** offers magnitude and direction, X Y Z components, normal to the boundary, magnitude and angles, volume flow and mass flow. The line below shows what the solver gets. A 2D flow is for one metre of depth. The boundary must be flat for normal and for a flow. A pressure inlet has the direction only. A supersonic inlet can have a Mach number. For a compressible inlet the type stands in the same window and holds for all inlets.

**Turbulence of an inlet.** **Turbulence given as** offers the values of the solver, a length scale, a hydraulic diameter, k and omega, and three levels from low to high. It shows the numbers for the solver.

**Built profile.** SU2Flow makes the profile file of an inlet from a few numbers:

| Shape | What you enter |
|---|---|
| Atmospheric wind, neutral | The speed at a reference height, the terrain or roughness length, and which direction is up |
| Power law over height | The speed at a reference height and the exponent |
| Pipe, laminar and Channel, laminar | The mean speed or the flow rate |
| Pipe, turbulent | The mean speed or the flow rate, and the power n |
| Table | Rows of position and speed, typed or from a CSV file |
| Swirl (3D) | The forward speed along the axis, and the rotation in rpm or as a swirl speed |

**Swirl.** The forward speed is the speed along the axis, without the rotation. The axis goes through the centre of the inlet and is normal to it. You can enter another point and direction. A positive rotation is clockwise when you look along the flow. In rpm the swirl grows with the radius. A swirl speed is the same at every radius and 0 on the axis.

One file holds all inlets of a zone. SU2Flow switches multigrid off, because SU2 mixes up the rows of the profile on coarse grids. For wind, give the ground a rough no-slip wall and check the empty domain first: the wind changes on its way through it. After a change of the mesh, open the inlet and choose **OK** again.

**Far-field.** The window shows the free stream: speed or Mach number, direction, state and turbulence. A zone has one free stream, so a change holds for all its far-field boundaries. While the case has a far-field boundary, the other pages show these values as text with a link to this window. The flow angles start at the X axis of the mesh, not at the body. If the body is already tilted in the mesh, its angle of attack is different. The lift and drag of the solver always follow the direction of the flow.

**Periodic.** **Given as** offers the values of the solver, a translation measured from the mesh, the number of sectors, or an angle.

**Formulas.** **Inlet formulas…** and **Thermal formulas…** give a value as a function of position and time. Fill only the values that you want to replace. Use the preview before you apply. Runs with formulas need the Python module of SU2. If you start SU2 without SU2Flow, it uses the numbers and not the formulas.

### Multizone Coupling

This page connects zones. It has the groups **Zones**, **Interfaces** and **Coupling Control**.

1. Choose **File → New case settings file (.cfg)…** and make a **Multiphysics** file for the whole case.
2. Choose **File → Zones and meshes…**. Give each zone a file name and a solver, then choose **Add zone**. If a file of that name lies beside the opened file of the whole case, SU2Flow reads its settings. The solver can then stay empty.
3. Close the window. Fill in the settings of each zone.
4. Set the interfaces on this page.
5. Export the case settings file of the whole case. This writes the zone files too.

**Unlink selected** takes a zone out of the whole case. The file stays on the disk. SU2Flow does not guess the coupling from the mesh.

### Dynamic Mesh

Choose the motion under **Motion Type**. The page then shows the settings of that motion.

| Motion | What moves | What you need |
|---|---|---|
| RIGID_MOTION | The whole mesh | A time-dependent run and rates for rotation, pitching, plunging or translation |
| ROTATING_FRAME, STEADY_TRANSLATION | Only the frame | A rotation or translation rate |
| Moving walls | Nothing. The walls get a velocity | The walls and their rates |
| Deforming surfaces | The named surfaces. The mesh follows | Dual time stepping |
| Aeroelastic section | An airfoil on springs | The section data |
| External positions | The named surfaces, from your files | One file for each time step |
| Wind gust | Nothing. The gust is added to the flow | The gust settings |

**Motion Definition** opens all settings of the motion in a window of its own. The column shows the same values.

The groups are **Zone Motion**, **Frame Velocity Ramp**, **Moving Boundaries**, **Mesh Deformation**, **External Surface Positions**, **Aeroelastic Section** and **Wind Gust**.

SU2 does not make new cells during a run. SU2Flow refuses AEROELASTIC_RIGID_MOTION with a motion that is not zero, EXTERNAL_ROTATION, and RIGID_MOTION with a DG solver, because SU2 8.6.0 does not apply their settings. Without such a motion AEROELASTIC_RIGID_MOTION is the same as AEROELASTIC. It also refuses an AEROELASTIC surface together with RIGID_MOTION, and DEFORM_MESH= YES together with an AEROELASTIC or EXTERNAL surface. SU2 8.6.0 runs these, but the mesh or the wall then moves wrongly.

### Reference Values

**Geometry** holds the reference length, area, half span and moment centre. **Flow** holds the free stream and the scaling of the equations. These values set the force and moment coefficients.

Results of a run with scaled numbers are shown in real units. To see the stored numbers, tick **Show scaled results as stored** on this page. The case and the files stay as they are.

For a 2D case enter the area for one unit of depth. **Use FoamMesh Value…** offers sizes from a FoamMesh import. It does not work in US units.

## 6. Solution pages

### Numerical Conditions

| Group | Use |
|---|---|
| **Pressure-Velocity Coupling** | Only for the pressure-based solver |
| **Discretization Schemes** | Time scheme, gradients, convection schemes and limiters for flow, turbulence, species and heat |
| **Under-Relaxation and CFL** | CFL number, CFL adaption and relaxation |
| **Limits** | Temperature limits |
| **Improve Stability** | Coefficients of limiters and sensors |
| **Convergence Criteria** | The field to watch, the residual limit and the Cauchy test |

The buttons **Advanced**, **Linear Solvers**, **Scheme Overrides** and **Relaxation Overrides** open further settings, each in a window of its own. You can keep it open beside the page. Both show the same values. **Reset to Defaults** puts the settings of this page back. The groups have a fixed order, and the important ones are open. Other settings are under **More settings**.

### Monitors

The page is a list of monitors. A monitor gives a value during the run: it can print it in the console, write it to the history file and plot it. Choose **Add**:

| Heading | Entry | Use |
|---|---|---|
| **Forces** | **Forces…** | Lift, drag, forces and moments as coefficients, on one list of boundaries |
| | **Force report…** | One force or moment, as coefficient or in N, also along a direction or on boundaries of its own |
| **On boundaries** | **Flow through boundaries…** | Mass flow, pressure and other ready-made averages on boundaries |
| | **Heat flux…** | Heat flow and highest heat flux on boundaries |
| | **Surface report…** | A field over boundaries: average, integral, flow, area, deviation, uniformity or difference |
| **At a point** | **Point…** | A field value at one point |
| | **Pressure probe…** | Pressure history of a transient run, for sound analysis |
| **Of the whole case** | **Structure…** | Stress, load steps and reference values of a structure case |
| | **Rotor and propeller…** | Thrust, torque and figure of merit |
| | **Turbomachinery…** | Efficiencies and stage values |
| | **Solver values…** | CFL number, time step and work of the linear solver |
| **From other outputs** | **Formula…** | A formula of other history outputs |

An entry is gray if the case cannot use it, and its hint gives the reason.

Each kind has its own window. Give the name and the report, press **Select…** to choose the boundaries, and tick **Print to console**, **Write to file** and **Plot**. A plot also writes to the file. Forces, flow through boundaries and heat flux use lists that SU2 has once per zone, so forces and heat flux share their boundaries. The force values of every run are in the history file, because the force report reads them.

- The box **Enabled** switches a monitor off without deleting it. A double-click or **Edit** opens it. **Delete** removes it, and you can undo that.
- Forces, flow through boundaries and heat flux of an opened case appear in the list. Opening a case changes none of its settings.
- **Write Interval of All Monitors** sets how often values are written.
- While the solver runs, a monitor opens for reading only.
- The charts open when a run starts, one for each monitor with **Plot**. A force monitor has one chart for each quantity. **Charts…** shows or hides them.
- **More settings** holds the table **Monitored Boundaries** (forces, surface output and averages), the surface averaging method and the lists of output fields.
- With several zones, choose **Whole case** or a zone in the window of the monitor. SU2 writes a zone value only if **Per-Zone History Files** (`WRT_ZONE_HIST`) is on.

**Report types of a surface report**

| Report type | Value |
|---|---|
| Area-weighted average, Area integral | Mean or sum of a field over the area |
| Mass-flow-weighted average, Mass-flow-weighted integral | The same, weighted with the mass flow. Over several boundaries the average counts each one with the amount of its flow. Not possible on walls and symmetry planes |
| Mass flow, Volume flow, Area, Heat flow through walls | No field is needed |
| Standard deviation, Coefficient of variation | How much a field varies over the area |
| Uniformity index | 1 for an even field, lower for an uneven one |
| Difference of area averages, Difference of flow averages | Average on **Boundaries** minus average on **Boundaries to subtract** |

In **Flow through boundaries…** the solver gives one value for each boundary, and for an average also their sum. Read the values of the boundaries, or use a surface report for one average over all of them. **Pressure drop** is the second boundary minus the first. The window names both, for example *Pressure drop = inlet minus outlet*. Change the order under **More settings → Monitored Boundaries**.

**Advanced settings of a monitor**

- **Separate values for each boundary** adds one value and one curve for every boundary.
- **Also write the time average** adds the average over the time steps. It needs a time-dependent run.
- **Stop the run when the value has settled** ends the run early. All chosen values must settle. The limits are on **Numerical Conditions**.
- **Average in the chart, last iterations** draws the mean of the last iterations as a second curve. The history file does not change.

For the pressure probe enter the coordinates, or use **Pick on viewport**. The probe takes the nearest mesh point and shows the distance. A probe needs a time-dependent run.

**Duplicate Output…** copies an output under a new name. A formula can use probe values from one inner iteration before. For exact sums, combine the columns of the history file after the run.

### Custom Outputs

**User-Defined Outputs** holds the outputs that SU2 calculates during the run. **Write to** chooses the history file, the screen and the volume file, and how often SU2 writes. Add the name of your output to the history or volume list. Otherwise SU2 calculates it and does not write it.

### Expressions

An expression makes a new field from a result. SU2Flow calculates it. SU2 does not need it. You can write expressions before a run. They are checked again when a result is loaded.

1. Choose **Add**. Give a name and an expression, for example `Pressure - 101325`.
2. Press Ctrl+Space for the field names. Write a component as `Velocity.x`.
3. Choose **Add as a field** to add the field to the result.

Right-click an expression to take its field out of Results. An expression cannot mix point fields and cell fields. **User Functions** keeps formulas that you use often. **Custom Objective** is the objective for the adjoint solver.

### Initialization

**Start From** is the first choice:

| Start From | What happens |
|---|---|
| **Typed values** | The run starts from the values that you type on this page |
| **A boundary** | Choose an inlet under **Boundary**. Its values fill the initial values at once. One Undo (Ctrl+Z) takes them back |
| **An earlier result** | The run starts from a solution file. Choose it with **Browse…**. The initial values still set the reference state |

- **Initialization Method**: the start option of incompressible and flamelet cases.
- **Initial Values**: velocity, temperature, density, turbulence and species.
- **Section Values**: flame and spark regions of flamelet cases.

Free-stream values also change the far-field boundary and the coefficients. Check them after you fill them.

### Run Conditions

| Group | Use |
|---|---|
| **Time Control** | Iterations, time step and inner or outer iterations |
| **Start and Stop** | Number of time steps and end time. A link leads to **Start From** on Initialization |
| **Data Writing** | Output files, how often, the fields in the volume file and the **Boundaries in the Surface Files** |
| **Data Format** | Table format and number of digits |

To see pressure and Mach number later, keep a volume file such as `PARAVIEW` in the output files. For the averages add `TIME_AVERAGE` to the volume output of a time-dependent run.

### Run

**Process** shows the state, the last iteration and the run folder. The process number, the start time and the table are under **Details**. **Input Files** lists the files of the case with path, size and date, and **Browse…** for each. **Running mode** is **Live** for the open case or **Batch** for a list of cases.

| Button | Use |
|---|---|
| **Generate & Run** | Write the configuration, check it and start SU2 |
| **Run Solver Only** | Run a saved .cfg file as it is. The project does not change |
| **Continue From Last Result** (**Continue From Latest Time** in a time-dependent case) | Go on from the last restart, also after a stop and with several zones |
| **Stop now** | End the run. A steady run first ends its iteration, a run in time its time step. SU2 then writes the restart file. Save the project with **File → Save** |
| **Generate**, **Show**, **Validate** | Under **Configuration tools**: write, show or check the configuration |

A run saves its project first. A new project asks once where to keep it before the first run. SU2Flow checks the case before the start. It stops when a file is missing or when settings do not fit together. The message names the setting. When the run ends, a message over the view says whether it finished, stopped or failed, with the last iteration and the time taken. The result loads by itself. After a failed or stopped run **Show Run** opens the page. The message goes with a click in the view, with **Close** or when the next run starts. It is also under Notifications. A batch gives one message for all its cases.

A restart file from a run with another turbulence model starts with wrong turbulence values. SU2Flow then asks before the start. SU2Flow remembers the folder of extra input files with the project, but it does not copy these files into the project.

**Continue with several zones.** A steady run starts each zone from its own file. The mesh, the solver, the turbulence model and the energy setting of each zone must be the same. A run in time needs a fixed time step.

**Continue with moving meshes and structures.** A run in time also goes on with rigid motion, moving walls, deforming meshes, structures and fluid-structure cases, in one zone or several. SU2Flow moves the centres of the motion and of the moments to the place that they had at the stop. SU2 does not save them. Leave these centres in the project as you entered them at first.

- A fluid-structure run with the second-order time scheme can differ slightly after Continue. In our test the difference was about 0.002 %. The first-order scheme had no such difference.
- If a zone at rest touches a zone with `RIGID_MOTION`, give the zone at rest `RIGID_MOTION` too, with zero rates. Otherwise SU2 keeps the first contact between them. The check before the run names it.
- An aeroelastic run (`AEROELASTIC`) goes on with the pitch and plunge that it had at the stop. SU2 does not save them. SU2Flow calculates them from the last four saved time steps and writes them into the memory of SU2 before the first iteration. The Console then says "The pitch and plunge of the last run are restored." If this does not succeed, SU2Flow stops the run and says why.
- `AEROELASTIC_RIGID_MOTION` goes on in the same way. With `RIGID_MOTION` or `DEFORM_MESH= YES`, SU2 8.6.0 calculates an aeroelastic surface wrongly, so SU2Flow refuses such a case before the run. An old run of this kind cannot go on. SU2 also cannot run `AEROELASTIC` in a case with several zones. The check before the run says so.

**Force Stop.** After you stop a run, a window waits until SU2 has ended its iteration and written its files. This can take minutes on a large mesh. A time-dependent run with dual time stepping first ends the time step that it computes, so no finished step is lost. If you save only every few steps, SU2Flow lets SU2 write the restart file in every step and removes the extra ones again, except the newest. The other result files keep your interval. An explicit run in time and a run with a fixed lift (`FIXED_CL_MODE`) end at once and keep only the restart files that are already saved. SU2Flow names the saving interval of a fixed-lift run before the start. If SU2 does not react, choose **Force Stop**. It asks first and names the last restart file. You lose the steps after that file. If SU2 is writing its restart file at that moment, the file is damaged. If a run still goes on when you open its project again, SU2Flow follows it and offers **Stop now** and **Force Stop** again.

**Batch.**

1. Under **User Parameters** choose **Edit** and enter SU2 settings, for example `AOA`. For the second value of a list write `CFL_ADAPT_PARAM[2]`.
2. Choose **Generate** for sample cases, or **Import** for an .xlsx or .csv file. Methods are **Maximin LHS**, **Sobol** and **Full Factorial**.
3. Right-click the cases and choose **Schedule Calculation**.
4. Choose **Start Batch Calculation**.
5. Right-click a finished case and choose **Load**.

Each case has its own folder. A failed case does not stop the next one. A batch uses the process count of **Parallel → Environment** for each case. All cases use the same mesh.

## 7. Results pages

The result of a new run loads by itself. Otherwise load a result first. Loading can be cancelled. Every graphic, report and plot is saved with the project.

### The bars around the view

- **New** adds a surface, graphic, report or plot. **Capture** makes an image, a recording or an animation. **Save** keeps a scene.
- The options bar over the view has the common settings of the graphic. **All...** opens every setting. **Copy settings to...** gives them to another graphic of the same kind.
- The time bar chooses the time and plays the result. **Follow latest** shows new times while SU2 runs. Plots and reports use the same time.
- Tools at the view: **Select**, **Probe**, **Charts**, **View**, **Clip plane** and **Display**. **View** has the axis directions, **Isometric**, **Fit**, **Fit to the body**, the background and the color map. A click on a section plane only selects it. **Move this plane** opens Section.
- **Add note** (type, then click) and **Add dimension line** put text and lengths in the view.
- The **Look** panel sets opacity, one color and the hidden sides. It acts on the picture at once. The drawing modes of the 3D view (**Points**, **Surface**, **Surface With Edges**, **Wireframe**) also act on the graphics.

**Units.** The unit comes from the run that wrote the file. A file from outside has no unit. Heat transfer and flow reports can be refused when the run is not known.

### Surfaces

A surface is a place to draw or measure on. Choose **New** and a kind:

| Group | Kinds |
|---|---|
| **Cuts** | **Plane**, **Disk**, **Parallelogram**, **Sphere** |
| **Boundaries** | **Boundary group** |
| **From values** | **Iso-surface**, **Iso-clip**, **Region (expression, section, box)** |
| **Lines and points** | **Line**, **Rake**, **Curve (spline, polyline, arc)**, **Point** |
| **Derived** | **Parallel planes**, **Cylinder / cone**, **Threshold of a surface**, **Slice of a surface (lines)**, **Merge surfaces**, **Offset from walls**, **Wall-adjacent cells**, **Streamlines**, **Voxel resample** |

- **Live preview** updates the model while you type. **Show drag handles on the model** lets you move the surface with the mouse.
- **Pick** takes a point from the model.
- **Values on it** chooses cell values or values interpolated to points.
- **Size and export** measures the surface and writes it to a file.
- **Write after the run** exports the surface from every saved volume of the next run. The files are in `SurfaceSamples` in the run folder.
- **Use it** draws, measures or plots on the surface.

A surface that a graphic or report uses cannot be deleted.

**Cell selection.** It selects whole cells by conditions, for example a temperature above a limit. Choose **+ Add condition**, or type a condition under **Quick entry**. **Evaluate** counts the cells. You can plot them, report on them or export them.

**Section plane.** The section tool cuts the model with a plane. Move it with **Position** or **Offset**. **Copy plane here** keeps the plane as a surface. **Sweep** moves it through the model.

### Graphics

Choose **New** and a kind:

| Kind | Shows |
|---|---|
| **Contour** | A field as colors on surfaces |
| **Vectors** | Arrows of a vector field. Leave **Scale factor** empty for an automatic size. A number is the length of the arrow, in the length unit of the mesh, for a vector of 1 |
| **Contour on mid-plane**, **Vectors on mid-plane** | The same on a plane through the middle. |
| **Streamlines** | Lines that follow the flow |
| **More graphics** (heading) | Holds the entries from here down |
| **Vortex cores (Q, λ2)** | Vortices from Q, λ2, swirling strength or helicity |
| **Oil-flow lines on a wall** | Flow lines on walls |
| **Zone surfaces** | The surface of a zone |
| **Mesh-quality fields** | Quality of the cells |
| **Mesh display** | The mesh |

Each graphic has tabs:

- **Data**: field, component, surfaces and time.
- **Levels**, **Glyphs**, **Sampling**, **Seeds**, **Integration** or **Style**: the settings of that kind.
- **Color**: color map, range, logarithmic scale and legend.
- **Display**: opacity, edges, light and viewports.
- **Filters**: clip, threshold, warp and contour lines.

Notes:

- Every field of the loaded result is in the lists. A short restart lacks pressure and Mach number. See **Result after a run** in section 3.
- A result without a velocity field still shows streamlines, arrows and vortex measures. The velocity is computed from momentum and density.
- A contour of a structure case has **Show deformed**.
- Saved graphics follow the newest result on the same mesh. If a field is missing, the message names it.
- Helicity needs a 3D case.
- Oil flow needs `Skin_Friction_Coefficient` and a viscous 3D run. With several zones, each zone with a viscous wall offers its walls.
- Pathlines through time need several times.

### Plots

Choose **＋ New plot** and a kind:

| Kind | Shows |
|---|---|
| **Along a line** | Fields on a straight line |
| **Along a curve** | Fields on a curve through your points |
| **Around a wall** | Fields along boundaries that a plane cuts. **Also cut** adds boundaries to the section. **Negative values at the top** turns the axis |
| **Over time** | A monitor, probe, report or the history of the SU2 run, such as lift, drag and residuals, over time or iteration |
| **Frequency (FFT)** | The spectrum of a time series |
| **Histogram** | How often each value occurs |
| **Field vs field** | One field against another |

The page goes from top to bottom: kind, place, Y axis, X axis, times, comparison, appearance and image export. Choose **Plot** to draw. **Export CSV** writes the data.

- You can add measured data from a CSV or .dat file, or another plot.
- **Divide by the largest value** and **Non-dimensional with Reference Values (U∞, p∞, ρ)** scale the values.
- The FFT removes the mean and a straight drift first. A pure tone can read up to about 1 % lower. The samples must have equal time steps.

**Pressure spectra.** Choose **Case Tools → Run tables…**, select the history and choose **Acoustics…**. Select the pressure columns. Give the time column or the sample rate. Check the pressure unit, because the level in dB needs Pa. **Export spectrum…** writes a file.

### Reports

**Quantities** has the kinds **Force**, **Surface**, **Volume**, **Point**, **Flux**, **Collateral fields** and **Function**. Choose **＋ New**, fill the rows and choose **Compute**.

- **Over time** makes one row for each time.
- **Per surface** gives one row for each surface and then the total.
- **Units** shows the result in another unit.
- **Show in scene** writes the value into the picture. It follows every new calculation.
- **Export…** and **Copy** give you the table.
- **Force** works for every flow run, also incompressible, scaled, axisymmetric and in US units. It belongs to the run of the loaded result and uses its settings.
- Force coefficients use the page Reference Values.
- An axisymmetric case uses the weighting of the run. For a file from outside, the values are for one unit of depth. The report says so.

**Case report** makes a document of the case. Choose the sections and the images, then **Preview** and **Export report**. You can save your choices as a template.

### Scenes

A scene is a saved look: which graphics are shown, how, and from where.

- **Saved scenes**: choose **＋ Save the current view as a scene**. **Apply** brings it back. **Update from view** replaces it.
- **Scene tools**: views, background, light, notes, scale ruler, logo, mirror image, periodic copies, several viewports and camera path.
- **Screenshot**: size, dots per inch, background and file.

**Framing** of a picture is **Fit the model** or **As on the screen**, which writes the view as you zoomed it.

**Publication preset** gives a white background without mesh lines. **Compose views into one image** puts several views into one picture.

### Animations

Choose **＋ New animation** and a kind: **Time playback**, **Orbit**, **Camera path** or **Section sweep**. Set the range, the step, the frame rate and the format. **Preview** plays it. **Render** writes the file. **Cancel** stops the work and keeps no part of the file.

A camera path needs two or more saved views. A section sweep needs a plane clip.

### Images

This page lists all pictures: graphics, plots, charts, scenes and saved files. Select what you want and choose **Export**. **Export as** offers the presets. **Save as preset…** keeps your own. The dashed box in the preview shows the part that is written. **Draw pictures** draws the pictures that are missing.

### SU2 surface files and run tables

**Case Tools → Surface files…** shows the surface output of a run by boundary. Means are weighted by length in 2D and by area in 3D. **Compare with displayed solution** shows the difference to the loaded result.

**Case Tools → Run tables…** shows the history. **Compare with** adds a second run. **Station profile** shows the values of wing stations. For an optimization it lists each design and its result.

## 8. Optimization

The outline has the heading **Optimization** between Solution and Results. When a loaded case is an optimization or adjoint case, the heading is highlighted, names the kind, for example **Shape optimization · Discrete adjoint**, and unfolds. In other cases it is folded. A click on the heading folds or unfolds it, and the project remembers your choice. A case that only has an FFD box shows **FFD box** in grey.

| Page | Use |
|---|---|
| **Objectives** | What SU2 should reduce or increase |
| **Constraints** | Limits that the design must keep |
| **Design Variables** | What may change, for example Hicks-Henne bumps or FFD control points |
| **FFD Boxes** | Boxes around the part that changes shape |
| **Adjoint** | Settings and files of adjoint runs |
| **Settings** | Optimizer, gradients, geometry evaluation, structural optimization and inverse design |
| **Run Optimization** | Check, start and stop an optimization, an adjoint run or a mesh deformation |
| **Design History** | The designs of the last optimization, with their objectives and constraints |

- Type a part of a name in **Name** or **Kind** to find an entry, such as drag or thickness. SU2 names such as DRAG work too. The open list shows both names.
- Choose a design variable to see its values. A Hicks-Henne bump has one box for the surface (0 lower, 1 upper) and one for the bump location.
- The labels of FFD indices show the range of the box in the mesh. A CGNS mesh is not checked for FFD boxes.
- The kind of problem (direct or adjoint) is set on **Setup → General**. Each page has a link to it.
- On **Run Optimization**, **Review inputs** checks the case. **Run locally** starts it. **Stop now** ends the run, and SU2 writes its files first. This can take minutes. **Create solver package…** writes the files for a run elsewhere.
- File names that are not set are added to the copy that runs. **Review inputs** lists them. The project stays as it is.
- On **Design Variables**, **Add Series…** adds many variables from a few values and **Import…** takes those of a configuration file. Marked rows can be copied.
- FFD boxes are drawn in the view while you edit them. **Around the boundary** with a **Margin** fills in the corners. Boxes of the mesh are listed **From the mesh (read only)**, with **Copy to the project**.
- **Design History** shows the value and limit of each constraint. **Plot** draws a quantity over the design number. Click a design to see its surface. **Open run tables…** has all columns.

**Adjoint.** Finish a direct run first. SU2Flow takes the solution of your newest finished direct run with the same mesh and solver. **Review inputs** names the run and lists flow settings that differ. Under **Starts from** you can choose another run or a file with **Choose file…**. SU2Flow stops when your solver does not evaluate the objective, because SU2 would give a zero gradient. This check does not cover multizone cases and continuous adjoint cases.

**Optimization.** Use SLSQP when you have constraints or bounds. CG and BFGS ignore them, and Powell uses no gradient. SU2Flow stops a job that would ignore a setting. One step can need many solver runs.

**Mesh deformation.** Give the output mesh a new name. After the run choose **Review deformed mesh…** on the same page. It shows the largest movement and the smallest cell measure. Accept the mesh with **Replace mesh**.

## 9. Scripts and the document API

Choose **Settings → Start program API for this session…**. The window shows an address on this computer and a token.

The API is locked. Only a program that this build trusts can use it. The trusted public keys are part of the build, and no setting adds one. This build trusts no program yet, so it refuses every command. A trusted program can do what you can do in the window. It can start and stop runs, open other projects and delete run output.

**Settings → Local API, on at every start…** is a second server with the same commands and the same lock. It is off by default.

How a program gets in:

1. It asks `GET /v1/handshake` with the token of the window in the header `Authorization: Bearer <token>`. The answer holds a random text, the challenge. It is good for one try and for a short time.
2. It signs the challenge with its private Ed25519 key. The answer names the exact text to sign under `signs`.
3. It sends `challenge`, `key_id` and `signature` to `POST /v1/handshake`. The answer holds a session token.
4. It sends the session token with every other request. The session ends with `DELETE /v1/handshake`, after a time without requests and when the server stops.

| Answer | Meaning |
|---|---|
| 401 `unauthorized` | No token, or a token that is not valid |
| 403 `client_not_trusted` | The token of the window alone, or a signature that no trusted key made |
| 429 `too_many_attempts` | Too many wrong signatures. Wait for the time in `Retry-After` |

A program that starts SU2Flow itself can hand over its own public key for that one window with `--api --api-trust-pipe NAME`. The window then trusts that key only.

| Request | Use |
|---|---|
| `GET /v1/catalogue` | All commands with their arguments |
| `GET /v1/fields/CFL_NUMBER` | Read one setting |
| `PUT /v1/fields/CFL_NUMBER` | Change it, for example with `{"value":"2.5","raw":true}` |
| `POST /v1/ops/config.preview` | Run a command. This one shows the configuration. Send `{}` when a command has no arguments |
| `GET /v1/jobs` | List the requests of this session |
| `GET /v1/jobs/{id}` | Read the state or the result of one request |
| `DELETE /v1/jobs/{id}` | Cancel a waiting command. A running one stops only if it supports it |
| `GET /v1/events?after=0&wait=20` | Wait for news, at most 25 seconds |

- A command that takes longer than 15 seconds answers 202 with a job id. Read the result with `GET /v1/jobs/{id}`.
- Cancelling a job does not stop SU2. Use `run.cancel` for that.
- A GET request with a body is refused with 400. A request may hold 1 MB.
- Apply or revert your open edits first. An open dialog in the program can block commands.
- Most file names are relative to the project folder. Paths outside it are refused. Project commands take full paths.
- The API ends when you change or close the project by hand. It continues after a confirmed project command.

### Commands that need confirm

116 of the 935 commands have the argument `confirm`. They start or stop SU2, delete or replace something, change the project or open another program. They refuse until you send `confirm=true`. Where a `.plan`, `.preview` or `.review` command exists, read its answer first.

| Part | Commands |
|---|---|
| Runs | `run.start`, `run.continue`, `run.cancel`, `run.force_stop`, `run.kill`, `run.existing_case`, `run.inputs.set`, `run.batch.list.open`, `run.batch.cases.delete`, `run.batch.case.initialize`, `run.batch.file.import`, `run.doe.import`, `run.batch.start`, `run.batch`, `run.stop`, `workflow.generate`, `workflow.cancel` |
| Batch | `batch.stop`, `batch.clear_cases`, `batch.remove_case`, `batch.remove_invalid_cases` |
| Output files | `case.delete_results`, `case_tools.time_dirs.clean`, `case_tools.post_processing.clean`, `case_tools.folder.open` |
| Project and program | `window.project.save_copy`, `window.terminal.open`, `window.project.open`, `window.project.new`, `window.project.close`, `window.project.save_as`, `app.quit`, `app_settings.recent_projects.clear`, `app_settings.solver_environment.validate`, `app_settings.solver_environment.set` |
| Mesh and zones | `mesh.delete`, `mesh.import.run`, `mesh.import.zones`, `mesh.transform.apply`, `mesh_interfaces.coupling.save`, `zones.remove`, `cell_zones.condition.copy`, `cell_zones.rotor_disk.set`, `cell_zones.rotor_disk.deactivate`, `dynamic_mesh.model.set`, `dynamic_mesh.motion_definition.add`, `dynamic_mesh.motion_definition.update`, `dynamic_mesh.motion_definition.remove`, `dynamic_mesh.motion_type.set`, `dynamic_mesh.moving_boundary.update`, `dynamic_mesh.moving_boundary.preset` |
| Setup | `boundary.copy`, `boundary.type.reset`, `boundary.type.set`, `boundary.cyclic.set`, `general.steady_result.to_initial`, `inputs.inlet_profile.use`, `models.cantera.apply`, `monitors.remove`, `objects.delete` |
| Materials | `materials.liquid.apply`, `materials.transport.apply`, `materials.solids.apply`, `materials.apply`, `materials.offer.apply`, `materials.fluid.apply`, `materials.mixture.apply`, `materials.solution.apply`, `materials.species_diffusion.apply`, `materials.nonequilibrium.set_composition`, `materials.material.restore`, `materials.user_library.update`, `materials.user_library.delete`, `materials.user_library.import_entry`, `materials.user_library.save_spec`, `materials.user_library.save_material`, `materials.user_library.transfer_apply`, `materials.database.set`, `materials.library.add`, `materials.add`, `materials.remove`, `materials.species.remove` |
| Expressions | `expressions.expression.remove`, `expressions.function.remove` |
| Results | `results.scenes.montage`, `results.expressions.remove`, `results.expressions.remove_function`, `results.scaffolds.remove`, `results.cell_selections.remove`, `results.graphics.remove`, `results.graphics.remove_display_item`, `results.graphic_edit.item_remove`, `results.graphic_edit.copy_settings`, `results.graphic_edit.colormap_default_clear`, `results.scenes.macro_delete`, `results.surfaces.prefs_forget`, `results.media.remove`, `results.media.save_recipe`, `results.scenes.macros_save`, `results.surfaces.prefs_set`, `results.reports.remove`, `reports.quantity.remove`, `results.reports.case_report_template_save`, `results.reports.case_report_template_delete`, `results.reports.case_report_template_rename`, `results.scenes.view_delete`, `results.monitors.remove`, `results.graphic_view.video_record`, `workspace.animations.delete`, `workspace.scene.delete`, `workspace.display_state.delete`, `workspace.graphic_editor.reset`, `workspace.plot_editor.delete`, `workspace.quantities.definition.save`, `workspace.report.delete`, `workspace.plot.delete` |

Three material commands ask only when they replace an entry of your library: `materials.user_library.import_entry`, `materials.user_library.save_spec` and `materials.user_library.save_material`.

### Changed for scripts

- `mesh.delete` answers with `cleared_su2flow_monitors`. The old name of this key is gone.
- Marker lists have the key `markers`. It was `patches`.
- `mesh.transform.apply` and `reports.quantity.remove` need `confirm=true`.
- `window.project.open` no longer has the argument `load_mesh_only`.
- The jump values of an actuator disk have new names for the two Mach ranges. See `boundary.fields.get`.
- Commands that SU2 cannot use are gone. An unknown command gives an error.

`ApiReference.html` lists every command with its arguments. The material commands are also in `app/classic/su2flow_ui/base/material/library/API.md`.

## 10. Older projects

- Projects of earlier SU2Flow versions open here and keep their content. Names, notes and paths stay as they were.
- Items that SU2 cannot use, such as particle tracks, stay in the project. They are not drawn, and the log names them once.
- **A project that you save with this version does not open in an earlier SU2Flow.** Keep a copy if you still need the older program.
- Your settings of the earlier version are taken over once. The old folders are not changed.

## 11. Limits

- SU2Flow writes and reads for SU2 8.6.0 only.
- The Linux desktop was tested under WSL, not on a PC that runs Linux itself.
- Runs with several MPI processes were not tested. The SU2 build on the test computer has no MPI.
- There is no far-field sound (FW-H). SU2 8.6.0 does not have it.
- There is no remeshing during a run. A mesh keeps its cells.
- `SAVE_LIBROM` needs an SU2 build with libROM. Any other build stops at the first output. Runs with several zones ignore it.
- Binary Tecplot files need a TecIO library in the variable `SU2FLOW_TECIO`.
- After you open a project again, **Force Stop** is offered only if SU2Flow can identify the process of the run.
