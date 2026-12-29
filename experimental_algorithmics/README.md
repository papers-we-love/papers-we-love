# Experimental Algorithmics

Experimental algorithmics (sometimes also called empirical algorithmics) is the area within computer science that uses empirical methods to study the behaviour of algorithms.
It can be used in the analysis of algorithms [(Wikipedia)](http://en.wikipedia.org/wiki/Empirical_algorithmics).

## Included Papers

* :scroll: [A Theoretician's Guide to the Experimental Analysis of Algorithms](a-theoreticians-guide-to-the-experimental-analysis-of-algorithms.pdf) (David S. Johnson): An exceptionally well-written guide to correctly evaluating algorithms by experimental analysis. The techniques described in this paper do not only apply to theoreticians although the title might lead one to believe so. The examples used in this paper and specifically the method of listing straight-forward principles illustrated by pit-falls and pet peeves make for an excellent must-read for everyone intending to publish experimental algorithm results.

* [STABILIZER: Statistically Sound Performance Evaluation](https://raw.githubusercontent.com/emeryberger/publications/master/Stabilizer-asplos13.pdf) (Charlie Curtsinger and Emery D. Berger, 2013) - How much of a measured speedup comes from a lucky memory layout? Stabilizer repeatedly randomizes the placement of functions, stack frames, and heap objects as the program runs. The authors use it to test whether LLVM’s optimizations help across different layouts.
