# Virtual Machines

* [One VM to Rule Them All](http://lafo.ssw.uni-linz.ac.at/papers/2013_Onward_OneVMToRuleThemAll.pdf) - Thomas Würthinger et al. (2013). This is an exciting VM implementation that incorporates AST node rewriting and an optimizing compiler. It enables the implementation of, and excellent performance for, a wide range of languages.
* [A Comparison of Software and Hardware Techniques for x86 Virtualization](https://pdos.csail.mit.edu/6.1810/2019/readings/adams06vmware.pdf) - Keith Adams and Ole Agesen (2006). Virtualization theory background.

## System Virtualization

* [Xen and the Art of Virtualization](http://www.cl.cam.ac.uk/research/srg/netos/papers/2003-xensosp.pdf) - Paul Barham et al. (2003). Presents Xen, an x86 virtual machine monitor that lets multiple commodity operating systems share hardware safely by offering an idealized virtual machine to which they are ported with little effort. The authors report overheads of at most a few percent and a design targeted at up to 100 virtual machines on one server.
* [:scroll:](kvm-linux-virtual-machines-monitor.pdf) [kvm: the Linux Virtual Machine Monitor](https://www.kernel.org/doc/ols/2007/ols2007v1-pages-225-230.pdf) - Avi Kivity, Yaniv Kamay, Dor Laor, Uri Lublin and Anthony Liguori (2007). Introduces kvm, a Linux subsystem that turns the kernel into a virtual machine monitor by using the hardware virtualization support in x86 processors. Virtual machines are created through a device node, /dev/kvm, and run as ordinary Linux processes.

### Live migration of Virtual Machines

* [:scroll:](live-migration-of-virtual-machines.pdf) [Live Migration of Virtual Machines](https://www.usenix.org/legacy/event/nsdi05/tech/full_papers/clark/clark.pdf) - Christopher Clark et al. (2005). Describes how Xen moves a running virtual machine from one physical host to another by copying its memory in repeated rounds while it keeps running, then pausing it briefly to send what is left. The authors report downtimes as low as 60 ms for an interactive game server.
