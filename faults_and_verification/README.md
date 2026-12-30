# Program Faults and Verification

## Program Verification

* [Coq: The world’s best macro assembler?](https://www.microsoft.com/en-us/research/wp-content/uploads/2016/12/coqasm.pdf) - Andrew Kennedy, Nick Benton, Jonas B. Jensen and Pierre-Evariste Dagand (2013). Models a subset of the x86 instruction set in Coq and uses the proof assistant itself as an assembler: programs are written in familiar assembly syntax, ordinary Coq definitions act as macros, and Coq computes the resulting bytes. The assembler is proved correct, so the generated code can be connected to separation-logic proofs about programs.
* [:scroll:](epitaxis-a-system-for-syntactic-and-semantic-software-queries.pdf) [EPITAXIS: A System for Syntactic and Semantic Software Queries using Deductive Retrieval and Symbolic Execution](https://web.archive.org/web/20200920211045id_/http://files.meetup.com/18381002/EPITAXIS%20ASystemForSyntacticAndSemanticSoftwareQueriesUsingDeduc.pdf) - James Benvenuto (2010). A PhD dissertation on a tool that lets programmers query source code for syntactic patterns and for behaviour found by symbolic execution, all through one Prolog-like search language. It aims to help maintainers cope with programs too large to hold in mind, and demonstrates a prototype for C.

## Fault Protection

* [GN&C Fault Protection Fundamentals](https://dataverse.jpl.nasa.gov/api/access/datafile/3548) - Robert D. Rasmussen (2008). As software becomes more and more integrated in our daily lives, we need, more than ever, for the software we write to work reliably in a wide range of conditions--even, and especially, in unexpected conditions. This paper, written by Robert Rasmussen from the Jet Propulsion Laboratory in 2008, documents and explains some fundamental principles about designing fault tolerant systems as learned through the hard-won experience of designing Guidance, Navigation, and Control (GN&C) systems for spacecraft. This paper is rich in principles, examples, and advice, and has a lot to offer to our industry generally--even for those of us who don't actively work on software for spaceships.

## Related

* [Fault detection](https://en.wikipedia.org/wiki/Fault_detection_and_isolation) - Fault detection, and program validation, and formal validation are highly interrelated topics. Each deals with proving or disproving the correctness of systems as intended, and the classification of incorrect behavior. ([Program validation](https://en.wikipedia.org/wiki/Software_verification_and_validation), [Formal validation](https://en.wikipedia.org/wiki/Formal_verification))
