============
CPU Profiles
============

vmprof is a `statistical profiler`_: it gathers information about your code by
continuously taking samples of the call stack of the running program, at a
given frequency. This is similar to tools like `vtune`_ or `gperftools`_: the
main difference is that those tools target C and C-like languages and are not
very helpful to profile higher-level languages which run on top of a virtual
machine, while vmprof is designed specifically for them. vmprof is also thread
safe and will correctly display the information regardless of usage of threads.

Profiling a program writes a profile file, which you then open in a viewer.
To get a quick overview in the terminal::

    python -m vmprof <program.py> <program parameters>

To keep the profile around, which is what you want for every viewer other
than the one above::

    python -m vmprof -o profile.prof <program.py> <program parameters>

That file can be read by the bundled ``vmprofshow`` command, by the Firefox
Profiler and by kcachegrind. :doc:`viewers` covers all three.

For more advanced use cases, vmprof can be invoked and controlled from within
the program using the given API.

.. _`vmprof`: https://github.com/vmprof/vmprof-python
.. _`gperftools`:  https://code.google.com/p/gperftools/
.. _`vtune`: https://software.intel.com/en-us/intel-vtune-amplifier-xe
.. _`statistical profiler`: https://en.wikipedia.org/wiki/Profiling_(computer_programming)#Statistical_profilers

Requirements
------------

vmprof 0.6 supports CPython 3.10 through 3.14 and PyPy, on Linux, Mac OS X and
Windows. Native profiling is available on Linux and Mac OS X.

Installation
------------

Installation of ``vmprof`` is performed with a simple command::

    pip install vmprof

PyPI ships wheels for Linux, Mac OS X and Windows, with the libunwind shared
objects bundled in. If you build from source you need the CPython development
headers, and on Linux the libunwind headers as well. On Debian or Ubuntu those
are the ``python3-dev`` and ``libunwind-dev`` packages. On Windows you need the
Microsoft Visual C++ compiler for your Python version.

Command line options
--------------------

After ``-m vmprof`` you can specify some options:

* ``-o file`` - save the profile to a file, to open in a viewer later.

* ``-p period`` - seconds between profile runs, sets the profiling frequency.
  The value must be between 1e-6 and 1.0, and should not result in a round
  number when converted to Hz to avoid aliasing problems. Default is 0.00099
  which results in ~1kHz. On Linux, a shorter period gives no more samples;
  see `Sampling period`_.

* ``-n`` - enable all C frames, only useful if you have a debug build of
  PyPy or CPython.

* ``-m`` - indicate that the provided program should be executed as a module (like ``python -m``). Example: ``-m vmprof -m http.server``

* ``--lines`` - enable line profiling mode. This mode adds some overhead to profiling, but in addition to function calls it marks the execution of the specific lines inside functions.

* ``--mem`` - also record the total RSS of the process alongside the stacks.

* ``--jitlog`` - on PyPy, also write the JIT compiler log. See :doc:`jitlog`.

* ``--help`` - display help
  
* ``--config`` - a ini format config file with all options presented above. When passing a config file along with command line arguments, the command line arguments will take precedence and override the config file values.

Example `config.ini` file::

  [global]
  period = 0.0099
  lines = True


.. _api:

API
===

There is also an API that can bring more details to the table,
but consider it unstable. The current API usage is as follows:

Module level functions
----------------------

* ``vmprof.enable(fileno, period=0.00099, memory=False, lines=False,
  native=None, real_time=False)`` - start writing ``vmprof`` data to the file
  with file descriptor ``fileno``. When ``native`` is on, the file must be
  opened for reading as well as writing (e.g. ``open(path, 'w+b')``).

  * ``period`` - seconds between samples, as a float. It must be at least
    1e-6 and less than 1.0. The default of 0.99 ms is about 1 kHz. See
    `Sampling period`_ before making it shorter.

  * ``memory`` - also record the total RSS of the process with each sample.

  * ``lines`` - also record the line being run in each Python frame, not just
    the function. This adds some overhead. It is not supported on PyPy, where
    it is ignored with a warning.

  * ``native`` - also record the C frames between the Python frames, using
    libunwind, so that time spent in C extensions, cffi calls and the
    interpreter shows up with C function names. The default ``None`` turns it
    on for Linux and Mac OS X. On Windows it is not available and passing
    ``True`` raises ``ValueError``.

  * ``real_time`` - sample wall-clock time instead of CPU time. See
    `Real-time mode`_. Only available on Linux and Mac OS X.

* ``vmprof.disable()`` - finish writing vmprof data, disable the signal handler

* ``vmprof.insert_real_time_thread(thread_id=0)`` - in real-time mode, add a
  thread to the set of threads that are sampled. ``thread_id`` is a
  ``threading`` thread ident; ``0`` means the calling thread. Returns the
  number of registered threads, or -1 on failure. Raises ``ValueError`` if
  vmprof is not enabled in real-time mode.

* ``vmprof.remove_real_time_thread(thread_id=0)`` - in real-time mode, stop
  sampling a thread. ``0`` means the calling thread. Returns the number of
  registered threads, or -1 on failure. ``disable()`` removes all threads.

* ``vmprof.read_profile(filename)`` - read vmprof data from
  ``filename`` and return ``Stats`` instance.

  ``start/stop_sampling()`` - Disables or starts the sampling of vmprof. This
  is useful to remove certain program parts from the profile. Be aware that
  those program parts still can be in the profile if that code is reached
  from another point in your program. In addition note that unix and windows
  implementation behave differntly. Unix will increment/decrement a counter,
  whereas windows has only two states for the counter (0 and 1).
  This may change in future.

* ``with vmprof.span(name):`` - mark a named interval in the profile, the
  ``with`` gives its id. Without an enabled profiler the id is 0 and nothing
  is written.

``Stats`` object
----------------

Stats object gives you an overview of data:

* ``stats.get_tree()`` - Gives you a tree of objects

* ``stats.spans`` - the spans by id, with ``name``, ``start``, ``stop`` and
  ``thread_id`` (``threading.get_ident()`` of the thread that wrote it);
  ``stats.for_span(id)`` gives the ``Stats`` of only the samples inside it

``Tree`` object
---------------

Tree is made of Nodes, each node supports at least the following interface:

* ``node[key]`` - a fuzzy search of keys (first match)

* ``repr(node)`` - basic details

* ``node.flatten()`` - returns a new tree that flattens all the metadata
  (gc, blackhole etc.)

* ``node.walk(callback)`` - call a callable of form ``callback(root)`` that will
  be invoked on each node

Real-time mode
--------------

By default vmprof samples CPU time. The kernel sends ``SIGPROF`` after the
process has used ``period`` seconds of CPU (``setitimer(ITIMER_PROF)``), so a
thread that is sleeping or waiting for I/O is never sampled.

With ``real_time=True`` vmprof samples wall-clock time instead. It uses
``setitimer(ITIMER_REAL)``, and on each ``SIGALRM`` it sends the signal on
to every registered thread. Threads that are blocked are sampled too, which
shows where a program waits, not only where it computes. Only registered
threads are sampled: the thread that calls ``enable()`` is registered
automatically, and other threads must call ``insert_real_time_thread()``.

Real-time mode is only available from the API, not from ``python -m vmprof``.

Sampling period
---------------

In CPU-time mode, Linux checks the timer only on each scheduler tick, so you
get at most ``CONFIG_HZ`` samples per second of CPU time, usually 1000 or less.
A ``period`` shorter than 1 ms gives no more samples. Real-time mode uses
high-resolution timers and can sample much faster.

Sampling faster is risky. Each sample runs a signal handler that walks the
stack and writes it to the profile, and the program is stopped while it
runs. The overhead grows in proportion to the rate. In real-time mode it also
grows with the number of registered threads, since each one is signalled.
With ``native=True`` the handler unwinds the C stack with libunwind, and one
sample can take longer than 100 µs. If the period is shorter than the time
the handler takes, the program livelocks: it hardly runs at all, while the
profile file grows by hundreds of megabytes a minute. On PyPy with
``native=True`` and ``real_time=True``, a period of 0.25 ms worked but 0.1 ms
livelocked. Stay at the default period unless you need more samples, and
check the overhead before going below about 0.25 ms.

Why vmprof?
===========

vmprof was started when the choice was between deterministic profilers like
`cProfile`_, which distort the program they measure and are slow on PyPy, and
C-level samplers that only see the interpreter loop. That has changed: today
there are several good sampling profilers for Python. The ones most worth
comparing are `Tachyon`_, `py-spy`_ and Linux `perf`_. Where they differ is
how they see two kinds of code: Python code, run by an interpreter or a JIT,
and native code, i.e. C extensions and the interpreter itself.

Tachyon
-------

Tachyon (``python -m profiling.sampling``) is the sampling profiler in the
CPython standard library since 3.15. It runs in a separate process and reads
the target's Python frames out of its memory, so it adds almost no overhead to
the target and can attach to a process that is already running. It has many
views: wall, CPU, GIL and exception modes, async-aware stacks, flame graphs,
line heatmaps and Firefox Profiler output.

Tachyon only profiles CPython 3.15 and newer, and the profiling process must
be the same minor version as the target process. It does not support PyPy. Native code shows up only as a synthetic
``<native>`` frame marking the point where Python called into C, with no C
function names. Attaching to a running process needs ptrace rights (root or
``CAP_SYS_PTRACE`` on Linux, root on macOS).

py-spy
------

`py-spy`_ is an out-of-process sampler written in Rust and uses the same
approach as Tachyon. It supports a much wider range of CPython versions, from
2.3 onwards, and does not need to match the target's version. With
``--native`` it unwinds the C stack as well and merges it with the Python
stack, so C extension and Cython functions appear by name. This works on
Linux and Windows but not on macOS. It does not support PyPy, and attaching
needs the same privileges as Tachyon.

perf
----

`perf`_ samples the whole system from the kernel, so it sees native code
best: C extensions, shared libraries, the interpreter and kernel time, all
with real symbols. On its own it does not understand Python. Every Python
function looks like the same ``_PyEval_EvalFrameDefault`` frame. CPython 3.12
added ``-X perf``, which runs each Python function through a small
trampoline and writes a perf map file so that perf can name them. CPython
3.13 added ``-X perf_jit``, which uses DWARF unwinding instead. These need
the interpreter to be started with the option, and it changes how it runs.
perf only works on Linux and usually needs ``perf_event_paranoid`` lowered or
root. On PyPy, code generated by the JIT is just unnamed memory to perf.

Where vmprof fits
-----------------

vmprof runs inside the profiled process. A timer signal interrupts the
program and the handler records the current stack. It reads the Python frame
chain the same way the out-of-process tools do, so Python frames are named
correctly without any interpreter option. This gives vmprof two things the
other tools lack:

* **PyPy and its JIT.** vmprof is the profiler PyPy supports. The handler
  recognises frames of JIT-compiled code, interpreted code and the garbage
  collector and labels them. Together with the :doc:`jitlog <jitlog>` it can
  link a hot function to the trace the JIT made of it. Tachyon and py-spy do
  not support PyPy, and perf cannot name its JIT code.

* **Native and Python frames in one stack, without extra privileges.** On
  Linux and macOS, vmprof uses libunwind to walk the C stack in the signal
  handler and interleaves it with the Python stack. You see which C
  functions an extension spent its time in and which Python code called it.
  py-spy ``--native`` does the same, but needs ptrace rights and does not work
  on macOS. Tachyon shows only a ``<native>`` placeholder. perf has the native
  detail, but on CPython it needs ``-X perf`` or ``-X perf_jit`` to name
  Python frames and does not work on PyPy.

vmprof also supports CPython 3.10 to 3.14, which Tachyon does not. It can
record process memory (RSS) along with each sample. It can be turned on and
off from inside the program with :ref:`its API <api>`, so it can profile one
part of a long-running service.

The cost of running in-process is that vmprof cannot attach to a process
that is already running. The program has to be started with
``python -m vmprof`` or call ``vmprof.enable()``. The signal handler also adds
a small overhead to the program, a few percent at the default 1 kHz rate. If
you are on CPython 3.15 and only care about Python-level time, or need to
inspect a process that is already running, Tachyon or py-spy is the simpler
choice. If you are on PyPy, need the native frames of C extensions together
with the Python code that called them, or cannot get ptrace or perf rights,
vmprof is the right tool.

.. _`cProfile`: https://docs.python.org/3/library/profile.html
.. _`Tachyon`: https://docs.python.org/3/library/profiling.sampling.html
.. _`py-spy`: https://github.com/benfred/py-spy
.. _`perf`: https://docs.python.org/3/howto/perf_profiling.html

How does it work?
=================

As most statistical profilers, the core idea is to have a signal handler which
periodically inspects and dumps the stack of the running program: the most
frequently executed parts of the code will be dumped more often, and the
post-processing and visualization tools have the chance to show the end user
useful info about the behavior of the profiled program. This is the very same
approach used e.g. by `gperftools`_.

However, when profiling an interpreter such as CPython, inspecting the C stack
is not enough, because most of the time will always be spent inside the opcode
dispatching loop of the virtual machine (e.g., ``_PyEval_EvalFrameDefault`` in
case of CPython).  To be able to display useful information, we need to know
which Python-level function correspond to each C-level frame evaluation.

This is done by reading the stack of Python frames instead of C stack.

Additionally, when on top of PyPy the C stack contains also stack frames which
belong to the JITted code: the vmprof signal handler is able to recognize and
extract the relevant info from those as well.

Once we have gathered all the low-level info, we can post-process and
visualize them in various ways: for example, we can decide to filter out the
places where we are inside the ``select()`` syscall, etc.
