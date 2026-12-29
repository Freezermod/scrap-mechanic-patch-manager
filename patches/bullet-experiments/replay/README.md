# Native row replay

Use this Linux x86-64 tool to test constraint scheduling independently of rendering and game timing. It requires GCC, pthreads, SSE4.1, FMA and a local Scrap Mechanic 0.7.3.776 executable. It reads two self-contained native row routines, verifies both SHA-256 digests and assembles the harness in a temporary directory. No executable bytes or game snapshots are included. It leaves the installation untouched.

Run these commands from this directory with `EXE` set to the path of `ScrapMechanic.exe`. The first test is portable and runs without the game. The next tests use deterministic chains, crossing constraints and bodies shared by all rows. They include short joint budgets, a body with zero inverse mass, zero friction and nonzero friction.

```sh
cc -std=c11 -O2 -Wall -Wextra -Werror -fsanitize=address,undefined test_waves.c -o /tmp/sm-waves
/tmp/sm-waves
python replay.py "$EXE" --passes 50 --repeat 1 --check-all --threads 2 3 4 5 6 7 8
python replay.py "$EXE" --passes 50 --repeat 1 --check-all --dependencies --sanitize
```

## Checking Dynamic 0.12 arithmetic

Add `--inline-rows --dependencies --check-all` to compare Dynamic’s inlined calculations against the original game functions. This combination first checks 262,144 individual updates across four rounding modes with denormal flushing enabled and disabled. It compares both endpoints, the complete row and the squared residual. Fixtures include a shared endpoint, exact lower and upper bounds, signed zeros and small finite values. It then checks every pass on the requested snapshots. The replay deliberately retains zero-friction rows to isolate arithmetic and scheduling from the optional filter. The in-game diagnostic covers that filter separately.

With `--inline-rows`, the default two-thread capacity rises to 2550 for groups with at least 340 passes, 1024 joint rows and twice as many joint rows as contacts or more. Other cases use the original capacities. An explicit nonzero `--capacity` always takes precedence.

## Replaying an existing capture

Set `SNAPSHOTS` to a trusted local row capture. Use the iteration budget from the original scene. For Simple 6 the budget is 550 including pass zero, so the replay covers passes 1 through 549.

```sh
python replay.py "$EXE" "$SNAPSHOTS" --passes 550 --pin --check-all > barrier.csv
python replay.py "$EXE" "$SNAPSHOTS" --passes 550 --pin --check-all --dependencies > dependencies.csv
python replay.py "$EXE" "$SNAPSHOTS" --passes 550 --pin --dependencies --threads 4 6 8 \
  --capacity 1200 1450 1750 2400 --repeat 5 > capacities.csv
```

If the same run also recorded the end of the last pass, pass that second file as `--expected "$FINAL_STATES"`. Its headers and record order must match the input file. This checks the serial result against the recorded game state before comparing threaded runs. Without this option the serial replay is the only reference.

Each input snapshot starts immediately after the initial pass, with identity row permutations, paired contact and friction indices, and no additional joint callbacks. The capture must contain consecutive records in this order.

| Data | Encoding |
| --- | --- |
| Header | Four little-endian 32-bit unsigned values for sample number, solver body count, joint row count and contact row count |
| Bodies | 256 bytes per solver body, including any fixed body |
| Joint rows | 192 bytes each |
| Contact rows | 192 bytes each |
| Friction rows | 192 bytes per contact, in the same order and with the same two body indices |

Treat captures as private. Stored game pointers remain opaque. The harness derives row addresses from the validated body counts and indices.

## Interpreting the CSV

The serial reference visits joints, normals and frictions in original array order, using the stock row kernels. The parallel run retains all rows, including zero-coefficient friction, and uses the runtime's wave planner and joint ordering. A slot is one lane's work in one batch. A body belongs to at most one lane in a batch. The default protocol joins all lanes at each batch. With `--dependencies`, each lane waits only for the previous owners of the bodies it uses. All lanes still meet at the end of each pass. The weights are 10 for joints, 9 for contact normals and 4 for frictions. The planner defaults to a weighted capacity of 2400 for two threads, 1450 for three through six, and 1750 for seven or eight. A lane that reaches the chosen capacity accepts no additional work in that batch.

Every run compares the final bytes of all four arrays, including signed zeros, and each pass's squared peak residual. `--check-all` adds a separate untimed run comparing every byte after **each** pass. A mismatch stops the process with the sample and pass. This checks the replayed numerical state. It cannot validate the first pass, callbacks, caller scheduling, integration, subsequent collisions or multiplayer behavior.

- `serial_ms` and `parallel_ms` are median wall times for all replayed passes, excluding planning, thread creation, verification and the instrumented run. Each default median uses three repetitions per snapshot. `speedup` divides serial by parallel time.
- `wait_pct` comes from a separate run. It divides the sum of intervals spent publishing and waiting for dependencies and barriers by the summed time of the participating lanes. Clock overhead, spin time and possible descheduling contribute. This is an approximate synchronization cost, independent of the system CPU utilization display.
- `--pin` binds workers, including the caller, to available logical CPUs in ascending order. Check the topology before treating these as separate physical cores. The game may schedule them differently.
- `--limit` restricts the number of snapshots. `--capacity` and `--threads` can each take a list of numbers for a parameter sweep. Avoid timing under the sanitizers. Repeat the tests in reverse order to check load and frequency effects.

The row-level timing excludes other work in a physics step and all graphics work. Confirm any change in a separate in-game trial before selecting a profile.
