# Clojure

This is a cross-listing of papers related to Clojure, its core, contrib and popular libraries. Papers noted at Clojure talks, meetups, and conferences can be found here as well.

## Data Structures

* [RRB-Trees: Efficient Immutable Vectors](http://infoscience.epfl.ch/record/169879/files/RMTrees.pdf) - Phil Bagwell and Tiark Rompf (2011). Bagwell and Rompf relax the fixed branching factor of the wide trees behind immutable vectors in Clojure and Scala, so that vectors can be joined and split in logarithmic time. This matters for parallel processing, where partial results must be reassembled without copying them element by element. The basis of core.rrb-vector.

## Pattern Matching

* [Compiling Pattern Matching to good Decision Trees](http://moscova.inria.fr/~maranget/papers/ml05e-maranget.pdf) - Luc Maranget (2008). Paper addresses the issue of compiling ML pattern matching to efficient decision trees. The basis of core.match.

## Type Theory

* [:scroll:](a-practical-optional-type-system-for-clojure.pdf) [A Practical Optional Type System for Clojure](https://github.com/frenchy64/papers/tree/master/dissertation) - Ambrose Bonnaire-Sergeant (2012). Builds Typed Clojure, a prototype optional type checker for Clojure on the JVM that reuses many design choices from Typed Racket. After converting most of a widely used monad library and checking code that calls Java, it concludes that such a type system is practical and useful, although some Clojure idioms still cannot be checked.
* [Practical Optional Types for Clojure](https://frenchy64.github.io/papers/esop16-short.pdf) - Ambrose Bonnaire-Sergeant, Rowan Davies and Sam Tobin-Hochstadt (2016). Presents Typed Clojure, an optional type system for Clojure, with type system features for Java interoperability, heterogeneous maps and multimethods. It gives a formal model with a soundness proof and reports on experience using the system.

## Clojure/West 2014

### Applicative Functional Programming

* [Backtracking Iterators](https://usr.lmf.cnrs.fr/~jcf/publis/enum2.pdf) - Jean-Christophe Filliâtre (2006). Studies iterators built from immutable cursors in ML, which can be stopped at any point and resumed from an earlier position, a property useful in backtracking algorithms. It works through several binary tree traversals and relates them to Huet's Zipper.
* [Breadth-First Numbering: Lessons from a Small Exercise in Algorithm Design](http://www.cs.tufts.edu/~nr/cs257/archive/chris-okasaki/breadth-first.pdf) - Chris Okasaki (2000). Uses the problem of relabelling a binary tree's nodes in level order to expose a habit common among functional programmers: reaching for list-based, level-by-level designs. It gives a simple queue-based solution and suggests that thinking in abstract data types helps find such algorithms.

### Testing

* [QuickCheck: A Lightweight Tool for Random Testing of Haskell Programs](http://www.cs.tufts.edu/~nr/cs257/archive/john-hughes/quick.pdf) - Koen Claessen and John Hughes (2000). Introduces QuickCheck, a tool that tests Haskell programs against properties written as Haskell functions, using random and user-defined test data generators. Case studies show its use and some pitfalls to avoid.
* [QuickCheck Testing for Fun and Profit](https://web.archive.org/web/20230912215719id_/http://people.inf.elte.hu/center/fulltext.pdf) - John Hughes (2007). Hughes describes uses of QuickCheck since its creation, including testing Erlang software, and how failing test cases are shrunk to smaller ones. It also reflects on commercialising the tool and helping developers adopt it.

## Related

* [Testing the Hard Stuff and Staying Sane](https://www.youtube.com/watch?v=zi0rHwfiX1Q&list=PLZdCLR02grLp__wRg5OTavVj4wefg69hM) - John Hughes's talk explaining property-based testing with QuickCheck.
