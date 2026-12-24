# SU2Flow release notes

SU2Flow is an independent window for SU2 8.6.0. It prepares, runs and reads SU2 cases on Windows with WSL and on Linux. The Linux desktop was tested in Ubuntu under WSL, not on a PC that runs Linux itself.

Version of 24 December 2026.

Tests: 500 unit test files and 90 window checks passed on Windows, and all 64 usable SU2 tutorials keep every setting. 44 checks with real SU2 runs passed on an earlier version. They were not repeated for this one.

## Read this first

- **Save a copy of your projects.** Older projects open here and keep their content. A project that you save with this version does not open in an earlier SU2Flow version.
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

## Repaired after a second review

A second review of the whole program in December 2026 found 64 points. Three were not faults. The others are repaired. The Optimization window, **New SU2 configuration** and the **SU2 model** boxes of the library import still show SU2 names in their lists.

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

- **No far-field sound (FW-H).** SU2 8.6.0 does not have it.
- **An error in SU2 8.6.0:** it adds the time average of the xz stress to the xy output. This concerns runs with stochastic backscatter. `StochasticReynoldsStress_XY` is wrong there, and `StochasticReynoldsStress_XZ` stays empty. SU2Flow shows a note at these fields.
- SU2 has no remeshing. A mesh keeps its cells during a run.
- SU2Flow refuses AEROELASTIC_RIGID_MOTION, EXTERNAL_ROTATION, and RIGID_MOTION with a DG solver. SU2 8.6.0 does not apply their settings.
- After you open a project again, Force Stop is offered only if SU2Flow can identify the process of the run. You lose the steps after the last restart file.
- Binary Tecplot files need a TecIO library. It was tested only with a stand-in library.
- Runs with several MPI processes were not tested. The SU2 build on the test computer has no MPI.
- `SAVE_LIBROM` needs an SU2 build with libROM. Any other build stops at the first output.
- The Linux desktop was tested under WSL only, not on a PC that runs Linux itself.
- A boundary of clearly more than 5.8 million triangles can still stop the window for more than 0.25 s.
- When WSL gives no answer, a start can take 90 s to fail, and Force Stop reports after 32 s.
- 14 values of the material library are not settled. Viscosity of liquid mixtures can be off by 60 % and conductivity by 25 %. Use maker data for exact work.
- The stricter objective check does not cover multizone cases and continuous adjoint cases.

## Licences

SU2Flow is under GPL-3.0. `NOTICE` lists the included work. The licence texts of the Pretendard font (SIL Open Font License 1.1) and the Ionicons images (MIT) are now in `app/classic/resources/licences`. PyFoam is no longer included.
