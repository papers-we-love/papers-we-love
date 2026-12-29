# Data Replication

* :scroll: [Immutability Changes Everything](http://cidrdb.org/cidr2015/Papers/CIDR15_Paper16.pdf)
    > An overview on the patterns in computing leveraging immutability. 
    Nowadays, keeping immutable copies of data is almost inexpensive. One of the advantages of this fact is that it 
    can alleviate the burden of coordinated accesses to the data in the different layers of the SW/HW stack.
* :scroll: [A comprehensive study of Convergent and Commutative Replicated Data Types](a-comprehensive-study-of-convergent-and-communative-replicated-data-types.pdf)
    > Eventual consistency aims to ensure that replicas of some mutable shared object converge without foreground synchronisation.  We study a principled approach: to base the design of shared data types on some simple formal conditions that are sufficient to guarantee even- tual consistency. We call these types Convergent or Commutative Replicated Data Types (CRDTs).
* [Interleaving anomalies in collaborative text editors](https://martin.kleppmann.com/papers/interleaving-papoc19.pdf) by Martin Kleppmann, Victor B. F. Gomes, Dominic P. Mulligan, and Alastair R. Beresford (2019)
    > Two people insert “Alice” and “Charlie” at the same position. Both replicas converge, yet the letters of the two names are mixed together. This paper shows how to specify and test whether a merge keeps each insertion together.
