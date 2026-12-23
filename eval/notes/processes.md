# Operating systems, week 3: processes and scheduling

A process is a program in execution. It has its own address space, open files and at least one thread. Threads of the same process share memory, which makes switching between them cheaper than switching between processes, and also makes it easier for one thread to corrupt the data of another.

The kernel keeps a process control block for every process. It stores the state, the program counter, the registers, the priority and the list of open files. On a context switch the kernel saves the registers of the running process in its control block and loads those of the next one. In the lab we measured 3.4 microseconds per context switch on the course machine.

States: new, ready, running, waiting and terminated. A process moves from running to waiting when it asks for input or output. It moves from running to ready when its time slice ends. It never moves from waiting straight to running: it has to go through ready first.

Scheduling algorithms. First come, first served is simple, but one long job delays every short job behind it, which is called the convoy effect. Shortest job first gives the lowest average waiting time, and its weakness is that nobody knows the length of a job in advance, so it has to be estimated from earlier bursts. Round robin gives every process a time slice in turn. If the slice is too short, most of the time goes to context switches. If it is too long, it behaves like first come, first served. The simulator we use in the course has a default slice of 20 milliseconds.

Priority scheduling can leave a low priority process waiting forever. This is starvation, and the usual cure is aging: the priority of a waiting process goes up as time passes.

For the assignment, implement round robin and compare it with shortest job first using the trace file with 60 jobs. The report is worth 15 percent of the grade.
