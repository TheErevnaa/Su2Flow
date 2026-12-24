# SU2Flow desktop guide

SU2Flow is an independent window for SU2 8.6.0. You prepare a case, run it and look at the result in one program. SU2 itself is not included.

Names in **bold** are the texts on the screen. On Windows SU2 runs inside WSL. On Linux it runs directly. The Linux desktop was tested in Ubuntu under WSL, not on a PC that runs Linux itself.

New here? Install with `INSTALL.md`, then do the first tutorial in section 1.

## 1. Start

### Install

Follow `INSTALL.md`. Then start the program with `SU2Flow.cmd` on Windows or `sh SU2Flow.sh` on Linux, in the folder where you extracted it.

### Tell SU2Flow where SU2 is

Set these variables before you start the program.

| System | Variable | Value |
|---|---|---|
| Windows | `SU2FLOW_WSL_DISTRO` | Name of the WSL distribution. Default: `Ubuntu-22.04` |
| Windows | `SU2FLOW_WSL_RUN` | Linux folder that holds `SU2_CFD` |
| Linux | `SU2_RUN` | Folder that holds `SU2_CFD` |

Without these variables SU2Flow looks for `SU2_CFD` on the Linux path and then in `~/su2_v8.6.0/install/bin`. Another SU2 version is refused.

Open **Settings → Solver Environment** and choose **Check SU2** to test the installation. The boxes in this window are used for the check only. They are not stored.

### First tutorial: flow over a bump in a channel

This is the SU2 tutorial *Inviscid Bump in a Channel*. It is small and needs one processor.

**Get the files.** Choose **Help → Tutorials** to open the SU2 tutorial pages. From the folder `compressible_flow/Inviscid_Bump` of the SU2 tutorials you need two files: `inv_channel.cfg` and `mesh_channel_256x128.su2`. Put both into one folder of your own. SU2Flow does not change them.

1. Start SU2Flow. It opens with an empty case. Choose **File → New Project…**, give a name and a folder.
2. Choose **File → Open SU2 configuration…** and select `inv_channel.cfg`. The pages now show the settings of the tutorial.
3. Choose **File → Load Mesh → SU2 (\*.su2)…** and select `mesh_channel_256x128.su2`. The 3D view shows the channel.
4. Open **Run Conditions**. Under **Time Control** set the number of iterations (`ITER`) to `300` and press Enter. The file asks for 999999, which means: run until the residual is small enough. 300 steps are enough for a first look.
5. Open **Run**. Choose **Validate** under **Configuration tools** to check the case.
6. Choose **Generate & Run**. The console and the residual chart show the progress. Wait until the status says that the run is finished.
7. Choose **File → Load latest SU2 run result**.
8. Choose **View → SU2 point field → Pressure**. The colours show the pressure in the channel. **Clear field** in the same menu takes them away.
9. Choose **File → Save**.

If something stops you:

| Message or sign | What to do |
|---|---|
| SU2 is not found | Check the variables above, start SU2Flow again and use **Check SU2** |
| A missing case input is named | Select the folder of the extra files in **Case Tools → SU2 design and solver package…**, tab **Solver package** |
| Pressure is not in the list | The restart was loaded and not the volume file. The console gives the reason. See **Load latest SU2 run result** in section 3 |
| The run asks for one rank | Your SU2 build has no MPI. Set one process under **Parallel → Environment** |

### A case of your own

1. Choose **File → New Project…** and a folder.
2. Choose **File → Load Mesh** and load a mesh.
3. Set the solver under **General**, the models under **Models** and the material under **Materials**.
4. Give each boundary a condition under **Boundary Conditions**.
5. Set the iterations under **Run Conditions**.
6. Choose **Run → Validate**, then **Generate & Run**.
7. After the run choose **File → Load latest SU2 run result** and open the Results pages.

## 2. The window

- **Outline**, on the left: the pages in the groups Setup, Solution and Results. Type in **Filter outline...** to find a page. Some pages are grey until a mesh is loaded.
- **Settings sheet**: the page that you chose.
- **3D view**: the mesh or the result.
- **Output**: console, residuals, monitors and charts.
- **Bottom bar**: cells, boundaries, 2D or 3D, the last mesh check and the length unit.

You can change the arrangement in the View menu. See section 3.

### How a page works

- Rows are in groups. Each value has its own box, with its unit. Type one number into each box. A pasted list such as `1,0,0` is marked and not split.
- A page shows only the rows that act in your case, that are already set, or that you are editing.
- The closed group **SU2 settings** at the end of a page holds all other SU2 settings of that topic.
- **Apply SU2 edits** writes your changes to the configuration. **Revert pending edits…** discards them after a question.
- With several zones, a selector at the top chooses the master or a zone. Your edits go to that configuration.
- A value that SU2 cannot use is refused. The message is at the box and your text stays. An amber border marks a value outside the documented range. You can still use it.
- The Tab key goes to the next box in reading order.
- If a page says **Choose a solver in General → SU2 settings to see applicable options.**, set the solver first.

## 3. Menus

### File

| Entry | Use |
|---|---|
| **New Project…**, **Open Project…**, **Open Recent** | Start or open a project. A project is a folder that ends in `.su2flow` |
| **Save**, **Save Project As…** | Save here, or in a new folder |
| **Save As** | Save the settings, the mesh, surface outputs, macros and picture settings as a new project, and continue there. A case input folder in the project is copied too. Runs and results stay in the old project |
| **Load Mesh** | See the next table |
| **Close Project**, **Exit** | Close the project or the program |
| **Load SU2 point solution…** | Load one result file |
| **Load SU2 time series…** | Load several times of a run |
| **Load latest SU2 run result** | Load the last run of this project |
| **New SU2 configuration…**, **Open SU2 configuration…** | Work with a .cfg file |
| **Manage SU2 zones…** | Add or unlink zone configurations |
| **Save SU2 configuration as…** | Write the .cfg file. A master also writes its zone files |

| **Load Mesh** entry | Use |
|---|---|
| **SU2 (\*.su2)…** | A text mesh for SU2. A file with comments or blank lines inside its points, elements or boundaries is refused, because SU2 reads them as data |
| **Convert CGNS to SU2…** | Makes an .su2 mesh from a CGNS file and loads it |
| **SU2 zone meshes…** | One mesh file for each zone |
| **FoamMesh (.foammesh)…** | An SU2 export of FoamMesh |

**Result after a run.** SU2 writes short restart files by default. They hold only the solution variables. **Load latest SU2 run result** opens the volume file when every value of the restart is the same in it. Otherwise it opens the restart. The console gives the reason and names the output to switch on. **Continue From Latest Time** always uses the restart.

**Time series.** Choose the files and give the time of each one. **Fill times** makes a regular interval. **Join restarted runs…** puts several runs on one time axis. A later run replaces the frames of the earlier one. **Add index files…** reads .vtm, .pvd and .series files when you load several zones. With several zones, **Choose index…** does the same for one time.

**CGNS.** SU2Flow reads files with linear cells and explicit boundary sections. Structured zones become quadrilaterals or hexahedra. Zones are taken in alphabetical order. The console prints the order.

**FoamMesh.** The import fills in only the values that the file carries. It never guesses a boundary condition from a name. Afterwards use **Case Tools → FoamMesh boundary settings…**. When the mesh has a new revision, SU2Flow shows the differences first. It also names the mesh changes that you made in SU2Flow, because the new mesh comes without them. Your edits stay for boundaries that still exist.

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
| **FoamMesh Import Summary...** | What the import brought |
| **Scale**, **Translate**, **Rotate** | Change the coordinates. A list then shows the settings that depend on the position. Tick the ones to update |
| **Undo SU2 mesh transform** | Take back the last change |
| **Export SU2 mesh…** | Write a new .su2 file |

The file that you imported is not changed.

### Case Tools

| Entry | Use |
|---|---|
| **Check Mesh** | Quality and geometry checks. See section 4 |
| **Clean Intermediate Results** | Delete output between the first and the last step of finished runs |
| **Clean Post-Processing Data** | Delete surface files, history files and reports of finished runs |
| **Open Case Folder** | Open the project folder |
| **Validate Case Before Run** | Check the settings |
| **Preview Generated Files...** | Show the configuration that a run would use |
| **SU2 design and solver package…** | Optimization, adjoint and mesh deformation. See section 8 |
| **FoamMesh boundary settings…** | Conditions of an imported FoamMesh mesh |
| **Undo SU2 edit**, **Redo SU2 edit** | Take back or repeat the last applied setting. Grey when there is nothing to do |
| **Generate SU2 mesh-quality fields** | Quality values for each cell |
| **Check SU2 case** | Let SU2 check the case without a full run |
| **Review deformed mesh…** | Look at the mesh of the last deformation run, then accept or refuse it |
| **SU2 surface files…** | Tables of the surface output of a run |
| **SU2 run tables…** | History tables, station profiles and spectra |

The two clean entries show the number and the size of the files and ask first. Deleted files cannot be restored.

### View

| Entry | Use |
|---|---|
| **Terminal** | A terminal in the case folder. On Windows it opens the WSL distribution that runs SU2 |
| **Restore project view** | Leave a mesh preview |
| **SU2 result zone** | Choose the zone in the view |
| **SU2 point field**, **SU2 cell field** | Choose the field on the model |
| **SU2 solution time** | Choose the time |
| **Fluctuating pressure level…** | Reference pressure of the level in dB |
| **Relative velocity from grid velocity** | Adds the velocity minus the grid velocity as a field |
| **Co-rotating view** | Shows a turning mesh at rest |
| **Show resource usage** | Processor and memory load in the title bar |
| **Customise layout…** | Change the window arrangement |
| **Focus mode** (F11) | Show only the model |

The layouts **Classic**, **Setup**, **Run**, **Results** and **Focus** have the keys Alt+1 to Alt+5, in this order. **Collapse or expand the outline** is Ctrl+B. **Minimised to a tab** (Ctrl+\\) puts the settings sheet away. **Minimised to a chip** (Ctrl+\`) puts the output area away.

**Fluctuating pressure level.** The field appears in the field lists when three things are true: the run is time dependent, **TIME_AVERAGE** is in the volume output, and the pressure is in Pa. The level is 10 log10 of the mean square pressure fluctuation divided by the square of **Reference pressure (Pa)**. The value at the start is 0.00002 Pa. It is a local value and includes the pressure of vortices. It is not far-field sound. SU2 8.6.0 cannot calculate far-field sound.

**Time averages.** They start at `WINDOW_START_ITER`. The names `RMS[…]` are the mean of the square, not a fluctuation. In runs with stochastic backscatter, SU2 8.6.0 adds the xz values to `StochasticReynoldsStress_XY` and never fills `StochasticReynoldsStress_XZ`. The tooltip says so.

### Parallel

**Environment** sets the number of processes for a run. Choose **Serial — one SU2 process** or **Local MPI — multiple processes on this workstation**. Enter **MPI Processes** and choose **Apply**. SU2 divides the mesh itself. A serial SU2 build works with one process only. More processes than processor cores need Open MPI. Runs with several processes were not tested, because the SU2 build on the test computer has no MPI.

### Settings

| Entry | Use |
|---|---|
| **Theme** | Follow the system, light or dark |
| **3D view quality...** | Smoothing and transparency of the 3D view, and the graphics processor SU2Flow uses. On Windows, OK saves the processor in the Windows graphics settings. It applies the next time SU2Flow starts. **System default** puts back what was there before |
| **Local API...** | Let a program that this build trusts use the window. See section 9 |
| **Solver Environment** | Check the SU2 installation |
| **Start SU2 document API…** | Open the API of the open project for a trusted program. See section 9 |

### Help

**About** shows the version, credits and licences. **Tutorials** opens the SU2 tutorials in the browser.

## 4. Mesh check

Choose **Case Tools → Check Mesh**.

1. Set **Internal face angle threshold** and **Skewness threshold**.
2. Choose **Run SU2 mesh checks**.
3. Read the table. It also covers cell and boundary orientation, periodic pairs, zone interfaces, actuator disks and folded cells.
4. Tick **Highlight flagged cells and offer surface export** to see the cells on the model.

**Export table (CSV)...** saves the table. **Record SU2 quality on next run…** asks SU2 to write its own quality values in the next run. They belong to points and differ from the cell values of this table.

SU2 can turn reversed cells itself when `REORIENT_ELEMENTS` is on. The check shows how many it would turn. It does not change the mesh.

## 5. Setup pages

### General

**Solver** sets **Flow Type** (**Incompressible** or **Compressible**), **Mach number**, **Time** (**Steady** or **Transient**) and **Solver Algorithm**. **Transient** moves the number in `ITER` to `INNER_ITER`, because SU2 refuses `ITER` in a time-dependent run. **Review flow scheme** shows what a change of the scheme does. **Math problem** is under **Advanced**.

**Gravity and Buoyancy** switches gravity on. SU2 has a standard gravity and a body force with your own components.

**Operating Conditions** holds the free-stream or initial state of the flow.

**Generated SU2 8.6.0 Case Settings (read-only)** shows what the present configuration will run.

### Models

Select a model and choose **Edit**, or double-click it.

| Model | What you set |
|---|---|
| **Energy** | **Include** or **Not Include** for the energy equation |
| **Turbulence** | Model and corrections, free-stream values, transition, hybrid RANS–LES, rough walls and wall functions |
| **Radiation** | Off or P1. For P1: absorption, scattering, solver, start values and wall emissivity |
| **Species & Combustion** | Off, species transport or mixture. Species, start fractions, diffusion and inlet fractions |
| **Structural Mechanics** | **Analysis type**, **Thermal stress**, **Plane stress** |
| **User-defined Scalars** | Extra transported quantities with source terms |

Notes:

- The LM2015 correction of the transition model needs a 3D case.
- Emissivity of a wall is from 0 to 1.
- A heat source for the radiation or heat solver has a strength, a centre, three axes and a rotation about Z.
- The wall function choices depend on the solver. SU2Flow shows only the ones that act.

### Materials

There is one card for each configuration, because SU2 has one material per configuration. Open the card to see density, heat capacity, viscosity and conductivity.

The **+** button offers:

- **Import from the library**: gases, liquids, solids and mixtures from the supplied data.
- **Fit measured data**: paste a table or load a CSV file, choose the number of coefficients and the largest error, then fit.
- **Save to My Library…**: keep the material of this case.

**My Library...** opens your own materials. You can import, export, duplicate and delete them.

SU2 takes constants or polynomials, not tables of temperature and pressure. SU2Flow fits the data and shows the error. It refuses temperatures outside the stored range and an error above your limit. **My Library** does not take cases in US units.

Buttons beside some settings import single properties, for example **Import transport properties…**, **Import liquid density and Cp…** and **Import solid thermal properties…**. For the structural solver the supplied solids give the modulus of elasticity, the Poisson ratio and the density.

### Zone Conditions

This page sets conditions for a whole zone.

- **Rotating Frame of the Whole Zone**: origin, rotation rate and translation rate.
- **Source Terms**: heat source, source formulas and vorticity confinement.
- **Periodic Flow**: pressure drop or mass flow in streamwise periodic flow.

**Copy to Zone…** copies sources, motion and materials to another zone with the same solver. It lists every change first.

### Boundary Conditions

The list shows every boundary of the mesh. **Filter boundaries** narrows it.

1. Select a boundary and choose **Edit**, or double-click it.
2. Choose the condition under **Condition**.
3. Fill the boxes. Optional values have a tick in front.
4. Under **Use this boundary for**, tick force monitoring, surface output or surface averages.

**Change Type...** changes the condition only. **Copy** gives the condition of one boundary to others. Conditions that need two boundaries cannot be copied. **Python BC...** opens the same form and says if a Python program controls the boundary. Change that list in **SU2 settings** on this page, under **Boundary Roles**.

| Group | Conditions |
|---|---|
| Walls | **Euler (slip) wall**, **Isothermal wall**, **Heat-flux wall**, **Convective wall**, **Smoluchowski/Maxwell slip wall** |
| Open boundaries | **Far-field**, **Inlet**, **Outlet**, **Supersonic inlet**, **Supersonic outlet**, **Riemann**, **Giles** |
| Engines | **Engine inflow**, **Engine exhaust**, **Actuator disk** |
| Symmetry and pairs | **Symmetry plane**, **Periodic**, **Near-field**, **Internal** |
| Between zones | **Fluid interface**, **CHT interface** |
| Structure | **Clamped**, **Normal displacement**, **Displacement**, **Pressure load**, **Load**, **Damper** |
| Other | **Custom** |

Some conditions have extra values: **Wall function**, **Sand-grain roughness height**, **Wall emissivity**, **Inlet turbulence values**, **Inlet species values** and **Wall species conditions**. They appear when your solver reads them, or when they are already set.

**Formulas.** **Inlet formulas…** and **Thermal formulas…** give a value as a function of position and time. Fill only the values that you want to replace. Use the preview before you apply. Runs with formulas need the Python module of SU2. If you start SU2 without SU2Flow, it uses the numbers and not the formulas.

### Multizone Coupling

This page connects zones. It has the groups **Zones**, **Interfaces** and **Coupling Control**.

1. Choose **File → New SU2 configuration…** and make a **MULTIPHYSICS** master.
2. Choose **File → Manage SU2 zones…**. Give each zone a file name and a solver, then choose **Add zone**. If a file of that name lies beside the opened master, SU2Flow reads its settings. The solver can then stay empty.
3. Close the window. Fill in the settings of each zone.
4. Set the interfaces on this page.
5. Save the master. This writes the zone files too.

**Unlink selected** takes a zone out of the master. The file stays on the disk. SU2Flow does not guess the coupling from the mesh.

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

The groups are **Zone Motion**, **Frame Velocity Ramp**, **Moving Boundaries**, **Mesh Deformation**, **External Surface Positions**, **Aeroelastic Section** and **Wind Gust**.

SU2 does not make new cells during a run. SU2Flow refuses AEROELASTIC_RIGID_MOTION, EXTERNAL_ROTATION, and RIGID_MOTION with a DG solver, because SU2 8.6.0 does not apply their settings.

### Reference Values

**Geometry** holds the reference length, area, half span and moment centre. **Flow** holds the free stream and the scaling of the equations. These values set the force and moment coefficients.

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

The buttons **Advanced**, **Linear Solvers**, **Scheme Overrides** and **Relaxation Overrides** open further settings. **Reset to Defaults** puts the settings of this page back.

### Monitors

A monitor writes a value to the history file during the run. With several zones, choose the zone. SU2 then writes the value only if **Per-Zone History Files** (`WRT_ZONE_HIST`) is on in **SU2 settings**. The list shows monitors that are in no file. Choose **Add**:

| Entry | Use |
|---|---|
| **Force coefficients…** | Lift, drag and moments of the monitored boundaries |
| **Point probe…** | A field value at one point |
| **Surface report…** | An average or integral over boundaries |
| **Function of outputs…** | A formula of other history outputs |
| **SU2 pressure probe…** | Pressure over time at one point, for sound analysis |

For the pressure probe enter the coordinates, or use **Pick on viewport**. The probe takes the nearest mesh point and shows the distance. A probe needs a time-dependent run.

**Monitored Boundaries** chooses the boundaries for forces, surface output and averages. **Screen and History** chooses the columns. **Duplicate Output…** copies an output under a new name. **Charts…** shows or hides the live charts.

A function of outputs can use probe values from one inner iteration before. For exact sums, combine the columns of the history file after the run.

### Custom Outputs

**User-Defined Outputs** holds the outputs that SU2 calculates during the run. **Write to** chooses the history file, the screen and the volume file, and how often SU2 writes. Add the name of your output to the history or volume list. Otherwise SU2 calculates it and does not write it.

### Expressions

An expression makes a new field from the loaded result. SU2Flow calculates it. SU2 does not need it.

1. Choose **Add**. Give a name and an expression, for example `Pressure - 101325`.
2. Press Ctrl+Space for the field names. Write a component as `Velocity.x`.
3. Choose **Add as a field** to add the field to the result.

Right-click an expression to take its field out of Results. An expression cannot mix point fields and cell fields. **User Functions** keeps formulas that you use often. **Custom Objective** is the objective for the adjoint solver.

### Initialization

- **Initialization Method**: start from the free stream, from initial values or from a restart file.
- **Initial Values**: velocity, temperature, density, turbulence and species.
- **Section Values**: flame and spark regions of flamelet cases.

**Compute from Boundary…** proposes start values from an inlet and shows them first. Free-stream values also change the far-field boundary and the coefficients. Check them before you accept.

### Run Conditions

| Group | Use |
|---|---|
| **Time Control** | Iterations, time step and inner or outer iterations |
| **Start and Stop** | Restart, first step, number of time steps and end time |
| **Data Writing** | Output files, how often, and the fields in the volume file |
| **Data Format** | Table format and number of digits |

To see pressure and Mach number later, keep a volume file such as `PARAVIEW` in the output files. For the averages add `TIME_AVERAGE` to the volume output of a time-dependent run.

### Run

**Process** shows the ID, the start and the status of the run. **Running mode** is **Live** for the open case or **Batch** for a list of cases.

| Button | Use |
|---|---|
| **Generate & Run** | Write the configuration, check it and start SU2 |
| **Run Solver Only** | Run a saved .cfg file as it is. The project does not change |
| **Continue From Latest Time** | Go on from the last restart |
| **Save and Stop** | Save the project and stop. A steady run first ends its iteration and writes its restart file |
| **Cancel Calculation** | Stop in the same way, without saving the project |
| **Generate**, **Show**, **Validate** | Under **Configuration tools**: write, show or check the configuration |

SU2Flow checks the case before the start. It stops when a file is missing or when settings do not fit together. The message names the setting. SU2Flow remembers the folder of extra input files with the project, but it does not copy these files into the project.

**Force Stop.** After you stop a run, a window waits until SU2 has ended its iteration and written its files. This can take minutes on a large mesh. A time-dependent run ends at once. If SU2 does not react, choose **Force Stop**. It asks first and names the last restart file. You lose the steps after that file. If SU2 is writing its restart file at that moment, the file is damaged. If a run still goes on when you open its project again, SU2Flow follows it and offers the stop buttons and **Force Stop** again.

**Batch.**

1. Under **User Parameters** choose **Edit** and enter SU2 settings, for example `AOA`. For the second value of a list write `CFL_ADAPT_PARAM[2]`.
2. Choose **Generate** for sample cases, or **Import** for an .xlsx or .csv file. Methods are **Maximin LHS**, **Sobol** and **Full Factorial**.
3. Right-click the cases and choose **Schedule Calculation**.
4. Choose **Start Batch Calculation**.
5. Right-click a finished case and choose **Load**.

Each case has its own folder. A failed case does not stop the next one. A batch uses the process count of **Parallel → Environment** for each case. All cases use the same mesh.

## 7. Results pages

Load a result first. Loading can be cancelled. Every graphic, report and plot is saved with the project.

### The bars around the view

- **New** adds a surface, graphic, report or plot. **Capture** makes an image, a recording or an animation. **Save** keeps a scene.
- The options bar over the view has the common settings of the graphic. **All...** opens every setting. **Copy settings to...** gives them to another graphic of the same kind.
- The time bar chooses the time and plays the result. **Follow latest** shows new times while SU2 runs. Plots and reports use the same time.
- Tools at the view: **Select**, **Probe**, **Charts**, **View**, **Clip plane** and **Display**. **View** has the axis directions, **Isometric**, **Fit**, the background and the colour map.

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
| **Contour** | A field as colours on surfaces |
| **Vectors** | Arrows of a vector field. Leave **Scale factor** empty for an automatic size. A number is the length of the arrow, in the length unit of the mesh, for a vector of 1 |
| **Contour on mid-plane**, **Vectors on mid-plane** | The same on a plane through the middle. |
| **Streamlines** | Lines that follow the flow |
| **Vortex cores (Q, λ2)** | Vortices from Q, λ2, swirling strength or helicity |
| **Oil-flow (wall) pathlines** | Flow lines on walls |
| **Zone surfaces** | The surface of a zone |
| **Mesh-quality fields** | Quality of the cells |
| **Mesh display** | The mesh |

Each graphic has tabs:

- **Data**: field, component, surfaces and time.
- **Levels**, **Glyphs**, **Sampling**, **Seeds**, **Integration** or **Style**: the settings of that kind.
- **Colour**: colour map, range, logarithmic scale and legend.
- **Display**: opacity, edges, light and viewports.
- **Filters**: clip, threshold, warp and contour lines.

Notes:

- Every field of the loaded result is in the lists. A short restart lacks pressure and Mach number. See **Load latest SU2 run result** in section 3.
- Helicity needs a 3D case.
- Oil flow needs `Skin_Friction_Coefficient` and a viscous 3D run. With several zones, each zone with a viscous wall offers its walls.
- Pathlines through time need several times.

### Plots

Choose **＋ New plot** and a kind:

| Kind | Shows |
|---|---|
| **Along a line** | Fields on a straight line |
| **Along a curve** | Fields on a curve through your points |
| **Around a wall** | Fields along a boundary that a plane cuts |
| **Over time** | A monitor, probe or report over time |
| **Frequency (FFT)** | The spectrum of a time series |
| **Histogram** | How often each value occurs |
| **Field vs field** | One field against another |

The page goes from top to bottom: kind, place, Y axis, X axis, times, comparison, appearance and image export. Choose **Plot** to draw. **Export CSV** writes the data.

- You can add measured data from a CSV or .dat file, or another plot.
- **Divide by the largest value** and **Non-dimensional with Reference Values (U∞, p∞, ρ)** scale the values.
- The FFT removes the mean and a straight drift first. A pure tone can read up to about 1 % lower. The samples must have equal time steps.

**Pressure spectra.** Choose **Case Tools → SU2 run tables…**, select the history and choose **Acoustics…**. Select the pressure columns. Give the time column or the sample rate. Check the pressure unit, because the level in dB needs Pa. **Export spectrum…** writes a file.

### Reports

**Quantities** has the kinds **Force**, **Surface**, **Volume**, **Point**, **Flux**, **Collateral fields** and **Function**. Choose **＋ New**, fill the rows and choose **Compute**.

- **Over time** makes one row for each time.
- **Per surface** gives one row for each surface and then the total.
- **Units** shows the result in another unit.
- **Show in scene** writes the value into the picture. It follows every new calculation.
- **Export…** and **Copy** give you the table.
- Force coefficients use the page Reference Values.
- An axisymmetric case uses the weighting of the run. For a file from outside, the values are for one unit of depth. The report says so.

**Case report** makes a document of the case. Choose the sections and the images, then **Preview** and **Export report**. You can save your choices as a template.

### Scenes

A scene is a saved look: which graphics are shown, how, and from where.

- **Saved scenes**: choose **＋ Save the current view as a scene**. **Apply** brings it back. **Update from view** replaces it.
- **Scene tools**: views, background, light, notes, scale ruler, logo, mirror image, periodic copies, several viewports and camera path.
- **Screenshot**: size, dots per inch, background and file.

**Publication preset** gives a white background without mesh lines. **Compose views into one image** puts several views into one picture.

### Animations

Choose **＋ New animation** and a kind: **Time playback**, **Orbit**, **Camera path** or **Section sweep**. Set the range, the step, the frame rate and the format. **Preview** plays it. **Render** writes the file. **Cancel** stops the work and keeps no part of the file.

A camera path needs two or more saved views. A section sweep needs a plane clip.

### Images

This page lists all pictures: graphics, plots, charts, scenes and saved files. Select what you want and choose **Export**. **Export as** offers the presets. **Save as preset…** keeps your own. The dashed box in the preview shows the part that is written.

### SU2 surface files and run tables

**Case Tools → SU2 surface files…** shows the surface output of a run by boundary. Means are weighted by length in 2D and by area in 3D. **Compare with displayed solution** shows the difference to the loaded result.

**Case Tools → SU2 run tables…** shows the history. **Compare with** adds a second run. **Station profile** shows the values of wing stations. For an optimization it lists each design and its result.

## 8. SU2 design and solver package

Open **Case Tools → SU2 design and solver package…**.

| Tab | Use |
|---|---|
| **Objectives** | What SU2 should reduce or increase |
| **Constraints** | Limits that the design must keep |
| **Design variables** | What may change, for example HICKS_HENNE bumps or FFD control points |
| **FFD boxes** | Boxes around the part that changes shape |
| **Design settings** | All other design settings |
| **Solver package** | Check and start the job |
| **Run tables** | History and designs |

- Choose a design variable to see its values. HICKS_HENNE has one box for the surface (0 lower, 1 upper) and one for the bump location.
- The labels of FFD indices show the range of the box in the mesh. A CGNS mesh is not checked for FFD boxes.
- **Review inputs** checks the case. **Run locally** starts it. **Create solver package…** writes the files for a run elsewhere.

**Adjoint.** Finish a direct run first. The adjoint reads its result. SU2Flow stops when your solver does not evaluate the objective, because SU2 would give a zero gradient. This check does not cover multizone cases and continuous adjoint cases.

**Optimization.** Use SLSQP when you have constraints or bounds. CG and BFGS ignore them, and Powell uses no gradient. SU2Flow stops a job that would ignore a setting. One step can need many solver runs.

**Mesh deformation.** Give the output mesh a new name. After the run choose **Case Tools → Review deformed mesh…**. It shows the largest movement and the smallest cell measure. Accept the mesh with **Replace mesh**.

## 9. Scripts and the document API

Choose **Settings → Start SU2 document API…**. The window shows an address on this computer and a token.

The API is locked. Only a program that this build trusts can use it. The trusted public keys are part of the build, and no setting adds one. This build trusts no program yet, so it refuses every command. A trusted program can do what you can do in the window. It can start and stop runs, open other projects and delete run output.

**Settings → Local API…** is a second server with the same commands and the same lock. It is off by default.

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

111 of the 917 commands have the argument `confirm`. They start or stop SU2, delete or replace something, change the project or open another program. They refuse until you send `confirm=true`. Where a `.plan`, `.preview` or `.review` command exists, read its answer first.

| Part | Commands |
|---|---|
| Runs | `run.start`, `run.continue`, `run.cancel`, `run.force_stop`, `run.kill`, `run.existing_case`, `run.inputs.set`, `run.batch.list.open`, `run.batch.cases.delete`, `run.batch.case.initialize`, `run.batch.file.import`, `run.doe.import`, `run.batch.start`, `run.batch`, `run.stop`, `workflow.generate`, `workflow.cancel` |
| Batch | `batch.stop`, `batch.clear_cases`, `batch.remove_case`, `batch.remove_invalid_cases` |
| Output files | `case.delete_results`, `case_tools.time_dirs.clean`, `case_tools.post_processing.clean`, `case_tools.folder.open` |
| Project and program | `window.project.save_copy`, `window.terminal.open`, `window.project.open`, `window.project.new`, `window.project.close`, `window.project.save_as`, `app.quit`, `app_settings.recent_projects.clear`, `app_settings.solver_environment.validate` |
| Mesh and zones | `mesh.delete`, `mesh.import.run`, `mesh.import.zones`, `mesh.transform.apply`, `mesh_interfaces.coupling.save`, `zones.remove`, `cell_zones.condition.copy`, `cell_zones.rotor_disk.set`, `cell_zones.rotor_disk.deactivate`, `dynamic_mesh.model.set`, `dynamic_mesh.motion_definition.add`, `dynamic_mesh.motion_definition.update`, `dynamic_mesh.motion_definition.remove`, `dynamic_mesh.motion_type.set`, `dynamic_mesh.moving_boundary.update`, `dynamic_mesh.moving_boundary.preset` |
| Setup | `boundary.copy`, `boundary.type.reset`, `boundary.type.set`, `boundary.cyclic.set`, `general.steady_result.to_initial`, `inputs.inlet_profile.use`, `models.cantera.apply`, `monitors.remove`, `objects.delete` |
| Materials | `materials.liquid.apply`, `materials.transport.apply`, `materials.solids.apply`, `materials.apply`, `materials.fluid.apply`, `materials.mixture.apply`, `materials.solution.apply`, `materials.species_diffusion.apply`, `materials.nonequilibrium.set_composition`, `materials.material.restore`, `materials.user_library.update`, `materials.user_library.delete`, `materials.user_library.import_entry`, `materials.user_library.save_spec`, `materials.user_library.save_material`, `materials.user_library.transfer_apply`, `materials.database.set`, `materials.library.add`, `materials.add`, `materials.remove`, `materials.species.remove` |
| Expressions | `expressions.expression.remove`, `expressions.function.remove` |
| Results | `results.scenes.montage`, `results.expressions.remove`, `results.expressions.remove_function`, `results.scaffolds.remove`, `results.cell_selections.remove`, `results.graphics.remove`, `results.graphics.remove_display_item`, `results.graphic_edit.item_remove`, `results.graphic_edit.copy_settings`, `results.graphic_edit.colormap_default_clear`, `results.scenes.macro_delete`, `results.surfaces.prefs_forget`, `results.media.remove`, `results.media.save_recipe`, `results.scenes.macros_save`, `results.surfaces.prefs_set`, `results.reports.remove`, `reports.quantity.remove`, `results.reports.case_report_template_save`, `results.monitors.remove`, `results.graphic_view.video_record`, `workspace.animations.delete`, `workspace.scene.delete`, `workspace.display_state.delete`, `workspace.graphic_editor.reset`, `workspace.plot_editor.delete`, `workspace.quantities.definition.save`, `workspace.report.delete`, `workspace.plot.delete` |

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
