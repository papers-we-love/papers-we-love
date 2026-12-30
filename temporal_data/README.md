# Temporal Data

Important papers relating to temporal data

Temporal date models the history of things that change over time.
Often users track two histories at once: the history of the thing out in the world ("application time" or "valid time")
and the history of the database itself ("system time" or "transaction time").
This is called bi-temporal data.

Temporal data differs from time-series data.
Whereas time-series data has one timestamp per record and typically records *events*,
temporal data has two timestamps per record---start and end time---and typically records *versions*.

Some ways to handle temporal data have been standardized in SQL:2011, but much work remains to be done.

The included documents are:

* [Temporal Alignment](https://doi.org/10.5167/uzh-62963) - Anton Dignös, Michael H. Böhlen and Johann Gamper (2012). Defines two primitives, the temporal splitter and temporal aligner, and rules that use them to reduce temporal algebra operators on interval-timestamped data to ordinary nontemporal ones while satisfying all three properties of the sequenced semantics. The authors build this into the PostgreSQL kernel, covering outer joins, antijoins and aggregations, and report that it is effective and scalable. ([PDF](https://web.archive.org/web/20231122005237id_/https://www.zora.uzh.ch/id/eprint/62963/1/p433-dignos.pdf))
