# Robotics

* [Adaptive Road Following using Self-Supervised Learning and Reverse Optical Flow](http://www.roboticsproceedings.org/rss01/p36.pdf) - David Lieb, Andrew Lookingbill and Sebastian Thrun (2005). Presents a road-following method that learns what the road looks like from the ground the vehicle is currently on, traced back with reverse optical flow to how that spot appeared in earlier camera frames. It assumes nothing about the road's visual appearance, so it targets ill-structured roads such as desert tracks, where methods relying on lane markings or clear edges would struggle.
* [DP-SLAM: Fast, Robust Simultaneous Localization and Mapping Without Predetermined Landmarks](https://www.ijcai.org/proceedings/2003/0162.pdf) - Austin Eliazar and Ronald Parr (2003). Introduces DP-SLAM, which builds maps from laser range data with a particle filter over both robot poses and candidate maps, using a shared map representation to keep many maps up to date efficiently. Because it needs no predetermined landmarks, it avoids the problem of matching observations to landmarks, and in the authors' experiments it closed loops without a separate loop-closing step.
* [The Dynamic Window Approach to Collision Avoidance](https://www.ri.cmu.edu/pub_files/pub1/fox_dieter_1997_1/fox_dieter_1997_1.pdf) - Dieter Fox, Wolfram Burgard and Sebastian Thrun (1997). Proposes a reactive collision-avoidance method that picks steering commands directly from the velocities a synchro-drive robot can reach in the next short interval and still stop safely from. By accounting for limited velocity and acceleration, it lets a mobile robot move quickly through cluttered, changing indoor environments.
* [Online Trajectory Generation: Basic Concepts for Instantaneous Reactions to Unforeseen Events](http://ieeexplore.ieee.org/xpl/freeabs_all.jsp?arnumber=5350749) - Torsten Kröger and Friedrich M. Wahl (2009). Introduces algorithms that compute a robot's motion trajectory anew in every control cycle, starting from whatever state of motion it is in. This lets a robot with several degrees of freedom switch at any moment between following a trajectory and reacting to sensor events, which the authors argue simplifies sensor integration.
* [Probabilistic Roadmaps for Path Planning in High-Dimensional Configuration Spaces](https://www.cs.cmu.edu/~./motionplanning/papers/sbp_papers/PRM/prmbasic_01.pdf) - Lydia E. Kavraki, Petr Švestka, Jean-Claude Latombe and Mark H. Overmars (1996). Presents a two-phase planner for robots in static workspaces: a learning phase builds a graph of random collision-free configurations joined by a simple local planner, and a query phase searches that graph for a path. The method applies to holonomic robots with many degrees of freedom, and one roadmap can answer many queries quickly.
* [Rapidly-Exploring Random Trees: A New Tool for Path Planning](http://msl.cs.uiuc.edu/~lavalle/papers/Lav98c.pdf) - Steven M. LaValle (1998). Introduces the Rapidly-exploring Random Tree, a randomized data structure that grows toward random samples by applying control inputs to the system. It is designed for path planning with nonholonomic and dynamic constraints, where connecting pairs of configurations, as probabilistic roadmaps require, can be very hard.
* [RGB-D Mapping: Using Depth Cameras for Dense 3D Modeling of Indoor Environments](https://www.cs.princeton.edu/courses/archive/fall14/cos526/papers/henry10.pdf) - Peter Henry, Michael Krainin, Evan Herbst, Xiaofeng Ren and Dieter Fox (2010). Presents RGB-D Mapping, a system that reconstructs indoor spaces in dense 3D using depth cameras, drawing on both colour and shape to align frames and to detect loop closures. The authors argue that such inexpensive cameras could support robust robot mapping and navigation.

Reasoning for the new papers:

The dynamic window approach to collision avoidance is an influential
paper for mobile robots. The method is based on a robot's dynamics
rather than higher-level representations of a robot and/or obstacles in
an environment.

The PRM and RRT algorithms are two seminal papers in robot motion
planning. The problem of motion planning scales exponentially with the
degrees of freedom a robot has and the degrees of freedom the obstacles
in an environment have. Thus, planning with high degrees of freedom leads to many problems
such as incompleteness and extremely slow speed. The PRM method was the first to
propose a sampling-based strategy to deal with motion planning and
created a practical method for offline planning of robot manipulators.
The RRT method modified PRM by using a tree structure rather than a
graph so that non-holonomic and other constraints could be considered
when planning.

The Instantaneous Trajectory Generation method is relatively new, but
very important. It allows for extremely fast trajectory generation for
robots of high degrees of freedom (motion states generated within 1
millisecond). It has been used to implement robot sword fighting and
other activities that require fast reaction-based planning. The author
started a business based simply on the work and has shown the
algorithm's success in many robot applications.
