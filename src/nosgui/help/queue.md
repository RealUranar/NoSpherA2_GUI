# The job queue

You can press **Run** in one task, go on to the next and press Run there too: the jobs wait in a queue and run one
after another. One at a time, because NoSpherA2 writes fixed file names into its folder and two jobs there would
overwrite each other.

## Where you see it

- **Step 3 of the task** says *Queued: 1 job ahead*, then *Running: step · 0:12* with a progress bar. While the
  job waits or runs, **Run** turns into **Cancel**.
- **The toolbar** (top right) shows *1 running, 2 queued*; click it for the Jobs tab.
- **Jobs** (bottom panel): every job of this session with its status (Queued, Running, Done, Failed, Cancelled; Stopped early: an XCW fit ended at its target),
  start time and duration.
- **Log**: the output of the running job, its progress bar, the elapsed time and **Cancel**.

## Cancel, remove, run again

In the Jobs tab select a job, then:

- **Cancel** stops the running job, or takes a queued one out before it starts.
- **Remove** takes a finished or waiting job off the list (its files stay on disk).
- **Run again…** opens its task with the same files and settings, not yet run ([repeating a job](help:presets#repeating-a-job)).
- **Clear finished** empties the list of everything that has ended.

A cancelled job says so in its task (*You cancelled this run*); the results of the run before stay shown, marked
*From the previous run*. A failed or cancelled job does not stop the queue: the next job starts.

## Start now, beside the running job

While a job runs, each task panel and the DUSK panel show a tick box **Start now, beside the running job** under
Run. Ticked, the job starts at once in its own worker process instead of waiting in the queue. Use it for a small job
next to a long one, for example a map while an XCW scan runs. Two large jobs at once share the processor and the
memory, and both get slower.

- The **Log** tab and the progress bar stay with the queue's job. A job started beside it has its own log file: open
  it from the Project tree or the job list.
- The job list shows both jobs as running.
- Jobs that follow a DUSK step started beside it also run beside the queue, one after another.
- A job never starts beside another one in the same folder: the two would write over each other's log and files
  (NoSpherA2.log, the form-factor table, the NA2_ files of an XCW). It waits in the queue instead, and the banner says so.
- The tick is for one run: it is cleared after Run.
- **Cancel** works as for any job.
- Quitting the program stops every job running on this computer.

## Run on a compute cluster

A long task can run on your group's cluster (a remote server or supercomputer with Slurm) instead of on this computer. The cluster needs JobDesk,
and this program needs JobDesk's Python package; ask whoever looks after the cluster.

1. Log in once in a terminal with `ssh <name>`. It must work without any question.
2. **File → Compute cluster…**: type that name, click **Connect**, set version, CPUs, memory and time limit, then **OK**.
3. Below the task, set **Run tasks on** to the cluster. It stays so until you change it.
4. Press **Run** as always.

- The Jobs tab says *Queued (cluster)*, then *Running (cluster)*; point at it to see more. The state can be a minute old.
- Jobs on the cluster do not wait for the ones here, and the ones here do not wait for them.
- While it runs, the **Log** tab shows the end of its log if no job runs here; right-click the job in the Project tree,
  **Open log**, brings it back there. There is no progress bar.
- When it ends, its files are copied into the task's folder and open like those of a run here.
- Once the cluster has the job (*Queued (cluster)*), you can close the program: the job goes on. The next start finds it again. If other steps were to follow (after DUSK),
  they start by themselves then, or a message leads you to the task.
- **Cancel** ends the job on the cluster; its files are not copied. Without a connection it is cancelled as soon as there is one.
- File names may have letters without accents, digits and `_ . + -` only. Folder names do not matter.
- The cluster has its own NoSpherA2. An older one may not know every task: **DUSK needs a version that contains it**. When
  a file is missing after a run, the task says which.
- The comparison of disorder parts and the maps of a single XCW step always run here, and an XCW fit on the cluster has no live monitor.
  A DUSK search with a machine-learned potential can run only here, where the potential is installed.

## Let an AI assistant run jobs

Click **MCP: off** at the bottom right of the window. It then reads **MCP: on**, and a message shows the command your
assistant (Claude, or any other that speaks MCP) needs once. The assistant can then list the tasks, run them on files
you name and read how they ended. Its jobs are ordinary jobs of this window, with one difference: a task it runs
replaces what you had set in that task's panel.

- Only programs running under your own user name can use it, and only while the window is open.
- With two windows open, the first one that has it switched on gets the jobs.
- The choice is remembered. Click **MCP: on** to switch it off.

## Notifications

When a job finishes, fails or is stopped while the window is in the background or minimised, a system notification
names the job, how it ended and how long it took; clicking it brings the window back. An XCW scan also tells you once
when its GooF reaches the target (*Target GooF 1.00 reached at λ 0.37*). The taskbar entry flashes as well, until
you come back to the window; where the system has no notification area, that is all you get. A job you cancelled
yourself tells nothing. Turn them off with **View → Notify when a job ends**.

## Good to know

- Jobs of DUSK's *Afterwards* boxes (maps, form factors, bonding analysis) start only when DUSK finished and wrote a
  new wavefunction; otherwise they are not started and the window says why.
- Closing the window while a job runs or waits here asks first; then it cancels the running job and drops the queued ones.
- Each job writes `NoSpherA2.log` (or the name the task gives) into its working folder; the Project tree's
  right-click **Open log** shows it later.
