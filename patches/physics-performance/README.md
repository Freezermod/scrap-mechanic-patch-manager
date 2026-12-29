# Physics Performance (experimental)

This optional patch targets Scrap Mechanic 0.7.3.776 on x86-64. Version 0.9.0 lets the game solve independent mechanisms in parallel when their collision bounds overlap. Version 0.10.0 reduces the work needed to decide when to keep a group together. Version 0.11.0 accelerates the search for overlapping moving objects. Version 0.12.0 speeds up sensor queries on large creations.

## Installation

In Patch Manager 1.10.0 use **Physics → Collisions** to download or update the patch. For older managers you can also add the source manually.

Close the game. The patch uses SM-DLL-Injector 1.8, which the Networking Fix installer also provides. In Patch Manager, open **Patch sources → Add a patch**, paste the URL below, then download and enable **Physics Performance (experimental)**.

```text
https://raw.githubusercontent.com/Freezermod/scrap-mechanic-patch-manager/main/updates/physics-performance.json
```

The installer checks the game routines and loader before installing `Release/DLLModules/PhysicsPerformance.dll`. The module checks all 27 code regions and both sweep callback targets again at startup and skips the changes if they differ. The game executable and saves stay untouched. Close the game and select **Disable** to remove the module. Other modules and the shared loader remain installed.

For a comparison, load the same busy scene with the patch disabled and enabled. Restart between runs. Keep the camera, physics quality and other patches fixed. Compare tick rate and FPS for the same moving mechanism over a minute each, after the world has loaded. Smart mode can change settings during a run, so a fixed quality is easier to compare. Check for changes in motion or contacts too.

## What changes

### Sensor queries

The game still updates every sensor on every physics tick. When it searches a compound shape, the patch tests three axes together and reuses the query parameters until the next callback or stack allocation. This also speeds up the same search for other users of compound sweeps. No result is carried into the next query.

For a sensor, the game already ignores hits on its own piece. The patch can skip the detailed collision test for this piece when both the body and child index match and the child is directly convex. Other pieces of the same creation still count. Nested shapes, triangle hits, color checks, range, priority between equal hits and the order of logic updates keep their original handling. See [the traversal and diagnostic notes](NATIVE-THREADS.md#physics-performance-0120-sensor-sweeps).

### Moving objects

When an object moves, the broad phase checks its collision bounds against trees of other bounds. A large creation can trigger many visits to internal nodes before a candidate pair reaches the next collision stage.

Version 0.11.0 keeps the current node pointers in registers while descending. After each expansion, the game still has all the original pairs on its pending stack. The traversal continues directly with the pair it just pushed last. It tests the original three axes together and ignores the unused fourth component. Identical nodes still take the special self-pair path. The game keeps its own stack allocator, capacity checks, leaf callback and pair counter. The walk reloads the stack after each callback and allocation. No result survives a tree walk.

Two contact calculations also keep the velocity at the point of contact in SIMD registers. This avoids reloading a full vector immediately after separate scalar stores. Both bodies use the original order of arithmetic operations.

### Independent mechanisms in the same island

The game can put two nearby creations into one physics island because their outer bounds overlap. In one train scene the solver received a single group of 277 bodies. At a sampled step, none of its 5,440 contact records connected the two trains. Solving that group on one worker left other workers waiting.

On fixed Simple levels, version 0.9.0 checks the solver input after the game has performed collision detection and wakeups. For a large group it follows the endpoints of all supplied joints and contact manifolds, including manifolds with no current points. Static ground can support both creations. Every connected set of moving bodies stays together. When two substantial independent batches exist, the game's scheduler can run the original solver on them concurrently. Each batch keeps the original order of its bodies, contacts and joints. Nothing about the partition is saved for the next step.

The parallel path considers 48 to 1,024 bodies, at least 16 joints and at most 32,768 entries in each link list. Each resulting batch needs at least 16 bodies, one joint and one contact record. Smart mode, custom iteration overrides, unfamiliar endpoints, kinematic platforms and unsupported solver options retain the original group. A real contact between two trains can still make the group expensive. No distance cutoff is applied and no collision checks are skipped.

Version 0.10.0 counts connected bodies as it follows joints and contacts. Once a component leaves fewer than 16 bodies outside it, there can be no valid second batch. The detector stops and sends the complete original lists to the solver. Groups with only one contact record also go straight to the solver. Any proposed split still checks every link. The scratch table now uses 16-bit indices into the game's original list of bodies.

To disable just this optimization for troubleshooting, use this Steam launch option and restart the game.

```text
SM_PHYSICS_SERIAL_GROUPS=1 %command%
```

### Individual shapes

When two shapes might touch, the game can ask each one for its furthest point in a given direction. The Gilbert–Johnson–Keerthi (GJK) algorithm repeats this query while it refines the distance between convex shapes. Version 0.8.0 uses SSE2 to transform three coordinates together and to project the bounds of boxes and cylinders. The game still selects the contact algorithm and controls the iteration limit, stopping conditions and collision margins.

For a box, the patch tests the signs of all three direction components together. For a convex hull with fewer than ten vertices, it scores groups of four vertices together and checks the remaining vertices individually. Scores use the same order of additions. When vertices tie, the first one still wins. Larger hulls follow the original path.

### Compound collisions

The game searches two trees of bounding boxes to decide which pairs of shapes need a closer check. Version 0.7.0 visits the next child pair directly and saves only the remaining pairs on the traversal stack. When the first node changes and the second stays the same, the search can reuse the second node's transformed bounds. The overlap comparison still runs for every pair. After a contact callback or stack allocation, the search reloads both nodes.

The change preserves the original order of candidate pairs, including when only one node has children. It keeps the same collision geometry, material boundaries, contact margins and solver. Highly detailed creations with overlapping bounds have more opportunities for reuse.

### Inactive objects

Version 0.6.0 speeds up two searches. Before the game updates kinematic bodies, workers find the first eligible body in each range. The game thread takes the earliest match, checks it and continues in order. For collision bounds, the game thread processes the first 256 entries before trying a parallel search once. This handles early active objects before a long stretch of sleeping scenery. Forced bounds updates skip that search.

Both searches require at least 32,768 remaining objects. The workers only read the object list. The game thread waits for them before calling the original game routines. Only the first match is used because a callback could change later bodies. No results survive the scan, so a change to scenery, a new creation or a waking object needs no cache invalidation. Scenes with many active entries near the start may see less benefit or extra scheduling overhead.

### Island setup

Bullet groups connected objects into simulation islands. The game visits every collision object twice to prepare and record those groups. A world with a few hundred moving bodies can have well over a hundred thousand entries in those scans.

For lists of at least 32,768 objects, version 0.5.0 splits each scan into 32 ranges. The game's existing scheduler processes independent fields on distinct bodies. Once all workers finish, the game thread assigns dynamic body numbers and follows the original parent links in array order. Each range can record up to 63 dynamic indices. Smaller lists use a serial scan.

Version 0.7.0 uses the saved indices even when a range contains more than 63 dynamic bodies. The game thread resumes scanning just after the last saved index. It also checks the bits of each body's hit fraction before resetting it. When the field already contains exactly 1.0 the game can skip that write. Every other bit pattern still gets reset, including nonfinite values. Both scans still visit every object on each step.

To run these passes and the inactive object searches serially, use the Steam launch option `SM_PHYSICS_SERIAL_ISLANDS=1 %command%`. The separate kinematic scan checks the kinematic flag first, so most objects can skip the type lookup. All three conditions and the callback order are preserved.

The implementation follows the structure of Bullet's [island manager](https://github.com/bulletphysics/bullet3/blob/d3afe76132fc76b0f9b2359cbaef47a3766e7fbb/src/BulletCollision/CollisionDispatch/btSimulationIslandManager.cpp#L66-L121) and uses the game's version of [Bullet's parallel loop interface](https://github.com/bulletphysics/bullet3/blob/d3afe76132fc76b0f9b2359cbaef47a3766e7fbb/src/LinearMath/btThreads.h). The game keeps its own Bullet build and solver.

### Earlier optimizations

Before the game searches for contacts, it walks a list of physics bodies. Checking whether a body needs fresh collision bounds can stall the CPU while it waits for the body’s state to arrive from memory. Version 0.4.0 asks the CPU to fetch this state up to 80 entries ahead, within the list. The scan still checks each body in order, honors forced updates and calls the game's original bounds routine. It reads the list, count and update mode again after each callback.

Once two compound bodies are selected, the game walks trees of bounding boxes to find pairs of individual shapes worth checking. One large body can represent many shapes. Nearby or interlocking bodies can force the search to descend many branches. Each surviving pair also needs two transforms to put the shapes in world coordinates.

Version 0.3.0 writes pairs of child nodes directly into the game's pending work list. This avoids copying pointers through temporary arrays and loading the same pointers repeatedly. The capacity check, traversal order and calls to the game's contact code stay the same.

The task manager uses eight workers when the game has access to all processors and reports eight physical cores with two threads each. The patch leaves CPU affinity alone and keeps the original worker count on other layouts or when topology detection fails. To keep the original worker count while using the other optimizations, set `SM_PHYSICS_KEEP_WORKERS=1` before launching. In Steam, use this launch option.

```text
SM_PHYSICS_KEEP_WORKERS=1 %command%
```

The patch retains the packed SSE2 math and other optimizations from earlier releases.

- Prepare the relative rotation, absolute rotation and contact threshold once per body pair. The tree walk reuses them for every box in that search.
- Process three coordinates together when rechecking previously detected pairs. This pass has its own floating-point addition order, which is preserved.
- Ask the CPU to fetch upcoming bodies in three scans that check activation and group connected bodies into simulation islands. The lookahead stops at the array boundary. Group numbers still follow the original body order.
- Keep the maximum squared solver error in a register across constraints. On the game's existing AVX/FMA path, overlap division with velocity updates and use separate masks for lower and upper limits. The original dot products, fused multiply-add boundaries, iteration counts and constraint order are preserved.

The patch leaves Smart mode, simulation timing, contact thresholds and sleeping rules unchanged. Rendering, scripting and networking can still limit performance. Use **Roll back** in Patch Manager to compare with the previously installed version.

## Verification

### Version 0.12.0

Using four long trains in motion, two launches per version in A/B/B/A order recorded 40,320 sensor updates each. The 112 sensors took an average of 1.896 ms per tick with 0.11.0 and 0.965 ms with 0.12.0. The sensor job runs outside the measured physics step, so this saving is not a percentage reduction in solver time.

With sensor timing disabled, four moving trains delivered 20.88 and 31.45 FPS with 0.11.0 versus 35.43 and 35.21 FPS with 0.12.0. One baseline fell below 39 ticks per second. Three moving trains averaged 69.74 and 72.22 FPS respectively. The timed four-train runs averaged 30.46 and 33.50 FPS. The trains received repeated impulses on flat ground in solo play with Dynamic 0.13.0 and Simple 6. These short runs cannot predict FPS on rails or multiplayer stability.

A separate diagnostic compared the result of 158,104 compound queries against the original traversal on the same inputs. Every sensor callback matched byte for byte. The two isolated Lua fixtures (including both fixed and moving supports) matched across 21,630 sensor states including color changes, single-tick pulses, nearer obstructions and same-body toggle signals. The native harness also checked 510,022 complete tree walks including ties, stack growth, guarded three-element vectors and nonfinite inputs.

### Version 0.11.0

The two contact sites passed 800,000 bitwise comparisons with the original instructions, including signed zero, subnormal and nonfinite inputs. A separate four-train diagnostic sampled one tree walk in eight and matched all 183,379 candidate pairs in order across 51,775 completed comparisons.

The Linux harness runs the original Win64 broad-phase function and its patched counterpart with synthetic trees. It relocates only the four calls to the aligned allocator and deallocator in each test copy, after verifying their targets. On 2,000 randomized walks and additional edge cases, the two functions reported the same 611,106 ordered leaf pairs. Tests cover null roots, shared trees, touching boxes, separated axes, a NaN, relocation of the pending stack in a callback and 321-leaf skew trees that grow the stack from 128 to 1,024 entries. The callback that moves a leaf also relocates the stack, so the next walk step must use the updated storage and bounds.

Set `SM_BENCH_BROADPHASE=1` when invoking `tests/compare.py` for an optional timing comparison. It alternates original, preview, preview and original on two synthetic 400-leaf trees. Each timing averages twelve traversals with a trivial counting callback. This isolates tree traversal. The game also creates real pairs, runs contact detection, solves constraints and renders the world. This test cannot determine the change in frame rate, long-term trajectories or network synchronization.

### Version 0.10.0

A native Linux test compared 50,000 synthetic groups with the 0.9.0 dispatcher. The two builds made the same calls with identical ordered body, joint and contact lists in all cases. They split 39,673 groups and kept 10,327 intact. The group tests also cover 15 and 16 bodies outside the largest component, redundant edges and an early bridging contact. They passed with AddressSanitizer and UndefinedBehaviorSanitizer. Disposable installer tests upgraded from each published version from 0.1.0 through 0.9.0 and restored each previous DLL.

These median CPU times cover only dispatch with a stub solver and synchronous callbacks on synthetic chains. The two builds alternated in an A/B/B/A sequence for 20 measured batches each. The first two layouts used 141 bodies, 150 joint records and 2,720 contact records. The others used 277 bodies, 293 joint records and 5,440 contact records.

| Synthetic layout | 0.9.0 µs per call | 0.10.0 µs per call |
|---|---:|---:|
| One connected chain | 2.61 | 1.38 |
| Ten bodies outside the largest chain | 18.60 | 1.19 |
| First contact connects two chains | 36.50 | 3.19 |
| Contact 2,771 connects two chains | 35.32 | 16.26 |
| Last contact connects two chains | 35.56 | 31.68 |
| Two independent chains | 48.37 | 45.54 |

The absolute savings on one connected chain were small. The timings exclude actual constraint solving, thread scheduling and rendering. They cannot predict game FPS or multiplayer behavior.

### Version 0.9.0

Offline Creative train scene on a Ryzen 7 5800XT under Proton CachyOS at 2560×1440 with Simple 4, Renderer Performance 0.2.0 and frame generation disabled. The game logged 40 physics ticks per second in every short run. Each run restored the same starting save for that layout and measured game frames over ticks 240 through 1,200. The close layout ran in the order 0.9, 0.8, 0.8, 0.9.

| Layout | 0.8.0 native FPS | 0.9.0 native FPS |
|---|---:|---:|
| Two independent trains in a single group | 32.00, 32.46 | 54.33, 54.83 |
| One train shifted four metres sideways | 53.83 | 54.50 |

The first layout gained about 69% on average. The second already used separate groups and showed little change in a single comparison. The results describe this particular CPU and scene.

I counted the compound collision tree searches separately over 20 consecutive steps on the close layout. Each step started 761 tree searches. Multiplying the two trees' leaf counts and summing across searches gives 5,127,034 possible shape pairs per step. On average, the traversal made 158,408 comparisons including internal nodes. Only 39,342 comparisons reached individual shape pairs (0.77% of the possible pairs), and 5,987 passed the bounds check. A passing pair still needs a detailed test to establish contact. With four metres more separation, the same counters measured 39,352 individual comparisons per step. The small difference helps explain why optimizing the solver group mattered more in this case. The diagnostic counters are absent from the release build.

A third layout shifted one train a metre toward the other to force contact. Across 357 calls with the 277-body group, the patch kept the group together every time. A contact record joined the two joint-connected sets in each of the 20 steps sampled in detail.

In a separate run on the close layout, I cycled through Smart and two Simple settings, returned to Simple 4, then left the main pause menu open for ten minutes. The world continued simulating. It advanced 24,000 ticks and rendered 29,083 frames (48.47 FPS). One-minute averages ranged from 47.88 to 49.30 FPS. The next 21 measured seconds after resuming averaged 48.90 FPS at 40 ticks per second. The diagnostic build recorded the 277-body group on every step of the ten-minute interval and split it every time. The higher quality settings were slower during the switches.

A separate diagnostic build recorded each dynamic body's transform, linear velocity and angular velocity at solver entry. It compared the original group dispatch against the new dispatch on fresh copies of the close layout. All 388,800 records matched bit for bit across 324 bodies and 1,200 consecutive simulation steps. This covers one offline starting state. Render-frame Lua snapshots can sample adjacent physics ticks when the frame rate changes.

The native harness also tests synthetic groups with 48 to 1,024 bodies, up to 32,768 contacts and 32,768 joints, shared fixed terrain, interleaved constraints and changing links. It verifies that each input reaches the solver once and in the original relative order. It checks both serial and concurrent worker callbacks and fallback to the original input arrays when a contact or joint connects the two groups.

### Version 0.8.0

**Frame rate was effectively unchanged.** Four short runs used fresh copies of one offline Creative train scene at 1280×720 on a Ryzen 7 5800XT under Proton CachyOS with Renderer Performance 0.2.0 enabled. In order, the runs used 0.7.0, 0.8.0, 0.8.0 and 0.7.0. Each covered 960 ticks after 240 warmup ticks. The game logged 24 seconds per interval, about 40 simulation ticks per second.

| Physics Performance | Estimated FPS per run | Mean FPS |
|---|---|---:|
| 0.7.0 | 58.04, 58.12 | 58.08 |
| 0.8.0 | 58.33, 57.88 | 58.10 |

Separate motion recordings sampled 324 dynamic bodies at 12 checkpoints. Positions, linear and angular velocities and rotations matched at ticks 40, 79 and every 200 ticks from 200 through 1,200. They differed at ticks 78, 80, 81 and 82. During this window each version sometimes reported identical values across consecutive ticks in the same rendered frame. The 0.8.0 sample at tick 80 matched tick 79 on both versions. The largest same-tick position difference was 0.0249 game units and the largest rotation difference was 79.1 degrees. Sampling timing could explain the early differences. These observations cannot establish identical simulation trajectories.

Two instrumented comparisons used fresh copies of the same offline train scene and reversed the order of the versions for the second comparison. Each version processed 4,031,616 candidate pairs over 678 measured steps. The counts for each contact routine and each shape type matched at each step. Parallel workers can finish in different orders.

| Contact routine | Calls per version | Median counter ticks in 0.7.0 | Median counter ticks in 0.8.0 | Change in total measured time |
|---|---:|---:|---:|---:|
| Convex shapes | 2,312,908 | 4,446 | 3,648 | −15.8% |
| Box pairs | 308,396 | 342 | 380 | +2.7% |

Summed across both routines, the measured time fell 14.7% in the first comparison and 16.5% in the second, or 15.6% overall. The convex routine took less total time in 666 of 678 steps. These timings use the CPU timestamp counter and include measurement overhead. They cover part of the physics update. Workers can overlap, and a frame also includes solving, rendering and other work. The distributed DLL contains no probes.

### Version 0.7.0

Three short runs per configuration used fresh copies of the same offline Creative train scene under Proton CachyOS at 1280×720 on a Ryzen 7 5800XT with Renderer Performance 0.2.0 enabled. Each run covered 960 simulation ticks after 240 warmup ticks. All nine runs measured 40 simulation ticks per second. Compare within this series because the starting save changed.

| Physics Performance | Estimated FPS per run | Mean FPS |
|---|---|---:|
| 0.6.0 | 53.33, 53.08, 53.38 | 53.26 |
| Collision changes alone | 54.67, 55.08, 54.29 | 54.68 |
| 0.7.0 | 56.17, 55.71, 55.46 | 55.78 |

An offline replay of 1,477 tree walks from two simulation steps produced the same 11,899 ordered candidate pairs with the original game code, 0.6.0 and 0.7.0. These are potential contacts. The game still decides which shapes actually collide. The native tests also cover a 300-level tree that grows the stack twice and a callback that moves the shared leaf away. In 32 large test cases, including overflow at the last entry in a range, the body data and island links matched the game byte for byte.

Separate motion runs sampled 324 dynamic bodies at eight checkpoints over 30 seconds. Across three 0.6.0 runs and two 0.7.0 runs the median position difference in each comparison was below 0.001 game units. The largest difference was 0.252 between baseline runs, 0.206 between the two 0.7.0 runs and 0.493 across versions. One assembly moved less along the track in both 0.7.0 runs. Fast rotations varied too. The sample is too small to determine how much of this drift is caused by the patch. Test precision builds on a save copy.

### Version 0.6.0

Four short runs per version used fresh copies of one offline Creative train scene under Proton CachyOS at 1280×720 on a Ryzen 7 5800XT. Renderer Performance 0.2.0 was enabled. Each run covered 960 simulation ticks after 240 warmup ticks. The log clock reported 24 seconds in each case, about 40 simulation ticks per second. The starting save differs from previous test series.

| Physics Performance | Estimated FPS per run | Mean FPS |
|---|---|---:|
| 0.5.0 | 45.75, 44.71, 45.21, 43.46 | 44.78 |
| 0.6.0 | 55.71, 52.92, 52.67, 52.21 | 53.38 |

The native test harness compared the original and patched callback order in 30 large kinematic scans and 180 large bounds scans. Cases cover the dispatch threshold, no eligible bodies, early and late matches, callback changes to the object array, and waking a later body.

Separate offline runs compared all 324 dynamic bodies at eight checkpoints. Across 2,592 samples, the 95th percentile center-of-mass difference was 0.1023 game units between two 0.5.0 runs. It was 0.0651 and 0.1045 when comparing each with 0.6.0. Fast rotation still varied between runs. These checks cannot establish identical motion or live multiplayer synchronization.

### Version 0.5.0

Four runs per version used fresh copies of the same offline Creative train scene at 1280×720 under Proton CachyOS on a Ryzen 7 5800XT. Renderer Performance 0.2.0 stayed enabled. Each measurement covered 960 simulation ticks after 240 warmup ticks, with a fixed camera and the motion recorder off. The game logged 24 seconds for each interval, or about 40 ticks per second.

| Physics Performance | Estimated FPS per run | Mean FPS |
|---|---|---:|
| 0.4.0 | 33.29, 37.25, 35.21, 42.83 | 37.15 |
| 0.5.0 | 52.13, 51.75, 51.79, 51.71 | 51.84 |

These are short runs on one system. The baseline varied between launches. Keep comparisons within this test series because the starting save changes between releases.

Separate motion runs matched all 333 dynamic body IDs at eight checkpoints. Across 2,664 samples the 95th percentile center-of-mass distance was 0.0289 game units between two 0.4.0 runs and 0.0237 and 0.0214 when comparing each with 0.5.0. A fast-spinning body produced a larger peak angular velocity difference in the cross-version comparison. These results do not establish identical trajectories.

A separate instrumented run compared alternating implementations in a large offline Creative train scene. The simulation had about 180,000 collision objects. Median times for the three routines are shown below. The instrumented prototype also varied the distance of cache hints. These measurements exclude other work in the tick and cannot predict total FPS.

| Routine | 0.4.0 | 32-range prototype |
|---|---:|---:|
| Initialize islands and find unions | 3.07 ms | 1.85 ms |
| Record island assignments | 1.59 ms | 0.83 ms |
| Check kinematic bodies | 1.98 ms | 1.48 ms |

A diagnostic build also compared both island passes against the game's original instructions on copies of the same live inputs. Across 25 paired samples, each with 180,002 objects and 333 dynamic bodies, there were no differences in the checked body fields, dynamic counts or parent links. The release contains no diagnostic code.

The native tests compare the original game routines with the new code on 28 large lists, including the threshold, fixed objects only, all dynamic objects, mixed bodies and 63 or 64 moving bodies per range. Four threads process uneven ranges. Counts, complete body records and the parent links must match byte for byte.

### Version 0.4.0

The new scan matched the original callback order in 5,130 cases covering empty lists through 512 bodies, forced updates, changing modes, list growth, shrinkage and replacement. On a synthetic shuffled list of 262,144 mostly inactive bodies, one system measured 6.44 ns per body originally and 4.49 ns with prefetching. This isolates the scan and excludes the cost of updating the actual bounds.

At 1280×720 on a Ryzen 7 5800XT under Proton CachyOS, fresh copies of one offline Creative train scene produced the following results. Renderer Performance 0.2.0 stayed enabled. Each run used a fixed view for roughly 30 seconds, with the motion recorder disabled.

| Physics Performance | Estimated FPS per run | Mean FPS |
|---|---|---:|
| 0.3.0 | 33.46, 29.34, 29.43 | 30.74 |
| 0.4.0 scan | 35.62, 35.97, 32.20 | 34.60 |

FPS is estimated from frames per simulation tick at approximately 40 ticks per second. One run per version included CPU profiling. The first two new runs used the candidate scan and the last used the packaged build with an additional module lifetime check. Run-to-run variation was large. The tests support a faster scan on this machine. They do not predict a specific FPS increase for other worlds.

Separate motion tests recorded 333 bodies at eight checkpoints through tick 1,200. Across those 2,664 samples, two baseline runs differed by a median of 0.00707 game units at the center of mass. Comparing the first baseline with the packaged build gave 0.00705. The respective maxima were 0.229 and 0.238. Individual rotations and angular velocities varied even between baseline runs. This test cannot establish deterministic world motion.

In a separate drop test, four blocks fell onto a raised platform. The two isolated blocks finished at the same recorded positions across all four runs with the usual 144 FPS cap. One block in the colliding pair finished 0.22 units apart between the two earlier-version runs and 0.31 units apart between the two new-version runs. Contact trajectories varied even with identical code. Compare several runs before attributing an individual difference to a patch.

At a fixed 20 FPS cap, the two isolated blocks matched in all 300 recorded samples per body after spawning. The colliding pair diverged after 80 matching samples. One block finished 0.107 units from the first baseline position, compared with 0.192 units between two baseline runs. These are offline observations on one fixture.

### Multiplayer

Version 0.9.0 keeps the existing network protocol, authority and tick rate. Splitting independent solver inputs can change worker timing. The offline comparisons ran with Networking Fix and Multiplayer Sync installed. They cannot establish live host and guest synchronization. For a multiplayer comparison, use matching versions, physics settings and world mods. Watch the guest for corrections after collisions, after reconnecting and when a creation goes to sleep. A rollback changes the installed code. It cannot undo world changes saved during a test. Use a copy of the save for comparisons.

### Earlier results

Two runs per version on fresh copies of the same offline creative train scene averaged about 42 FPS on 0.2.0 and 46 FPS on 0.3.0. Both held about 40 simulation ticks per second. FPS was estimated from frame counts over roughly 1,200 ticks after loading, at 1280×720 under Proton CachyOS on one eight-core, sixteen-thread machine. Scheduling changes can affect execution order. These tests do not establish identical whole-world trajectories or multiplayer behavior.

### Reproducible checks

The test harness uses the installed game's original instructions, the assembled replacement blocks and a native build of the C scans. It checks all 31 edit boundaries and the solver dispatch pointer, validates region fingerprints and verifies the activation and bounds callback targets. It compares one million cases for bounds, overlap decisions, new and cached transforms and maximum solver errors. The AVX/FMA test compares two million solver updates bit for bit, including returned residuals, impulses and velocities. It also checks callback order, body state and island parent links across different array lengths.

The harness also compares 250,000 inputs for box corners, small hulls, projected bounds, initial support queries and GJK transforms with the original game instructions. It repeats the same sequence with subnormal values flushed to zero. Tests include signed zero, tied vertices, nonfinite inputs and planar projection. The transform tests supply the two support points directly and check the coordinates passed to the next iteration.

A synthetic test submits all 190 pairs of 20 bodies on a 5 by 4 grid to the game's tree walk. Each body contains 64 unit cubes. The original and patched searches emitted identical ordered lists of candidate pairs for separated, touching and overlapping arrangements. Another 10,000 walks start at varying depths in each tree and compare every pair in order. Search times exclude contact generation, solving and rendering. The harness reports individual timings as well. A single box check includes setup that the full walk shares across many boxes. Solver performance also depends on how many consecutive constraints share the same bodies.

## Optional sensor checks

Use a disposable, empty, flat Creative world in an isolated single-player test installation with DevConsole enabled. The scripts move the player and create, paint and delete test objects. Append exactly one of the two files in `tests/sensors` to the test copy of `Data/Scripts/game/worlds/CreativeBaseWorld.lua`. Wait for `PILETICK 900`, save the log, then restore the original script and save before each launch. Keep Simple 6, camera and other patches fixed. Compare the two versions with the same fixture.

```sh
python patches/physics-performance/tests/sensors/check.py colors colors-011.log colors-012.log
python patches/physics-performance/tests/sensors/check.py onboard onboard-011.log onboard-012.log
python patches/physics-performance/tests/sensors/check.py mobile mobile-011.log mobile-012.log
```

`colors.lua` checks five color filters, one unfiltered sensor, rapid repainting and 16 passes of moving targets. `onboard.lua` checks six buttons and six toggles with targets on the same body, temporary obstructions and removal. For the mobile pair, set `local mobile = true` in `onboard.lua` for both launches. That variant requires actual displacement under repeated impulses. The checker requires 721 complete samples and compares every output bit. Run performance measurements separately without these loggers.

## Optional frame timing

On an isolated test copy with `DevConsole` set to 1, append `tests/ticks.lua` once to `Data/Scripts/game/worlds/CreativeBaseWorld.lua`. Use a fresh copy of the same save for each run and leave the camera still. Record at least 1,200 ticks and save one log per run. The script below compares frame and tick counters from ticks 240 to 1,200. The log clock has one-second resolution. Keep the versions separate when averaging.

```sh
python patches/physics-performance/tests/rate.py first.log second.log
```

## Optional motion comparison

The release package contains only the installer and DLL. The source tree also includes a motion recorder and an offline comparison script. Use an isolated test game with a disposable Creative save. Append `tests/motion.lua` once to the test copy of `Data/Scripts/game/worlds/CreativeBaseWorld.lua` and set `DevConsole` to 1 in the test profile. Restore the same starting save before each run. Keep input and physics quality fixed. Collect one game log per launch with the same number of samples. Restore the test files afterwards.

The recorder logs dynamic body IDs, centers of mass, velocities and rotations at ticks 40 and 80, then every 200 ticks. It does not create objects. Run the baseline twice to measure normal variation before comparing with another version. Use logs from a single world with consistent body IDs. Keep logs private. Recording adds overhead, so measure FPS separately.

```sh
python patches/physics-performance/tests/motion.py first.log second.log
```

Each output row reports the tick, body count, and median and maximum differences for the four fields. The comparison treats opposite quaternion signs as the same orientation. It rejects incomplete data or mismatched identifiers.

## Build and reproduce

Use Linux x86-64 with GCC, MinGW-w64, Python and filelock. Set `GAME` to your game directory. The comparison extracts verified code from your local executable into a temporary directory, runs it against the replacement blocks and removes the temporary files. The installer test uses a disposable copy and requires the shared loader.

```sh
bash patches/physics-performance/runtime/build.sh
python patches/physics-performance/tests/compare.py "$GAME/Release/ScrapMechanic.exe"
python patches/physics-performance/tests/installer.py "$GAME"
python Patch-Manager/build_patch_releases.py --patch physics-performance --version 0.12.0
```
