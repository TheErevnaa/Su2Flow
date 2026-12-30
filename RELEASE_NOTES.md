# SU2Flow 1.0.4 release notes

SU2Flow is an independent window for SU2 8.6.0. It prepares, runs and reads SU2 cases on Windows with WSL and on Linux. The Linux desktop was tested in Ubuntu under WSL, not on a PC that runs Linux itself.

Version of 30 December 2026. Two packages are on the Releases page of the repository: `SU2Flow-1.0.4.zip` for Windows and Linux, and `SU2Flow-1.0.4-windows.zip`, which starts with `SU2Flow.exe` and brings its own Python. They open .foammesh and .foamesh files. The source copy in the repository cannot.

Tests: 11,391 unit tests and 116 of 117 window checks passed on Windows. One check stops at a known small fault: the Dynamic Mesh settings window needs a little scrolling. 131 combinations of boundary conditions were set in the windows and run in SU2 8.6.0 under WSL, and three pipe flows with a swirl inlet.

## Read this first

- **Save a copy of your projects.** Older projects open here and keep their content. A project that you save with this version does not open in an earlier SU2Flow version.
- **Check cases in US units.** The items below had wrong numbers in 1.0.1 and earlier. The wrong values are in your project, so please check them.
  - Material values from **Fit data > Use in Case** were written in SI units. A viscosity was about 48 times too large. Fit again.
  - Gases from the material library were read at a much too high pressure when the case had no pressure typed. The conductivity of air was about 20 % too high. Apply the material again.
  - Force reports of a moment used the reference length in inches. The result was 12 times too large. Open the report and press OK.
  - The rotation center from a FoamMesh file was 12 times too far from the origin. Import again or enter it in feet.
  - Gravity offered from a FoamMesh file was 9.81 instead of 32.17 ft/s². Enter it again.
  - The hint of the reference area named ft². SU2 reads in², or inches for the chord of a 2D case.
- **Check the thermal values of structural cases.** If you changed the deformation and Thermal stress in one step, the old thermal expansion stayed in the case.
- **Check transition models.** If a file named a transition model that SU2 8.6.0 does not know, OK in the Viscous Model window removed it without a message.
- **Run cases with heat source formulas again.** Earlier versions passed the formula value to SU2 without dividing it by density and heat capacity. The source was far too strong.
- **Check saved adjoint gradients.** Some objectives are not evaluated by the chosen solver. SU2 then gives a zero gradient without an error. SU2Flow now stops these cases before the start and tells you why.
- **Check boundaries that you filled with Copy.** Roughness, wall function or inlet turbulence of the target could stay in place. They are now cleared.
- **Fit library mixtures again.** Some stored lines of 99 refrigerant and gas mixtures held wrong points, mostly at 10 and 100 bar. SU2Flow now treats these points as missing and refuses a fit across them. Fits made with an earlier version can be wrong for 51 of these mixtures. Pure fluids are not affected. SU2Flow now names such a fit when you open a project and offers to repeat it. Nothing changes without your yes.
- **Check time-dependent runs that you stopped and continued.** After Stop, SU2 went on for some steps with only one inner iteration each. Those steps were wrong. A run now ends at once, and Continue gives the same result as a run without a stop.

- **Check these points in projects of an earlier version.** The wrong values are in your project, so SU2Flow cannot correct them for you.
  - The angle of attack of 2D cases that you imported from FoamMesh. A flow along Y was lost.
  - Rotating walls in FoamMesh cases with US units. They turned about a wrong point. Import or enter the motion again.
  - Contact resistances, if the case has several zone interfaces. They could belong to another pair.
  - Thresholds and colour ranges with very small values. Lost digits do not come back.
  - Over time plots. Remove series that belong to another plot once by hand.
  - Vortex graphics. Remove extra vortex surfaces on the Data tab.
- **Check force reports.** With a sideslip angle, drag and lift had wrong directions. In older 3D reports the lift may point along y. Compute them again.
- **Check fits from tables with commas.** A table with decimal commas or with several properties could be read wrongly.
- **Check periodic pairs of cases in US units.** An earlier version could report a wrong pair as matched.

## New in 1.0.4: boundary conditions

A boundary window now takes the values that you know, works out the numbers of the solver and shows them. The files for SU2 have the same form as before.

### Walls

- The walls that stop the flow are called **No-slip wall**: (adiabatic), (heat flux), (temperature) and (convection). The adiabatic wall is new in the list and needs no number.
- **Total heat of this wall** divides a heat in watt by the area of the wall in the mesh.
- A warning tells you when a viscous case has slip walls only.
- With P1 radiation the window says that a wall without an emissivity reflects all radiation. A slip wall now has the box too.

### Far-field

- The window of a far-field boundary has the free stream: speed or Mach number, direction, pressure, temperature, density, altitude or Reynolds number, and turbulence.
- The flow angles are named after the axes of the mesh, because a body can be tilted in the mesh.

### Inlets and outlets

- **Velocity given as**: magnitude and direction, X Y Z, normal to the boundary, angles, volume flow or mass flow.
- **Turbulence given as**: length scale, hydraulic diameter, k and omega, or a level from low to high.
- **Built profile** makes the profile file for you: atmospheric wind, power law, laminar pipe and channel, turbulent pipe, table and swirl.

### Other boundaries

- **Copy** has a search box, **Check All** and **Clear**. A normal direction, a flow rate, a total heat and a built profile are worked out again for each boundary.
- A periodic pair takes a translation from the mesh, a number of sectors or an angle.
- SU2Flow reports more settings that SU2 8.6.0 ignores or stops for before the run.

### Changed and removed controls

- Removed: the box **Wall emissivity** of a wall with convection. SU2 does not use it. A stored value stays in the case and is named in the window.
- Renamed: Heat-flux wall, Isothermal wall and Convective wall are the no-slip walls above. Euler (slip) wall is **Slip wall (Euler)**. Riemann condition is **Inlet or outlet (Riemann)** and Giles condition is **Turbomachine in/outlet (Giles)**.
- Renamed: Angle of attack is **Flow angle X to Z**, in 2D **X to Y**. Sideslip angle is **Flow angle X to Y**. The settings in the file keep their names.
- Moved: while a case has a far-field boundary, General, Reference Values and Initialization show the free stream as text with a link to its window. The type of a compressible inlet is in the window of the inlet.
- The rotation speed of an actuator disk shows only for the blade element disk, the only one that reads it.
- A pressure-based solver no longer offers total pressure inlets and mass flow outlets, because it cannot use them.
- An inlet with a profile switches multigrid off, because SU2 mixes up the rows of the profile on coarse grids.

### Repairs

- **Add > Forces** on Monitors opens again when the case has a moment origin.
- Dashed and dotted streamlines stay visible.
- A 2D project that is opened again keeps the boxes of a 2D case, also when the mesh file has another name than the case says. An inlet of the type **Inlet or outlet (Riemann)** showed X, Y and Z there, and SU2 read the numbers as a normal and a tangential part. **If you set such an inlet in 2D, open it and check the direction.**
- The Check names a periodic pair that does not match the mesh, and a far field that stands still.

### Known limits of the boundary windows

- Built profiles are for velocity inlets in SI units. They are not for total pressure, supersonic inlets, NEMO and DG. Swirl needs a 3D mesh.
- After a change of the mesh, open an inlet with a built profile, a wall with a total heat or an inlet with a flow rate, and choose **OK** again.
- On a coarse mesh with no-slip walls, SU2 lets through less than the given flow: 5 % less in one test, 0.6 % less on a fine mesh.
- In a flow that is not uniform, the mass flow outlet of SU2 does not reach its target exactly. SU2Flow writes the target correctly.
- Checked with SU2 runs under WSL: 131 combinations of walls, symmetry, periodic pairs, far-field, inlets, outlets, profiles and copies, with 185 runs. Some turbulent runs were stopped before they had converged. Not checked with SU2: Giles, NEMO, DG and cases with several zones. The runs were made with the files that SU2Flow writes, on one core.

## New in 1.0.3: Stop, Continue and several cores

### Stop and Continue

- **Stop keeps your work.** A steady run finishes the iteration and saves it. A run in time finishes the time step and saves it, also when files are written only every few steps. The result loads and **Continue** goes on from there.
- **Continue works for more cases:** several zones, moving and deforming meshes, moving walls, structures in time, fluid-structure cases and aeroelastic surfaces (`AEROELASTIC`, also with `AEROELASTIC_RIGID_MOTION`, which SU2 treats in the same way).
- SU2 does not save the pitch and plunge of an aeroelastic surface. SU2Flow finds them from the last four saved steps and gives them back to SU2.
- If a run cannot go on, the button says why.

### New checks before a run

SU2 8.6.0 accepts the settings below but moves the mesh wrongly, or stops. SU2Flow now reports them before the start. Results of such cases from earlier versions are wrong, so please run them again with other settings.

- `AEROELASTIC` together with `GRID_MOVEMENT= RIGID_MOTION`. In a test the mesh turned by 8 to 16 degrees instead of 0.4.
- `DEFORM_MESH= YES` together with an `AEROELASTIC` or `EXTERNAL` surface. The wall moves too little or not at all.
- `AEROELASTIC` in a case with several zones. SU2 always stops.

### Several cores

- SU2Flow uses an SU2 build with MPI when one is there, also when it lies beside the normal build in `install-mpi`.
- **Parallel > Environment** checks the number of cores before it stores it and names what is missing.
- The title bar shows how many cores work, for example **Cores 8/32**.

### Changed controls

- Removed: the button **Show Results** in the message after a run. The result now loads by itself. The message goes when you click in the view, and **Show Run** stays for a run that failed or was stopped.
- New streamlines start as lines and no longer as ribbons.
- In animations, **Camera** is now **Steps** for a section sweep and **Turns** for an orbit.
- The clip panel opens at the top left of the view, where it covers no buttons.
- Points and directions in the Surfaces editor have X, Y and Z before their boxes.

### Repairs

- The Output panel stays beside the second column, also after you minimize the window or fold the outline.
- The console follows the run without a delay. The residual chart fits its pane.
- A chart in its own window no longer closes the Output panel. Pressing Plot again no longer adds a second chart.
- With scaled results, iso-surfaces, regions, probes and exports use the units of the legend.
- The legend of streamlines covers the values along the lines, not only those at the start points.
- A saved scene is exported with its own camera and time.
- Films show the time, and a sweep without a section says what is missing.
- All saved times of a run in time can be shown, not only those with a restart file.
- The answer of **Apply** stays beside the button. A quick click could replace it.
- Closing one dialog and opening another could end the program. This is repaired.

### Known limits of Stop and Continue

- A run whose output holds only restart files can go on, but the moving mesh cannot be shown. Add ParaView output.
- Fluid-structure runs with the second-order time scheme differ by about 0.002 % after Continue, because SU2 does not read the older cell volumes.
- A zone at rest beside a zone with `RIGID_MOTION` can differ by about 2 %. The check before the run says so.
- Turbulent aeroelastic runs that do not settle can differ by up to 2 %, as much as the same run on 1 and on 4 cores.

## New in 1.0.2: repairs

The window was checked page by page after 1.0.1. 185 faults are repaired. These are the ones you may notice.

### Moved, renamed and removed

- Removed: the list **Defaults in use now** in the material window. The boxes show their defaults in grey.
- FFD and design windows: **Used by** is **Used for**, with the choices Optimization run, Single adjoint run (or Mesh deformation and gradient runs) and Both. **Tag** is **Box name**.
- Expression window: **Region** is **Zone**. Zones and meshes window: the column **Physics** is **Solver**.
- Structural window: the boxes are named Thermal expansion coefficient, Stress-free temperature and Body temperature.
- File menu: **Load point solution…** stands above the line before Exit. Settings menu: the two entries of the local interface are **Local API, on at every start…** and **Start program API for this session…**.
- Menus use sentence case, and all texts use American spelling. The material library is called **My Library** everywhere.
- The status bar gives the solver state once. On Monitors the list of zones stands above the list of monitors.
- On a narrow time bar, Follow latest, Loop and the direction move into **More**.
- A group of values that are set on another page has one link instead of one for each line.

### Setup

- A box that takes one boundary opens a list for one boundary. Earlier the list allowed several, and OK dropped them.
- A boundary cannot get a second condition by accident. Files that already have two still open, with a warning.
- The outlet window refuses a pressure of zero or less for compressible flow.
- After a change between SA and SST the window names the inlets whose turbulence values belong to the other model. OK removes those values, and Undo brings them back.
- After a change of the flow type, General lists the inlet and outlet values to check.
- Initialization shows the free-stream values that the chosen turbulence model reads.
- Unknown values in a file are shown as undecided. OK waits for your choice.
- X, Y and Z of the moment origin are written together. Dynamic Mesh has one named row for each moving boundary.
- Species & Combustion opens for variable-density species mixtures.
- My Library asks before unsaved changes are lost and refuses files that do not fit. Enter saves an entry.

### Mesh, import and export

- A damaged mesh file is reported with its line. A mesh without boundaries is reported at once.
- Export offers to add a missing mesh name and to turn lines that SU2 would stop on into comments. Undo still works after an export.
- Import and New case settings are refused during a run.
- A new FoamMesh revision keeps the walls out of the forces that you removed, and does not take an old wall proposal as your choice.

### Runs, monitors and optimization

- A new monitor keeps your entries when you choose another zone.
- Missing objective weights and design values are filled with the numbers that change nothing.
- FFD corners start around the wall or design boundary with a margin, not around the far field.
- CG, BFGS and POWELL accept designs with very wide bounds.
- The question of Reset to Defaults fits on small screens.
- Run errors, states and reviews use the names of the boxes.

### Results

- Scenes keep the field, range and color scale of every graphic. A scene of an earlier version still opens and says that it holds one color scale only.
- A custom range, Lock and Log scale belong to the field they were set for. They no longer pass to another field when you save.
- Values that are infinite or not a number no longer spoil the color range. The window says how many there are.
- Views, scenes and camera paths keep the view angle and the projection.
- The threshold field is a list. Levels start inside the data range.
- Saved pictures have the same title, unit and zone line as the 3D view. Table and CSV heads have units when they are known.
- **Add as a field** refuses an expression that has no finite value.

### Projects

- Recovery after a crash also restores the report title page and the saved Results view.
- If the mesh or result data of a project are damaged and the backup is whole, SU2Flow asks to restore it. The damaged file is kept.
- A project with a damaged `local.cfg` opens with default local settings and says so.
- A project in a read-only folder, or a damaged one, is refused with the reason before your open project is closed.

### Known faults that remain

- The Dynamic Mesh settings window still scrolls when it is narrow. Folding its groups would hide settings.
- A field change through the local interface leaves Log scale on.

## New in 1.0.1: changes after the test of all tutorials

- The start screen shows the version of SU2Flow under the name.
- Linux: on desktops with Wayland the program ended at the start, because the 3D view needs X11. SU2Flow now uses X11 (Xwayland) by itself and names a missing library.

All 64 usable SU2 tutorials were set up, run and read in the window as a user would do it. This is what changed.

### Moved, renamed and removed

- **SU2 settings** at the end of a page is now **More settings**. **Apply SU2 edits** is **Apply**, **Revert pending edits** is **Revert**, **Master** is **Whole case**, **Solver Type** is **Physics**.
- File menu: **New case settings**, **Import case settings file (.cfg)** and **Export case settings file (.cfg)** replace the three entries with SU2 configuration in their name.
- Restart from a solution moved from Run Conditions to **Initialization > Start From**. It also replaces the button Compute from Boundary.
- The ticks for forces, surface output and averages moved from the boundary window to **Monitors**. The boundaries of surface result files moved to **Run Conditions**, the write interval of the history to **Monitors**.
- Removed because another control does the same: **Save and Stop** (use **Stop now**), **Case Tools > Check SU2 case** (use **Validate Case Before Run**), the button **Python BC** (the list is under More settings of Boundary Conditions), the window for Add text and Add arrow (use **Add note**).
- Removed because SU2 8.6.0 ignores them: **Special Output**, **Mesh Decomposed**, **Number of Fixed-CM Updates**. Files keep them.
- Copy to Zone leaves out materials, boundaries and file names.

### Pages and names

- The window uses general CFD words. The SU2 name of a setting stands in the last line of its tip.
- File menu: the case settings file is imported and exported (.cfg).
- Special Output, Mesh Decomposed and the number of Fixed-CM updates no longer stand on the pages: SU2 8.6.0 ignores them. Files that contain them keep them.
- Result fields, turbulence options and species are shown in words. Integrals are named after their field. Streamlines are no longer called pathlines.
- Messages name a setting as it stands on its page instead of by its SU2 key.
- Choices that do not fit the case are shown in grey with the reason, and the Structural Mechanics window has a Deformation setting.
- Species window: Enter no longer closes it, a model is always chosen, and a wrong value is shown at its cell.
- Material window: the gas values of standard air can no longer be typed; SU2 does not use them.
- Material library: Air is listed as a gas under "Incompressible fluids", and the chosen material stays chosen while you filter.
- Settings with one value show one box without Add and Remove; the moment origin is one row of X, Y and Z.
- General has a Physics choice for flow, structure and heat. The Models row Turbulence is now "Viscous model" and "Not Include" is "Off".
- Each setting now has one page. Where a second page had the same box it shows the value and a link: restart (Initialization), speed and reference state (Reference Values), zone rotation (Dynamic Mesh), output lists (Monitors, Run Conditions), custom outputs (Custom Outputs).
- Meshes of zones are chosen per zone in a table; "Manage SU2 zones" is now "Zones and meshes".
- Settings that the chosen model does not read (for example viscosity in inviscid flow) are no longer offered or written. Values in opened files are kept and marked "not used by this model".
- Every entry box now has a short explanation when you point at it; on setup pages the SU2 name moved to the last line of the hint.
- All boxes of a page start on one line and have one width. The name always stands at the left of its box, also in a narrow column, and a choice no longer moves other boxes.
- Boxes are wide enough for their text. A longer text shows its start and three dots; rest the mouse on the box to read all of it. Add and Remove stand below the list.
- The page Initialization shows the plain number of a value that is set on another page.
- Each page has one line at the bottom with Revert and Apply. It stays in sight and names what was applied. Rows no longer move while you type.
- The window of a boundary condition has clear groups such as Momentum and Thermal. Each name stands at the left with its unit.
- Reference Values, Run Conditions, Zone Conditions, Dynamic Mesh and Numerical Conditions have one fixed order of groups. The important groups are open. Each value has one box. All other settings of a page are in the closed group More settings, which was named SU2 settings.
- An inlet can take its values from a profile file. Choose this in the window of the inlet. A line says which values the file replaces.
- The turbulence values of an inlet always show. Grey numbers are the free-stream values that SU2 uses when a box stays empty.
- Change Type opens a small list of the types beside the button or the pointer.
- The list of boundaries shows kind, values with units, direction and uses. The button Python BC is gone. The list Python Custom Boundary stays under More settings.
- A page no longer jumps between two widths. At some sizes of the window this could end the program.
- Windows of the settings pages open beside the page, on the screen and as high as their content. A place or size that you choose is kept.
- The Material window shows the values of the case under Density, Specific Heat, Viscosity and Conductivity. Each group starts with its model. Values that the chosen models do not use stand in a folded group at the end.
- Initialization starts with the choice Start From: Typed values, A boundary or An earlier result. A boundary fills the initial values at once, and one Undo takes them back. An earlier result shows the file with a Browse button. Restart from Solution and Restart Time Iteration moved here from Run Conditions.
- A wrong entry now shows its reason directly below the box. The line goes as soon as the value is right. Apply takes you to the first value that needs a correction.
- An empty box takes the grey value beside it, an emptied list goes back to the SU2 default, and a new row that you did not fill in no longer blocks Apply or Save.
- Choices that you have not set show the value that SU2 uses, marked with (default).
- Values that can never be right, such as a temperature below zero kelvin, are refused at their box with the reason. Files that already have such a value still open and are reported.
- Settings windows keep their rows readable when you add entries, and grow with them.
- For an interface between two zones, the partner list shows only boundaries of the other zones, with the touching one first. SU2Flow asks before a boundary loses its condition and adds the pair to the Zone Interface list for you.
- Flame and species boundaries show one named box for every value of the model, and a missing value is named before the run.
- The actuator disk window starts with the kind of disk, shows only the boxes of that kind, and has a Browse button for the load or blade file.
- Number boxes now hold only the number. The unit stands in brackets behind the name, also in the material windows and in Results.

### Monitors

- Press Add and choose the kind. Each kind has its own window with the report, the boundaries (button Select), and Print to console, Write to file and Plot.
- New kinds: Force report, Structure, Rotor and propeller, Turbomachinery and Solver values. Mass flow is now Flow through boundaries, Surface average is Surface report, and Function of outputs is Formula.
- Surface report has 14 report types, among them volume flow, area, heat flow, standard deviation, uniformity index and the difference of two groups of boundaries.
- A mass-flow-weighted average over an inlet and an outlet together is now a real average. The solver's own formula lets the two flows cancel.
- Force report gives one force or moment as coefficient or in N, also along any direction.
- New for a monitor: separate values for each boundary, time average, average of the last iterations in the chart, and stopping the run when the value has settled.
- Flow uniformity is now called Normal velocity, root mean square, and Secondary flow over uniformity is Secondary flow over normal velocity, because that is what SU2 calculates.
- The page is the list of monitors. Each has a box Enabled that switches it off without deleting it, and a double click opens it.
- Forces, mass flow and heat flux of an opened case appear in the list. Opening a case changes none of its settings.
- Monitor tab: one chart for each monitor, with the unit in the legend. A force monitor has one chart for each quantity, such as Forces - Drag. The charts open when a run starts.
- The table Monitored Boundaries, Surface Averaging Method and the lists of output fields are now under More settings of the same page. The write interval stands once on the page.
- Run Conditions: the boundaries of the surface result files are chosen here, beside the other result files.
- While the solver runs, a monitor opens for reading only.

### Runs and optimization

- A project can no longer be saved without its mesh and settings by accident. A project file that has lost them offers its backup copy or its newest run when it is opened.
- A run saves its project first. A new project asks once where to keep it before the first run, so mesh, settings and results are there when it is opened again.
- Meshes, tables and other text files with Windows line ends now run: the run folder gets a copy that SU2 on Linux can read. Your own files stay as they are.
- Load Latest shows all fields of the run, such as pressure, Mach number and the stress of a structure. If the volume file cannot be used, a notification says why and what to switch on.
- The result of a run appears by itself when the run has finished, with a first contour. The Results page names the run it shows. If you are looking at an older run, a line offers the new result.
- Load Latest also shows the last finished design of an optimization and the result of an adjoint run. Review Deformed Mesh offers the mesh of that design.
- The times and zones that a stopped run has saved can be loaded.
- The Run page lists the input files of the case with path, size and date, and a Browse button for each. Files may lie in different folders. When two different files have the same name, SU2Flow asks.
- Validate Case Before Run shows one list of errors and notes. A double-click opens the page of an entry. A case that SU2 would refuse no longer starts, and the list says why.
- Case Tools > Check SU2 case is gone. Validate Case Before Run does this check.
- Solver Environment keeps the distribution and the SU2 program folder. The next run uses them.
- Closing a project also clears its ruler, measured lines, clip plane, arrows, notifications, run state and mesh information. Save As keeps them.
- Run page: one button, Stop now. The button Save and Stop is gone; it ended the run like the other one, after saving the project. Save the project with File > Save.
- Run page: Status, Last iteration and Run folder are shown; process number, start time and the table are under Details.
- File menu: Exit is the last entry.
- Solver environment: the WSL distribution and SU2 program folder are stored with Save and used by all runs. An empty box takes the environment variable, then the default. Check SU2 tests the choice.
- Expressions can now be written before a run. They are checked again when a result is loaded.
- A reopened project shows the graphics, surfaces and camera it was saved with.
- In a 2D case the first contour is drawn at once, without the surface window.
- The title page of the case report is saved with the project, and the report is named after the project.
- The title shows a dot when there is unsaved work. Changing only the shown field is no longer a change.
- Entries of the View menu, the View button and Split views that need a mesh, results or a graphic are now grey until it is there, and their tip says what is missing.
- An optimization no longer stops because a file name is not set. SU2Flow adds the missing names to the copy it runs, and Review inputs lists them. Your project stays as it is.
- An adjoint run takes the solution of your newest finished direct run with the same mesh and solver. You no longer copy and rename files. Review inputs names the run and warns when the flow settings differ. You can choose another run or a file under Starts from.
- Restart from a solution, switched on for the direct run, no longer stops the adjoint run.
- The residual chart now shows runs with several zones, adjoint runs, optimizations, structures with load steps and runs with fixed lift to their end. If there is nothing to draw, the chart says why.
- When you add the first history field by hand, the iteration and the residuals stay in the list.
- Saved graphics follow the newest result. After a new run on the same mesh your contours, vectors and other graphics show the new solution, and graphics of older projects open again. If a field is missing, the message names it.
- In a small window the picture keeps its room. The outline becomes narrow first, then the output panel, last the settings page. A wide page no longer leaves the panel wide for the next page.
- Menus and picture tools that do not fit are in a >> button at the end of their bar.
- When a calculation ends, a message over the view says whether it finished, stopped or failed, with the last iteration and the time taken. Show Results or Show Run opens the right page. The message stays until you close it or start the next run, and is kept under Notifications. A batch gives one message for all its cases.
- Monitors: an empty list of boundaries, for example Write to Surface Files or Analyze Surface, now offers the boundaries of the mesh. Choose one and it is added.
- Materials: the button that opens the library now reads Add Material.... My Library has a new button, Save Case Material..., that keeps the material of the case for other projects.
- Results: when a run has a result that is not loaded yet, the message names the run and offers Load Run Result.

### Results, pictures and films

- Plots can be saved as SVG and PDF again.
- A saved field picture that is drawn again shows only its field, as the first picture did.
- A project with shown graphics opens at the time it was saved at.
- The preview in Results, Images shows the current picture when it is opened after an edit.
- The cells of a 2D mesh are visible as soon as the mesh is loaded, and the drawing modes act on them.
- Opacity, One colour, Colour and Hide the sides that face you in the Look panel act on the picture at once.
- Changed behaviour: the list of drawing modes in the 3D view (Points, Surface, Surface With Edges, Wireframe) now also changes the Results graphics on the view. It is not stored in the graphic. Mesh edges draws the lines of the cells over the graphic.
- The eye of a graphic brings it back beside the mesh display. When a graphic cannot be shown, the reason is told.
- The contour of a flat model stays when its section plane is moved. Offset and Step are grey there, because a flat model has only this plane.
- The eye of a surface works for steady results. When a surface cannot be shown, the message gives the true reason.
- The ruler measures correctly beside the model, reads on a light background, and is removed by Clear Measurements and by Close Project.
- A picture holds only its own item: no other graphics, handles or marks. The view is as before afterwards. A graphic whose field is not in the loaded result is refused by name.
- Pictures of the Results now fit the model: Crop > Framing starts with Fit the model. Choose As on the screen to write the view as you zoomed it.
- Right-click Fit, or open View, and choose Fit to the body to see the walls of a case with a large far field.
- Pictures on white or transparent paper have dark text, and large pictures have lines and letters of the right size. The preview shows the picture that is written.
- The legend names the field it shows, also after a change of the field and in projects saved with an old name.
- A plot along a line breaks where the line leaves the model, a point on a wall has its value, and the first line of a new plot lies inside the model.
- Results > Plots lists the history of the SU2 run. Lift, drag and residuals can be drawn over time or iteration, followed live and analysed as a spectrum.
- Record films every loaded time from both Record buttons, one picture per time, and tells the number of pictures and the length at the end.
- Split views share the free part of the window; every part is fitted and has its own legend and axes. Two stacked and Two side by side now mean what they say.
- Surface LIC pictures show the colours of the field again. The streaks start weaker (0.3); graphics that you saved keep their own strength. The Display tab says so when the streaks follow another vector than Velocity.
- Save Scene in the menu now saves everything the Scenes page saves: opacity, colours, background, lights, notes, legend and the time and zone. It offers the next free name and asks before it replaces a scene.
- Update from view keeps the camera. Saved views can be renamed and deleted like scenes, and streamlines on a surface start at the same points each time.
- Contour mode Lines draws 10 coloured lines without the filled surface; Lines and Banded keep their own number of levels.
- Copy Settings To leaves the field and its range of the other graphics alone unless Field is ticked.
- Vortex, oil-flow and zone pictures are listed under More graphics. A zone picture has a key of the zones. Changing the vortex method removes the unused old surface.
- Capture > Image now opens the Screenshot form on the Scenes page. The form has a File name box and a preview, and states the size of the file that is written.
- Results > Images keeps the pictures visible while the export settings are open, shows two cards in a row where there is room, and draws missing pictures on request.
- Pop out opens a chart in a window of its own, and charts show plain axis numbers.
- SU2 run tables start the X axis with a column that changes, show the chart after Plot, and show six digits with the full value in the tip.
- The data table of a plot shows six digits and units; copying gives all digits.
- Edge lines of fine meshes are drawn see-through so that the field colour stays visible. The Lights window can also light coloured fields.
- The colour editor refuses a logarithmic scale that starts at zero or below and offers the smallest value above zero.
- Preview and Render of an animation stay in view. For a steady result the first animation is a turn around the model.
- Pressure plot along a wall: several boundaries can be ticked to make one section, and a new plot cuts across the span, shows x / chord and turns negative values to the top. Boundaries that make separate pieces at the cut are plotted one at a time.
- Copy to Zone copies the settings pages only (no materials, boundaries or file names) and is grey while there is one zone. A new surface starts inside the model. The button Advanced of the surface window stays for iso-surfaces only.
- Steady results: no time in picture names and stamps, and the time bar says Steady result.
- The macro recorder names the actions it records and says why a recording was not saved.
- `results.scenes.shot` takes a file name and never replaces a file.
- Force reports: choosing boundaries works, and a new report takes the moment centre of the case. Saved reports keep their centre, and a note says when it differs from the case.
- Results of runs with scaled numbers are shown in real units in legends, probes, plots and reports. The case and the result files stay as they are. To see the stored numbers, tick Show scaled results as stored on the Reference Values page. Colour ranges typed in older projects are converted once.
- Force reports work for every flow run, also incompressible, scaled, axisymmetric and US units. They belong to the run of the loaded result and use its settings.
- When boundaries are monitored, SU2Flow adds their force coefficients to the history of the run. The project itself is not changed.
- New Project: the cursor stays in the name box while you type. A new project or a copy can no longer be placed inside another project.
- File windows open where you worked last, for each kind of file, or in the folder of the project. They no longer open in the program folder.
- Import case settings file (.cfg) also loads the mesh that the configuration names. When another mesh is shown, SU2Flow asks which one to use. A run no longer takes another mesh than the one in the window.
- Reports: each report keeps its own table and message. The reason of a failed Compute stands under the button.
- Reports: an average over several surfaces now has a common value weighted by area or mass flow.
- Reports: the automatic flux of an incompressible case with changing density is now mass flow. Saved reports set to automatic change with it.
- Mesh-quality fields and volume reports now work on meshes with a few bad cells. These cells are left out, and the result says how many.
- Exported CSV tables open correctly in Excel and start with lines that name the report, field, run and time.
- One surface that cannot be cut no longer empties a surface report.
- Case report: settings show their names from the pages; saved templates can be renamed and deleted.
- The residual chart shows the whole run while the solver runs.
- Optimization: a case set to the continuous adjoint now starts with the continuous gradient.
- Design variables: only the boxes that SU2 reads are asked for, the list shows the values, and one entry can be added for solver and optimizer together.
- Design variables: Add Series, Copy of marked rows and Import from a configuration file.
- FFD boxes: drawn in the view while edited, corners can be filled around a boundary, and boxes of the mesh are listed and can be copied.
- Design history: value and limit of each constraint, plot over the design number, click a design to see its surface.
- Radiation: the boundary table says why it is empty, lists every mesh boundary, and the checks are readable in the dark theme (also in Species).
- Surface averages: the order of the boundaries is shown and can be changed; the pressure drop is the second minus the first, and the page names both. A new pair of an inlet and an outlet is written outlet first, so the drop is inlet minus outlet.
- Undo and Redo of SU2 edits have the keys Ctrl+Z and Ctrl+Y and name the setting they take back.
- Structure and heat cases: the function monitor lists its quantities by plain name. Point values such as a tip displacement are only in the result files.
- A result without a velocity field can now show streamlines, arrows and vortex measures: the velocity is computed from momentum and density.
- The Display list has open and crossed eyes that follow the view. The small colour squares beside the boundaries are gone (the view did not use these colours).
- Equal colour bars are joined into one by themselves, and the bars keep beside the model.
- New streamlines can be seen over a contour and in flat cases, and are named streamlines.
- Views are named by the side you look from. In flat cases the views that would show nothing are grey.
- A click on a section plane only selects; Move this plane opens Section. The clip plane has a panel with numbers.
- The tool bars of the 3D view are shown from the start and stay in place.
- The background can be chosen without results and the one in use is ticked.
- Notes are added one way (Add note: type, then click). New notes appear in the free part of the view and dimension lines show their length. The Add text and Add arrow window is gone.
- Charts opens and closes the chart window. A new plot is shown large; Back brings the comparison again.
- The probe window fits its columns and closes with Probe. The fit leaves room for the axis numbers.
- Contours of structure cases have Show deformed. New arrows have one length, about 5 percent of the model, and legend numbers show four digits.
- The floating settings of a graphic hide with the graphic and on other lists.

### Window and project

- A settings page that a small window hides opens again when the window is wide again, and the floating output panel stays inside the window.
- The layout no longer changes by itself with the section. Customise still offers it.
- A click on Setup, Solution or Results opens or closes the heading and keeps the page that is open.
- The status bar keeps the totals of the whole mesh after a mesh check. With several zones it shows the worst zone checked and names it.
- Messages in the status bar no longer hide the solver environment and state.
- The meters read "WSL not running" instead of "WSL off".
- In the Results graphic editor the footer buttons keep their text on one line; in a narrow panel they use a further row.
- The outline marks an optimization case with one word (Shape, Topology or Adjoint); the narrow outline shows a dot on the icon.
- File menu: "Save As" is now "Save Setup As New Project..." (its message has Cancel) and "Save Project As..." is now "Copy Project With Results...".
- New Project: one page, the folder can be typed or pasted, and the Help button (which did nothing) is gone.
- The keys: Enter opens a model or boundary row, saves in the Results editor windows, and group headings show where the focus is.
- Mesh Rotate starts at 0 degrees, OK waits for a change, and a project with results says so before the Scale, Translate or Rotate window.
- Results: the list at the Results icon shows the pages only; saved files are named without their type, and films stand under Animations.

## New in 1.0.0

- **One version number.** SU2Flow has its own number now, 1.0.0. **Help → About**, the file properties, the packages and the local API show the same one. Earlier packages had numbers such as 8.6.0.13, and the API said 1.1.7. The number of SU2 stays 8.6.0.
- **Closing a question with ✕ means Cancel.** When you closed SU2Flow and then closed the question about unsaved work with its ✕, SU2Flow ended without saving and the changes were lost. Now you are back in the same project with all changes. Every question with a Cancel or No button works this way.
- **Plain names in the last lists.** The Optimization pages, **New SU2 configuration** and the **SU2 model** boxes of the library import show plain names, such as Drag coefficient, Hicks-Henne bump or RANS, k-ω SST. You can type a part of the plain name or of the SU2 name to find an entry. Tooltips keep the SU2 name. The configuration does not change.
- **Stop works in a run with a fixed lift.** SU2 does not react to a stop request while it holds the lift (`FIXED_CL_MODE`). It went on to the iteration limit, changed the angle of attack every few iterations and wrote that spoiled solution. The run now ends at once and keeps the restart file that was saved last. SU2Flow names the saving interval before the start. This is not tested with a real SU2 run yet.
- **A restart file of another turbulence model is named before the start.** SU2 reads the turbulence values by their position and gives no error. SU2Flow asks whether to start anyway. A start through the API or in a batch gives a warning.
- **Optimization in the outline.** A fourth heading between Solution and Results holds all settings for the adjoint, the mesh deformation and the shape optimization, the runs and the design history. It replaces the window **SU2 design and solver package**. A case that has such settings shows it when you open it.
- **Surfaces while you create a graphic.** When you create a contour and no surface exists, SU2Flow first asks for the surface and then opens the contour on it. The button **New surface…** does the same at any time.
- **Images page.** The thumbnails and the view refresh together, and the page has a clearer layout.
- **Material window.** The library, the details of a material and the values of the case are in one window again. It compares each property with the present value before you add it, shows the error, and gives the reason when SU2 cannot use an entry. Adding from the library now works in incompressible cases too.
- **Range and error of material values.** Every value from the library names its temperature range, pressure and error. The plot marks the range and the chosen value, and a polynomial can replace a constant with one click.
- **Flow type first.** Flow Type is active on a new case. After a change, General lists the settings that SU2 refuses and sets them to defaults if you want.
- **Transient cases stay transient.** A transient case that was opened after a case without a flow type was turned steady. This is repaired.
- **Windows of their own.** Linear Solvers, Advanced, Scheme Overrides, Relaxation Overrides and Motion Definition open beside the page and show all their settings.
- **Load Run Result.** The message "No results found" in Results has this button when a run has a result that is not loaded. It also shows what a stopped steady run has saved.

## Repaired after a second review

A second review of the whole program in December 2026 found 64 points. Three were not faults. The others are repaired.

### Names in the window

- The window says boundary instead of marker, and shows the names of the conditions, such as Inlet or Isothermal wall, instead of SU2 names such as MARKER_INLET. The SU2 names stay in **SU2 settings**, in the tooltips, in the configuration and in the API. Lists of boundary types show the plain name only.
- The toolbars of the viewport have drawn icons. SU2Flow brings a font for the other symbols, so they show on every computer.
- On the Plots page, **Save image to Images** is now **Add to Images page**.
- Lists of SU2 options show plain names, such as Weighted least squares. The open list shows the SU2 name beside it, and the tooltip of the box keeps it. Type the start of a word or of the SU2 name to find an entry. The material card uses the same names. The configuration does not change.
- The caption of each value box is now above its box, in smaller, muted text. X, Y and Z of one vector share one row under one label with the unit, such as Rotation centre (m).
- Settings with several values of one unit show the unit once, behind the name of the setting, such as Freestream Velocity (m/s).
- Long captions are no longer cut off, and Add and Remove keep their full width in narrow panels.
- Setup and Solution pages no longer keep an empty band above the first group. When the message line and Revert appear, the row you work on stays where it is.

### Setup and mesh

- Output ticks and optional wall values of a zone are saved in the zone also when the condition itself is set in Master.
- The actuator disk and periodic forms name the first boundary of the pair.
- A boundary command in Master is refused when the zone of the boundary has its own list, instead of reporting success without effect.
- Compressible and nonequilibrium cases refuse absolute temperatures, pressures and densities of 0 or below at inlets, exhausts and isothermal walls, and in the free stream.
- Write intervals stay with their output files when a file is removed or moved.
- An empty residual chart says which entry the history output needs.
- Fit measured data now refuses a table that does not have exactly two columns, and names the line. With decimal commas, separate the columns by semicolons. Before, SU2Flow used the first two columns: check fits made from comma-separated tables with decimal commas or with several properties.
- Saving a fit of a constant-density fluid to My Library now asks for gas or liquid. Before, it was always saved as a liquid.
- One damaged file in My Library no longer hides the other materials. The library window names the file.
- A heat capacity import, and a fit written through the API, now also remove the review of the material they replace.
- API: `materials.library.entry` no longer returns `build`, `v13_name` and `add_to_case`.
- An optimization is refused when DV_MARKER names no surface to move. A mesh deformation is refused when the amount (DV_VALUE) or the surface is missing.
- Fractional control point indices and too many design variable parameters are refused where you enter them.
- A change from SA to SST in the Turbulence dialog also ends the detached eddy form.
- Check SU2 settings now also shows the errors that would stop a run.
- Results of cases in US units load. SU2 writes them in feet for a mesh in inches. The view, the boundaries and the units follow the result.
- In US cases the periodic check and the heat source count compare feet with feet. Check pairs that an earlier version reported as matched.
- A .su2 file with a comment or blank line inside its points, elements or boundaries is refused with the line number, because SU2 would read another mesh from it. Existing projects still open.
- Boundary names that SU2 reads differently, such as names with blanks, are named when the mesh is loaded and before a run.
- Mesh Scale, Translate and Rotate flag a wrong value in its box and keep everything you typed.
- Lengths of US cases say in for the mesh and ft for results. Planes and rulers set on the mesh before a US result was loaded keep their numbers and must be checked.
- Number boxes take a point as decimal sign in every Windows language. A comma or a blank in a number is no longer dropped: the text stays, the box is marked and says what to type.

### Project and window

- Closing the question about unsaved work with Esc or X no longer deletes the recovery copy. The question has a Cancel button and comes again.
- The question Restore them? has a Cancel button. It opens nothing and keeps the unsaved changes.
- Local API: `window.project.open` without `restore` does not open a project that has an autosaved copy. It ends with the reason `restore_not_chosen`. Give `restore` true or false.
- The project that you leave with New Project can no longer be saved into the folder of the new project.
- A project of a newer SU2Flow version is refused with a clear reason.
- Manage SU2 zones reads a file that already lies beside the master. Before, the zone was empty and the next save replaced your file.
- Save SU2 configuration as names files that would be lost, and offers to remove a byte-order mark that stops SU2.
- An FFD box with more than 24 coordinates can be edited. SU2 reads 24, and an edit removes the others.
- A project recovered after a crash can be saved with Save As. Before, this ended with Permission denied.

### Runs

- Stopping an optimization with Console Verbosity CONCISE or QUIET now waits until SU2 has written its files. Before, the run was shown as ended too early.
- An optimization with Console Verbosity CONCISE or QUIET now reports its SU2 version, iteration limits and y+ warnings as with VERBOSE. The version check also works.
- `run.start`, `workflow.generate` and `run.existing_case` accept `launch` with the MPI launcher, threads per rank and oversubscribe.

### Results, pictures and films

- Vectors: leave **Scale factor** empty for an automatic arrow size. A typed 1 is now a factor of 1. Saved graphics look as before.
- API for graphics: a vector scale must be greater than zero, or `auto`. A new field starts with its own colour range, unless the call gives a range.
- Exports keep a dot in the file name. `run.v1.2` no longer replaces `run.v1.png`.
- An export of pathlines, surfaces or cells that could not be written now shows an error.
- A time film of a plain field uses one colour range for all times.
- Quantity auto-save starts a new part with its own header when the columns or units changed.
- Force reports with a sideslip angle now use the drag and lift directions of SU2. Before, the sideslip had the wrong sign. Saved values with a sideslip are marked out of date: compute them again.
- A new force report starts with the SU2 axes and the angle of attack and sideslip of the loaded case. In 3D the lift points along z. Saved reports keep their directions: check older 3D reports, whose lift may point along y.
- Minimum and maximum of a volume are now those of the values that SU2 wrote, not of cell means. Saved ones are marked out of date.
- The display unit of a flow report also acts on its over-time table and export.
- The force report supports a single zone with a steady rotating frame, with torque and power. The Rotating zone box says why it offers nothing.
- A saved value is marked out of date when the expression or the reference pressure behind its field changes. Values of such fields saved before this version are marked once.

### Commands

- A custom output of type Function that reads a history field unknown to SU2 is now refused in the editor and before the run, with the right name where there is one. SU2 would stop on it at start.
- An edit that changes nothing no longer adds an undo step and no longer clears Redo.
- Commands can read and change charts whose dock is closed.

## Repaired after a review of the whole program

In December 2026 a review found 133 faults. All are repaired, except that the 2D or 3D warning and the marker warning of an edited mesh can still read the file beside the configuration.

### Setup and mesh

- A mistyped number such as 0.3x or 1O0000 is refused at its box. Before, SU2Flow kept only its beginning.
- Flow Type and Steady or Transient are stored with the click. They were lost if you left the General page through a Results row.
- Inlet and outlet types, motion values, objectives, weights and moment origins now follow their marker when you change a marker list. If you remove a marker, its entry goes too.
- Older files with settings that SU2 8.6.0 does not know can be saved: SU2Flow lists these settings and removes them after your yes.
- **Python BC...** no longer removes the condition of a marker. It shows the present condition and says if a Python program controls the marker.
- A zone interface that you change into another condition now gets that condition in its own zone.
- A new condition also removes the formula of the old one. The form tells you before you press OK.
- Contact resistances now stay with their interface pair when the order of the pairs changes. Check them in older projects with several zone interfaces.
- FFD control points in cylindrical, spherical and polar coordinates show radius and angle (rad) instead of X, Y and Z. Your stored values do not change.
- A polar 2D control point no longer takes -1 for index k. Add one variable for each k.
- The review of an optimization reports a solver design variable that stops the SU2 script.
- FoamMesh import: the flow direction of a 2D mesh is now written as Angle of Attack. Before, a flow along Y was lost. Check the angle in 2D cases that you imported earlier.
- FoamMesh import in US units: rotating walls now turn about the right point. Import or enter the motion again in older US cases.
- A new FoamMesh revision now tells you which mesh changes (Scale, Translate, Rotate) it does not contain. Repeat them if you still need them.
- The FoamMesh import summary now shows the grade that FoamMesh gives the mesh. For a fair or poor mesh it also gives the reason. A file whose mesh check did not finish now says so.
- You can restart on a mesh that you changed in SU2Flow, if a finished run on that mesh wrote the restart files.
- The exported mesh of separate zone files is now an ordinary SU2 mesh.
- Mesh checks of several zones use the settings of each zone.
- Two walls called X and X_slave are no longer joined because of their names. Replace the mesh in an older project to free them.
- FFD box limits now follow the loaded mesh.
- Time series: files are listed in the order of their iterations. With several zones, the times come from the files, and a wrong time is refused.
- My Library saves only the fields that you changed. Values that another window saved, and the pressure lines of an entry, stay.
- My Library moves deleted entries to the folder "deleted" of the library. Export no longer replaces a file of the same name.
- Supplied materials in My Library, such as Water, can again supply density and viscosity.
- If a library entry changes after your review, SU2Flow writes nothing and shows the new values.
- A fit goes into the case only if it meets your tolerance and its data cover the start temperature of the flow. Change the data or the settings and you fit again.
- The Materials page shows the values that SU2 uses for STANDARD_AIR.
- Zones that inherit imported material values are checked against their temperature range.

### Project and window

- Projects with batch cases open again on Windows without administrator rights.
- **Save As** now takes along the requests of **Write after the run**, scene macros, picture recipes and presets, mesh sources, and the case input folder if it is in the project. Runs and results stay in the old project. If something fails or you cancel, no half project is left.
- **Write after the run** follows Save and Discard like the surface. A missing surface no longer stops the files of the other surfaces.
- If you save an unsaved project while leaving it and then cancel, autosave and the Terminal command keep working.
- **Save Project As** refuses a project name that holds a path.
- The Monitors page says when SU2 writes the value of a zone to no file, and which setting changes that (Per-Zone History Files).
- With several zones, new monitors belong to a zone. SU2 ignores monitors of the Master.
- A force monitor beside DRAG or LIFT no longer hides lift and drag in the live chart. It replaces them by the group AERO_COEFF, which holds the same columns.
- Monitor values can be read when the history file has two columns of one name.
- Dynamic Mesh offers the mesh deformation settings for deforming surfaces.
- Reset to Defaults on Numerical Conditions also resets the temperature limits.
- F11 leaves Focus also after Alt+5 and returns to the layout that you left.
- If you save an unsaved project during Open and then cancel, the mesh tools keep working.

### Runs

- **Save and Stop** and **Cancel Calculation** let a steady run finish its iteration and write its files, however long that takes. Before, SU2 could be killed while it wrote the restart file. **Force Stop** still ends SU2 at once and can damage that file.
- A stopped time-dependent run completes a restart file that it is writing, then ends.
- A run goes on when the SU2Flow window ends unexpectedly.
- **Continue From Latest Time** and **Load latest** keep the earlier result after a case check, a mesh deformation, or a failed or cancelled run.
- Scheduled batch cases stay marked when you open another page.
- With several MPI processes and the Linux user root, the console says why mpirun does not start.
- `SU2Flow.exe --check-install` works without a console. Its messages are in `SU2Flow-check.log` in the temp folder.
- Document API: `mesh.transform.apply` now needs `confirm=true`, as the guide says. Scripts must send it.
- A program that starts SU2Flow while another window is open gets the reason at once.

### Results, pictures and films

- Number boxes and colour ranges in Results keep every digit. Small values such as 3.3e-07 no longer become 0. Check thresholds and ranges that you saved earlier: lost digits do not come back.
- A locked colour range ends when you choose another field.
- **From a marker** in 3D always puts the plane on the inside of the mesh.
- A graphic stays as it was when Save is refused, fails or is cancelled.
- You can switch between the surfaces of a graphic without losing typed values. Save stores all of them.
- A vortex graphic has one surface. Another method replaces it. Older projects may hold extra vortex surfaces: remove them on the Data tab.
- Scripts can create contours of Lambda2, swirling strength and helicity on a time series.
- Saved report values now say when they belong to another solution. The card, the case report, the scene text and the API show it.
- Compute no longer keeps a result if you change the report while it runs. The status line tells you.
- A report over a cell selection or boundary that is missing keeps its choice and names it as missing.
- Over time plots no longer take over the series of the plot that was open before. Plots saved with extra series by an earlier version keep them: remove them once by hand.
- Export of a plot no longer writes the data of the plot shown before it. Press Plot first.
- Double-click a report, or choose Report on it for a surface, and the Quantities page opens with that report. The older report windows could not compute SU2 data and no longer open.
- Force reports can take the rotation axis, centre and speed from a rotating frame of the case.
- A volume report over a cell selection asks for a new calculation after the selection changed.
- Export of the case report as PDF now tells you when the file could not be written, for example because it is open in a reader.
- Pictures: a ZIP archive that exists is no longer overwritten if you chose to number files.
- Pictures: the page and the result now say which options a file format cannot hold, for example a title in a vector file of a plot.
- Pictures: cropped views are sharper, and close times get their own file names.
- Films: a GIF holds 1500 frames at most. The page now says this before and after the render. A GIF now runs as long as the page says.
- Films: the Quality slider now also works for WebM.
- Films: opening another project or closing the window ends a running film. Nothing of it is kept.
- Films: a shorter PNG frame sequence in the same folder leaves the pictures with higher numbers in place. The page names them.
- Films of an SU2 field without a graphic now show the time in the stamp.

## New

### Results

- **The full result opens after a run.** SU2 writes short restart files by default. They hold no pressure or Mach number. File > Load latest SU2 run result now opens the volume file of the run, when every value of the restart is the same in it. Otherwise it opens the restart, tells you why, and names the output to switch on.
- **Level of the pressure fluctuation.** The field shows how strong the local pressure fluctuation is, in dB. You need a time-dependent run with TIME_AVERAGE in the volume output. The reference pressure has its own box under View > Fluctuating pressure level…. It is 20 µPa at the start. The level includes the pressure of passing vortices. It is not the sound level far away.
- **Every field of the loaded result can be drawn**, with its components.
- **Vortex, oil-flow and mesh-quality graphics work on one steady solution.** Vortex graphics can use λ2, swirling strength and helicity. Helicity needs a 3D case.
- **Relative velocity and co-rotating view** for moving meshes, in the View menu.
- **Join restarted runs…** puts several runs on one time axis.
- More files can be read: .cgns solutions and the index files .vtm, .pvd and .series.
- Expressions on loaded results, with help for the field names.
- A heat transfer coefficient report. You enter the reference temperature.
- SU2 surface files can be viewed and compared with the loaded solution.

### Setup and runs

- Batch and parameter studies. Each case runs in its own folder.
- Materials from your own library and from measured data. The error of the fit is shown.
- Import of solution and humid air data.
- Compute from Boundary, Copy to Zone, Duplicate Output and Charts.
- Formulas for far-field angles, frame motion, surface motion and the heat source position.
- More rows in the mesh check: zone interfaces, actuator disks, periodic pairs and folded cells.
- FFD indices show the range of the box in the mesh.
- Clean-up of old run output in the Case Tools menu.
- **Case Tools > Undo SU2 edit and Redo SU2 edit.**
- Force Stop, for a solver that does not end after Stop.
- SU2Flow remembers the folder of extra input files with the project.
- Output names are offered for heat, structural, NEMO, DG and adjoint cases too.
- MLP, Cantera and Mutation++ files are read before the start.
- The supplied solids give elastic constants for the structural solver.

### Document API

- Job list, cancel, events, batch, clean-up and project commands.
- **Settings → Local API** offers the same commands as the document API.
- **Both APIs are locked.** Only a program that this build trusts can use them. It proves itself with a signed key. The token in the window only starts this check and no longer opens commands. This build trusts no program yet, so scripts that used the token get the answer 403 `client_not_trusted`. Work in the window does not change. Section 9 of the guide describes the check.

## Changed

- **Graphics processor** in Settings > 3D view quality now has an effect on Windows. OK saves your choice in the Windows graphics settings, and it applies the next time SU2Flow starts. The box starts at System default. If SU2Flow runs in a Python that other programs share, the choice applies to them too. On Linux the box is grey.
- **Range checks are stricter.** A value that SU2 cannot use is refused. The message is at the box and your text stays. A value outside the documented range gets an amber border. You can still use it. Values in an imported file are reported and not changed.
- **More cases stop before the start.** SU2Flow reads the input files first. It names a missing file, a conflicting setting or a setting that SU2 would ignore.
- **Start uses the process count from Parallel > Environment.** A serial SU2 build needs 1.
- **Transient** moves the number in `ITER` to `INNER_ITER`. SU2 refuses `ITER` in a time-dependent run.
- **File > Save As** opens the new project without the runs of the old one. The old project keeps them.
- **Each value has its own box.** The combined text boxes are gone.
- **Units come from the run that wrote the file.** Imported files have no unit.
- **Axisymmetric reports** use the weighting of the run. For an imported file the values are per unit depth.
- **Oil-flow lines** follow Skin_Friction_Coefficient. They need a viscous 3D run. With several zones, each zone with a viscous wall can be used.
- **FFT** removes a straight drift first. A pure tone can read up to about 1 % lower.
- **2D cases** open face-on.
- **CGNS zones** are taken in alphabetical order. A boundary that is stored as a point list can become its own marker.
- **A boundary.dat file** that does not fit the periodic or multizone layout stops the run.
- **Structural input files** need the names that SU2 opens, for example `name.csv`, or `name_0.csv` with several zones.
- **Sensitivity files** have new columns: marker, global_node, coordinates and derivatives. Change scripts that read the old columns.
- **Zone Conditions and Multizone Coupling** open without a mesh.
- **Save As** reports success only when the project is open again.
- **Opening and saving** show progress and can be cancelled.
- New page names: Zone Conditions, Multizone Coupling and Custom Outputs.
- **Large meshes no longer stop the window for seconds.** With 4 million cells, opening, saving, changing the time and the mesh quality tools now pause it for about 0.2 s or less. Before, it was up to 9 s.
- **Large results turn faster.** When a large result turns slower than 20 frames per second, its edges are left out while you turn it. They return when you stop. Pictures and videos always have them.
- **Save and Stop** saves beside the window and then stops the run. During **Save As**, Save and closing are refused until it ends.
- **A run ends as Interrupted** when WSL stops during it. Before, it was shown as failed.
- **Check SU2** names the missing parts of WSL.
- **Mesh quality fields** have plain names with units, for example Non-orthogonality [°]. Files and the API keep the old keys.
- **Surface and flux values** match the values of SU2 for all standard element shapes.
- **Deformed shape:** a graphic with an empty Warp field now shows the displacement. Before, it could use the velocity. Saved graphics can look different.
- **Several windows at once:** settings and materials saved in one window are no longer overwritten by another. Each window has its own log files.
- **Opening a file while SU2Flow runs** hands it to the open window, which asks before it leaves the present case.
- **Older CGNS files** (ADF format) open directly. Long lists of design variables are much faster.
- **Validate** warns about boundaries without a condition, fluid and solid pairs that are missing under Zone Interface, and a missing mesh name.
- **Material library:** 133 doubtful values of 59 fluids were settled, and nine handbook solids were corrected. Projects keep the numbers they have. Values you copied to your own library are not changed.
- **The window opens sooner**, and a start picture appears within half a second.
- The 3D view no longer stays empty after some meshes are loaded.
- **Some rows appear only when they act.** This concerns nine numbers: `MU_CONSTANT`, `MU_REF`, `MU_T_REF`, `SUTHERLAND_CONSTANT`, `MU_POLYCOEFFS`, `THERMAL_CONDUCTIVITY_CONSTANT`, `KT_POLYCOEFFS`, `JST_SENSOR_COEFF` and `VENKAT_LIMITER_COEFF`. A number that your configuration already holds stays visible.
- **Some controls are grey while they have no effect:** Flow Type before a solver is set, Multizone Problem for MULTIPHYSICS, Energy Equation when SU2 decides it, and Add and Remove last with one solid.
- **The Tab key** goes through the boxes in the order in which you read them, on pages and in dialogs.
- **Expressions:** the button **Materialize** is now **Add as a field**.
- **Warp field** in a graphic is a list of the fields that fit.
- In a 2D case a wall that is coloured by a field has a thicker line, so its colours can be seen.
- The list of boundary conditions shows the main values with their units. The list of zones shows cells and markers.
- When the program cannot start, a message gives the reason and the place of the log. When a project folder is missing, the message names it.
- **Help > About** and the window title show the version.
- Plots work again after a restart with a saved window arrangement.
- SU2Flow warns about more choices that SU2 ignores or misreads. A 2D case with INLET_INTERPOLATION_FUNCTION is refused, because SU2 8.6.0 mixes the columns of the profile.
- Crashes are fixed: on closing after a graphic was made, and when two large calculations ran at once.
- Memory grows less in a long session.

For scripts that use the API:

- Commands that start or stop SU2, delete or replace something, or change the project need `confirm=true`. The guide lists all 111.
- `mesh.delete` answers with `cleared_su2flow_monitors`. Before, the key was `cleared_foamflow_monitors`.
- `materials.solids.list` and `materials.solids.preview` have the new argument `properties`: `thermal` or `structural`.
- A GET request with a body gets the answer 400.
- There are 917 commands.
- `mesh.transform.apply` and `reports.quantity.remove` need `confirm=true`.
- The jump values of an actuator disk have new names for the two Mach ranges. See `boundary.fields.get`.
- Paths on another computer (`\\computer\share`) are refused, unless you allowed that folder at the start.
- The result key `patches` is now `markers`.
- `results.scenes.apply` returns the restored parts under `applied`. `warnings` holds only warnings.

## Removed

SU2Flow is now a program for SU2 only. Everything that SU2 8.6.0 cannot use is gone.

- Mesh import from PolyMesh, Fluent, StarCCM+, Gmsh, Ideas and PLOT3D. Use .su2, CGNS or FoamMesh.
- Models for multiphase flow, particles, thin films, solidification and melting.
- Radiation models other than P1. Chemistry and combustion forms of the former solver.
- Porous zones, rotating zones chosen by cell set, rotor disk forms and baffles.
- Rigid body joints, valves and remeshing.
- Function objects. Use Custom Outputs and Monitors.
- Particle tracks and particle reports in Results.
- Mesh division methods and the reconstruction buttons. SU2 divides the mesh itself and writes one result.
- The name list of constraints no longer offers six stability names such as `D_LIFT_D_ALPHA`. The Python scripts of SU2 cannot run them.
- **Privacy Settings** in the Help menu. SU2Flow sends no reports.
- **Material library, wrong values:** viscosity or conductivity ranges of 56 mixtures (208 ranges), 113 density and heat capacity fits of 82 fluids that miss their own data by more than 25 %, the viscosity of acetone, and the record INCOMP_HFE (INCOMP_HFE2 is the same liquid). Magnesium chloride above 21 % and Zitrec ranges beyond their data are no longer offered.
- The question **Load the mesh only?** after a project could not be opened, and the argument `load_mesh_only` of `window.project.open`. It never loaded a mesh. SU2Flow shows the reason instead.
- The older report windows. Double-click a report and the Quantities page opens with it.
- 279 API commands of the former solver: 238 for its functions and 41 that had no SU2 function behind them.

Older projects still open. Saved particle items stay in the project. They are not drawn, and the log names them once.

## Limits

- Monitors: time averages, heat flow through walls, and the values for structures, rotors and turbomachinery were not checked with an SU2 run.
- An average weighted with the mass flow over several boundaries was checked on the flow field of a run, not yet in SU2 itself.

- **No far-field sound (FW-H).** SU2 8.6.0 does not have it.
- **An error in SU2 8.6.0:** it adds the time average of the xz stress to the xy output. This concerns runs with stochastic backscatter. `StochasticReynoldsStress_XY` is wrong there, and `StochasticReynoldsStress_XZ` stays empty. SU2Flow shows a note at these fields.
- SU2 has no remeshing. A mesh keeps its cells during a run.
- SU2Flow refuses AEROELASTIC_RIGID_MOTION, EXTERNAL_ROTATION, and RIGID_MOTION with a DG solver. SU2 8.6.0 does not apply their settings.
- After you open a project again, Force Stop is offered only if SU2Flow can identify the process of the run. You lose the steps after the last restart file.
- Binary Tecplot files need a TecIO library. It was tested only with a stand-in library.
- Runs with several MPI processes were tested in WSL on Windows, on up to 8 cores.
- `SAVE_LIBROM` needs an SU2 build with libROM. Any other build stops at the first output.
- The Linux desktop was tested under WSL only, not on a PC that runs Linux itself.
- A boundary of clearly more than 5.8 million triangles can still stop the window for more than 0.25 s.
- When WSL gives no answer, a start can take 90 s to fail, and Force Stop reports after 32 s.
- 14 values of the material library are not settled. Viscosity of liquid mixtures can be off by 60 % and conductivity by 25 %. Use maker data for exact work.
- The stricter objective check does not cover multizone cases and continuous adjoint cases.

## Licences

SU2Flow is under GPL-3.0. `NOTICE` lists the included work. The licence texts of the Pretendard font (SIL Open Font License 1.1) and the Ionicons images (MIT) are now in `app/classic/resources/licences`. PyFoam is no longer included.
