# Operating systems, week 5: virtual memory

Virtual memory gives each process the illusion of a private, contiguous memory. Addresses are divided into pages, and physical memory into frames of the same size. The page table of the process translates one into the other.

The translation lookaside buffer, or TLB, caches recent translations. On a hit there is no need to read the page table. With the numbers of the class example, a hit rate of 98 percent, 100 ns per memory access and a TLB lookup of 1 ns, the average access takes 103 ns.

A page fault happens when the page is not in memory. The kernel finds a free frame, or evicts a page to make room, reads the page from disk, updates the table and restarts the instruction. If the evicted page was modified, marked by the dirty bit, it has to be written to disk first, which doubles the cost.

Replacement policies. FIFO evicts the oldest page and can suffer Belady's anomaly: adding frames may increase the number of faults. The optimal policy evicts the page that will be used furthest in the future. It cannot be built, because it needs to know the future, and serves as a reference to compare the others. LRU evicts the page that has gone unused the longest. Real systems approximate it with the clock algorithm, which needs only one reference bit per page.

Thrashing appears when the processes together need more frames than there are. The system spends its time moving pages and the processor sits idle. The working set model avoids it: a process runs only if the pages it has used recently fit in memory. In the lab machine thrashing started with 11 processes.

Segmentation divides memory by meaning, such as code, stack and heap. Segments have different sizes, so free memory ends up in scattered holes. That is external fragmentation. Paging has internal fragmentation instead, because the last page of a process is rarely full.
