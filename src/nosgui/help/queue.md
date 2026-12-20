# The job queue

You can press **Run** in one task, go on to the next and press Run there too: the jobs wait in a queue and run one
after another. One at a time, because NoSpherA2 writes fixed file names into its folder and two jobs there would
overwrite each other.

## Where you see it

- **Step 3 of the task** says *Queued: 1 job ahead*, then *Running: <step> · 0:12* with a progress bar. While the
  job waits or runs, **Run** turns into **Cancel**.
- **The toolbar** (top right) shows *1 running, 2 queued*; click it for the Jobs tab.
- **Jobs** (bottom panel): every job of this session with its status (queued, running, done, failed, cancelled),
  start time and duration.
- **Log**: the output of the running job, its progress bar, the elapsed time and **Cancel**.

## Cancel, remove, run again

In the Jobs tab select a job, then:

- **Cancel** stops the running job, or takes a queued one out before it starts.
- **Remove** takes a finished job off the list (its files stay on disk).
- **Run again…** opens its task with the same files and settings, not yet run ([repeating a job](help:presets#repeating-a-job)).
- **Clear finished** empties the list of everything that has ended.

A cancelled job says so in its task (*You cancelled this run*); the results of the run before stay shown, marked
*From the previous run*. A failed or cancelled job does not stop the queue: the next job starts.

## Good to know

- Jobs of DUSK's *Afterwards* boxes (maps, form factors, bonding analysis) start only when DUSK finished and wrote a
  new wavefunction; otherwise they are not started and the window says why.
- Closing the window while a job runs or waits asks first; then it cancels the running job and drops the queued ones.
- Each job writes `NoSpherA2.log` (or the name the task gives) into its working folder; the Project tree's
  right-click **Open log** shows it later.
