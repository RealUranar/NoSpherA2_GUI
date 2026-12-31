# The job queue

You can press **Run** in one task, go on to the next and press Run there too: the jobs wait in a queue and run one
after another. One at a time, because NoSpherA2 writes fixed file names into its folder and two jobs there would
overwrite each other.

## Where you see it

- **Step 3 of the task** says *Queued: 1 job ahead*, then *Running: <step> · 0:12* with a progress bar. While the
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
- Quitting the program stops every running job.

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
- Closing the window while a job runs or waits asks first; then it cancels the running job and drops the queued ones.
- Each job writes `NoSpherA2.log` (or the name the task gives) into its working folder; the Project tree's
  right-click **Open log** shows it later.
