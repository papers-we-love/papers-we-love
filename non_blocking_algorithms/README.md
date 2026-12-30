# Non-Blocking Algorithmics

An non-blocking algorithm is an algorithm in which failure or suspension of any thread cannot cause failure or suspension of another thread; for some operations, these algorithms provide a useful alternative to traditional blocking implementations. A non-blocking algorithm is lock-free if there is guaranteed system-wide progress, and wait-free if there is also guaranteed per-thread progress.

## Included Papers

* [:scroll:](a-wait-free-stack.pdf) [A Wait-Free Stack](https://arxiv.org/abs/1510.00116) - Seep Goel, Pooja Aggarwal and Smruti R. Sarangi (2015). Presents a linearizable wait-free stack, which the authors believe is the first for a general-purpose stack. Pop only marks a node, and a separate cleanup operation later removes marked nodes to keep the list bounded.
* [:scroll:](a-wait-free-queue-as-fast-as-fetch-and-add.pdf) [A Wait-free Queue as Fast as Fetch-and-Add](https://chaoran.github.io/assets/pdf/wfq-ppopp16.pdf) - Chaoran Yang and John Mellor-Crummey (2016). Presents a wait-free FIFO queue built on fetch-and-add, with a custom epoch-based scheme for reclaiming memory. Experiments under high contention show it outperforming earlier queue designs that lack a wait-free guarantee.
* [:scroll:](efficient-lock-free-b+trees.pdf) [Efficient Lock-free B+trees](https://backend.orbit.dtu.dk/ws/portalfiles/portal/102419168/abstract_ELB_trees.pdf) - Lars F. Bonnichsen, Sven Karlsson and Christian W. Probst (2014). Introduces ELB-trees, a lock-free dictionary based on B+trees with simple synchronization in the common case. The authors report it running almost 30 times faster than sequential library implementations at 24 threads.
