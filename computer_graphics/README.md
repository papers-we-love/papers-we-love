# Computer Graphics

## Rendering

* [:scroll:](digital_video_stabilization_and_rolling_shutter_correction_using_gyroscopes.pdf) [Digital Video Stabilization and Rolling Shutter Correction using Gyroscopes](http://graphics.stanford.edu/papers/stabilization/karpenko_gyro.pdf) - Alexandre Karpenko, David Jacobs, Jongmin Baek and Marc Levoy (2011). This is a really great paper that is both complex and straightforward. This paper "present[s] a robust, real-time video stabilization and rolling shutter correction technique based on commodity gyroscopes". I think this is a great paper because it makes a clever use of a commodity technology (smartphones' gyroscopes) to make a state-of-the-art improvement to a central component of phones: video cameras by removing the shakes and rolling shutter artifacts of a video in real-time.
* [An Improved Illumination Model for Shaded Display](https://www.cs.drexel.edu/~david/Classes/CS586/Papers/p343-whitted.pdf) - Turner Whitted (1979). Presents a shading model that takes the rest of the scene into account by building a tree of rays for each pixel, which lets it render reflection, refraction and shadows. It extends ray tracing to support this, and notes that the resulting algorithm is very slow and still handles distributed light sources and less glossy surfaces poorly.
* [GigaVoxels: Ray-Guided Streaming for Efficient and Detailed Voxel Rendering](http://maverick.inria.fr/Publications/2009/CNLE09/CNLE09.pdf) - Cyril Crassin, Fabrice Neyret, Sylvain Lefebvre and Elmar Eisemann (2009). Presents a GPU engine that renders very large, detailed voxel volumes fast enough for interactive or real-time use, relying on information gathered while casting rays to decide which data to stream in. The authors argue that this suggests volumes could become an important primitive for real-time graphics, although animating them remains a problem. ([Web page](http://maverick.inria.fr/Publications/2009/CNLE09/), [Project page](https://gigavoxels.inria.fr/), [Video](https://www.youtube.com/watch?v=HScYuRhgEJw))
* [Continuous Shading of Curved Surfaces](https://web.archive.org/web/20201126051151id_/http://page.mi.fu-berlin.de/block/htw-lehre/wise2015_2016/bel_und_rend/skripte/gouraud1971.pdf) - Henri Gouraud (1971). Approximates a curved surface with small flat polygons, which keeps hidden-surface removal simple, and shades them so that the brightness no longer jumps at the edges between polygons. Gouraud explains why the eye exaggerates such jumps, and builds on Watkins' scan-line algorithm so that the method can be implemented in hardware.
* [Illumination for computer generated pictures](http://users.cs.northwestern.edu/~ago820/cs395/Papers/Phong_1975.pdf) - Bui Tuong Phong (1975). Proposes shading polygonal models by interpolating surface normals rather than intensities, so that each point is lit from an approximation of the surface's own orientation. This gives a better sense of curvature and proper specular highlights, at the cost of more interpolation hardware than Gouraud's method.
* [The Rendering Equation](http://www.cs.rpi.edu/~cutler/classes/advancedgraphics/S08/lectures/kajiya.pdf) - James T. Kajiya (1986). Writes down a single integral equation for light scattering between surfaces and treats earlier rendering methods as approximations to its solution. It also gives a Monte Carlo way to solve it, path tracing, which follows one ray at each surface hit instead of a branching tree.
* [Rendering Complex Scenes with Memory-Coherent Ray Tracing](https://pharr.org/matt/assets/coherentrt.pdf) - Matt Pharr, Craig Kolb, Reid Gershbein and Pat Hanrahan (1997). The renderer queues rays by region so it can reuse geometry while it is still in memory. In the lake scene (Figure 8), it reloads geometry less often with a 50 MB cache than a depth-first renderer does with 325 MB.

## Surface reconstruction

* [Poisson Surface Reconstruction](https://hhoppe.com/poissonrecon.pdf) - Michael Kazhdan, Matthew Bolitho and Hugues Hoppe (2006). Reconstructs a surface from points with normals by solving a Poisson equation for the model's indicator function, considering every sample together instead of fitting local pieces and blending them. The authors show that this recovers fine detail from noisy, unevenly sampled real-world scans. ([Code](http://www.cs.jhu.edu/~misha/Code/PoissonRecon/Version5.71/))
* [KinectFusion: Real-time 3D Reconstruction and Interaction Using a Moving Depth Camera](https://www.microsoft.com/en-us/research/wp-content/uploads/2016/02/kinectfusion-uist-comp.pdf) - Shahram Izadi et al. (2011). Introduces a system that builds a detailed 3D model of an indoor scene in real time as someone moves a Kinect around, using only its depth data and a GPU pipeline. It also copes with people moving through the view, which allows multi-touch interaction on arbitrary reconstructed surfaces.

## Object modeling

* [3-Sweep: Extracting Editable Objects from a Single Photo](https://www.cs.tau.ac.il/~dcor/articles/2013/3-Sweep-Extracting-Editable-Objects.pdf) - Tao Chen, Zhe Zhu, Ariel Shamir, Shi-Min Hu and Daniel Cohen-Or (2013). Presents an interactive tool for pulling editable 3D man-made objects out of one photograph: the user traces each part with three strokes while the computer snaps it to the image outline and keeps the parts geometrically consistent. It is limited to objects that break down into simple, mostly unoccluded pieces. ([Video](https://www.youtube.com/watch?v=Oie1ZXWceqM))

## Photo editing

* [Seam Carving for Content-Aware Image Resizing](https://www.merl.com/publications/docs/TR2007-087.pdf) - Shai Avidan and Ariel Shamir (2007). How can you make a photo narrower while keeping people in the frame? The authors use dynamic programming to find a low-energy path of pixels from top to bottom. Removing one such path per step lets the image shrink more in some regions than in others.
* [Deep Photo Style Transfer](https://arxiv.org/pdf/1703.07511.pdf) - Fujun Luan, Sylvain Paris, Eli Shechtman and Kavita Bala (2017). A deep-learning approach to photographic style transfer (that is, taking the style of one photo and automatically applying it to another). The images in this paper are gorgeous. ([Code](https://github.com/luanfujun/deep-photo-styletransfer))

## Lighting

* [Light Propagation Volumes in CryEngine 3](https://www.advances.realtimerendering.com/s2009/Light_Propagation_Volumes.pdf) - Anton Kaplanyan (2009). Presents the technique used in Crytek's CryEngine 3 to compute one bounce of indirect diffuse light at run time by iteratively propagating light through volumes stored as spherical harmonics. The author argues that, needing no precomputation, it has the consistent and scalable cost that games require.

## Bump mapping

* [Interactive Horizon Mapping](https://www.ppsloan.org/publications/bs.pdf) - Peter-Pike J. Sloan and Michael F. Cohen (2000). Adapts horizon mapping, which precomputes how high the horizon rises around each point of a surface, to graphics hardware so that bump-mapped surfaces can shadow themselves at interactive rates. The authors also extend the method to better respect the underlying surface shape, and note that the bumps cannot cast shadows on other objects.

## Interior mapping

* [Interior Mapping: A new technique for rendering realistic buildings](http://www.proun-game.com/Oogst3D/CODING/InteriorMapping/InteriorMapping.pdf) - Joost van Dongen (2008). Introduces a pixel shader that draws the rooms behind a building's windows by intersecting view rays with virtual walls, floors and ceilings, so no interior geometry is modeled or stored. Its cost depends on the pixels on screen rather than the number of rooms, which the author argues suits games set in large cities.

## Procedural modeling

* [Procedural Modeling of Buildings](http://www.peterwonka.net/Publications/pdfs/2006.SG.Mueller.ProceduralModelingOfBuildings.final.pdf) - Pascal Müller, Peter Wonka, Simon Haegler, Andreas Ulmer and Luc Van Gool (2006). Presents CGA shape, a shape grammar whose rules first lay out a rough volumetric model of a building, then structure its façade and add windows, doors and ornaments. A great example of a non-traditional application of grammar-driven generation.
* [Instant Architecture](https://www.cg.tuwien.ac.at/research/publications/2003/Wonka-2003-Ins/Wonka-2003-Ins-Paper.pdf) - Peter Wonka, Michael Wimmer, François Sillion and William Ribarsky (2003). Introduces split grammars, a restricted kind of shape-based design grammar, and pairs them with attribute matching and a control grammar so that buildings in many styles can be derived automatically. Rather than writing a separate grammar for each building, the authors generate varied designs from one large rule database.

## Mesh Editing

* [:scroll:](pushpull++.pdf) [PushPull++](http://peterwonka.net/Publications/pdfs/2014.SG.Lipp.PushPull.pdf) - Markus Lipp, Peter Wonka and Pascal Müller (2014). Of all the ways to manipulate a 3D mesh, the "push/pull" technique popularized by SketchUp is one of the most approachable and fun. PushPull++ is a recent paper that elaborates on the technique, cleaning up a lot of edge cases and unlocking new features, using wonderfully straightforward math. The potential for 3D modeling tools or procedural mesh generation APIs built on these simple ideas is very exciting (quote by Ramsey Nasser).

## Image Processing

* [:scroll:](imaging_vector_fields_using_line_integral_convolution.pdf) [Imaging Vector Fields Using Line Integral Convolution](http://cs.brown.edu/courses/csci2370/2000/1999/cabral.pdf) - Brian Cabral and Leith Leedom (1993). Introduces line integral convolution, which depicts a vector field by smearing an input texture along short streamlines traced from each pixel. Unlike icons or traced particles, it can image dense two- and three-dimensional fields without depending on where samples are placed.

## Shape grammars

* [Shape Grammars and the Generative Specification of Painting and Sculpture](https://web.archive.org/web/20180921053032id_/http://www.shapegrammar.org:80/ifip/SGBestPapers72.pdf) - George Stiny and James Gips (1972). A seminal paper that led to many interesting applications in graphics as well as more broadly in design. ([Supplemental readings for George Stiny's MIT course](https://ocw.mit.edu/courses/4-540-introduction-to-shape-grammars-i-fall-2018/pages/lecture-slides-and-supplemental-readings/))

## Simulating Ocean Water

* [Simulating Ocean Water](https://jtessen.people.clemson.edu/reports/papers_files/coursenotes2004.pdf) - Jerry Tessendorf (1999). Seminal paper on water surface simulation and rendering.

## Matting

* [Blue Screen Matting](https://graphics.stanford.edu/courses/cs148-09-fall/papers/smith-blinn.pdf) - Alvy Ray Smith and James F. Blinn (1996). Proves that pulling a matte from a shot against a single backing color has infinitely many solutions, and identifies assumptions about the foreground that make it solvable. It also presents triangulation matting, which recovers the matte of a still object by shooting it against two different backings.
* [A Bayesian Approach to Digital Matting](https://grail.cs.washington.edu/projects/digital-matting/papers/cvpr2001.pdf) - Yung-Yu Chuang, Brian Curless, David H. Salesin and Richard Szeliski (2001). Casts matting, the extraction of a foreground element and its per-pixel opacity from an image, as Bayesian estimation that solves for foreground color, background color and opacity together. It handles blue-screen, difference and natural-image matting, and the authors report improved results over earlier approaches in cases where those fail.
* [Learning-based Sampling for Natural Image Matting](https://yaksoy.github.io/papers/CVPR19-samplenet.pdf) - Jingwei Tang, Yağız Aksoy, Cengiz Öztireli, Markus Gross and Tunç Ozan Aydın (2019). Splits natural image matting into two steps, with deep networks first estimating the hidden foreground and background colors and then predicting opacity. The authors report that supplying these color estimates substantially improves opacity prediction across different network architectures.
