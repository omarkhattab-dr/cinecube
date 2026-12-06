# Method specification

This document specifies the measurement implemented in `cinecube`: the reference render, the operators, the model reader, the scores, the controls, the bands and the limits. The constants listed here are fixed for all objects. Section 3 of the report gives the same definitions with their motivation.

## 1. Notation

A cube is a brightness temperature field $T(x, y, v_k)$ in kelvin on $N_x \times N_y$ sky pixels and $N_v$ velocity channels of width $\Delta v$ (km/s). $T^{+} = \max(T, 0)$, $b$ is the full width at half maximum of the telescope beam in pixels, and $\sigma$ is the noise per channel. A frame $F$ is the 8-bit color image shown to the viewer, and $\Delta E_{00}$ is the CIEDE2000 color difference (Sharma et al. 2005).

## 2. Reference render

The reference is an emission-only volume rendering in orthographic projection along the velocity axis:

```math
I_0(x, y) = \sum_{k=1}^{N_v} T(x, y, v_k)\,\Delta v = M_0(x, y)
```

The right-hand side is the moment 0 map. The equality is checked on every cube against the moment 0 map of the `spectral-cube` package (`tests/test_equivalence.py`, and the `equivalence_max_abs_diff` field of every scorecard).

**Noise.** $\sigma$ is the standard deviation of the first three and the last three channels, which are free of line emission.

**Mask.** The noise of the summed map and the mask of significant emission follow Teague (2019):

```math
\sigma_M = \sigma\,\Delta v\,\sqrt{N_v}, \qquad \Omega = \{(x, y) : M_0 \gt 3\,\sigma_M\}
```

**Display.** An image $I$ becomes a frame through $F = Q_8(c(D(I)))$ with $D(I) = \mathrm{clip}(I / s, 0, 1)$, where $s$ is the 99.8th percentile of $I$, $c$ is the colormap and $Q_8$ rounds each color channel to 8 bits. The reference frame uses a linear gray ramp.

## 3. Operators

Each operator is applied alone to the reference at every setting of a fixed grid (`sweeps/v2.yaml`), which gives 97 frames per cube and 98 with the reference. The stage indicates where the operator acts: on the volume before projection (V), on the summed map (M), or on the displayed image before quantization (I). Defaults are in bold.

| Family | Operator | Stage | Definition | Settings |
| --- | --- | --- | --- | --- |
| Transfer | Clip at zero | V | T &rarr; T<sup>+</sup> | none |
| | Log stretch | V | T &rarr; log<sub>10</sub>(1 + T<sup>+</sup>/&sigma;) | none |
| | Asinh stretch | V | T &rarr; asinh(T<sup>+</sup>/&sigma;) | none |
| | Noise threshold | V | T &rarr; T where T &gt; k&sigma;, 0 elsewhere | k: 1, 2, **3**, 5 |
| Compositing | Absorption | V | emission and absorption along the velocity axis (below) | &tau;: 0.1, 0.25, **0.35**, 0.5, 1, 1.5, 2 |
| | Maximum intensity | V | I = max<sub>k</sub> T(x, y, v<sub>k</sub>) | none |
| Color | Colormap | I | gray ramp replaced by another colormap | **inferno**, viridis, gray, jet |
| | Teal-orange grade | I | F &rarr; (1 &minus; q) F + q g(L) | q: 0.2, 0.4, **0.6**, 0.8, 1 |
| | Non-monotone grade | I | F &rarr; (1 &minus; q) F + q (1 &minus; abs(2L &minus; 1)) | q: 0.25, 0.5, **0.75**, 1 |
| Camera | Orbit | V | rotation about the vertical sky axis (below) | &phi;: 0, 2, 4, 6, 8, 10, 15, 20, **30**, 45, 60, 90 degrees; a: **1**, 2, 3 |
| Focus | Depth of field | V | channel k blurred by a Gaussian of width w abs(k &minus; k<sub>0</sub>) / k<sub>0</sub> | w: 0.5, 1, 2, **3**, 4, 6, 8 |
| Lighting | Lambert shading | V | T &rarr; T (1 &minus; q + q &lambda;), &lambda; = max(n &middot; l, 0) | q: 0.2, 0.35, 0.6, **0.7** |
| Post | Bloom | I | F &rarr; F + g G<sub>7</sub> &lowast; max(F &minus; 0.35, 0) | g: 0.5, 1, **1.6**, 2.5, 4 |
| | Vignette | I | F &rarr; F (1 &minus; q r<sup>2</sup>) | q: 0.25, **0.5**, 0.75, 1 |
| | Film grain | I | F &rarr; F + N(0, q<sup>2</sup>) | q: 0.01, **0.03**, 0.06, 0.1 |
| Resampling | Spectral binning | V | mean of n adjacent channels | n: **2**, 4, 8 |
| | Sky resampling | M | reference reduced n times, then restored | n: **2**, 4, 8; **nearest**, bilinear |

L is the mean of the color channels, g(L) a tint from teal in shadows to orange in highlights, G<sub>w</sub> a Gaussian of standard deviation w pixels, k<sub>0</sub> the central channel, n the unit gradient of the smoothed cube, l a fixed light direction in the sky plane, and r the distance from the image center in units of the half width.

**Absorption.** With the channels ordered front to back,

```math
I_\tau(x, y) = \sum_{k=1}^{N_v} T_k\,\Delta v \prod_{j \lt k} \exp\left(-\kappa\,T^{+}_j\,\Delta v\right), \qquad \kappa = \frac{\tau}{T_{\max}\,\Delta v}
```

where $T_{\max}$ is the maximum of the cube. The setting $\tau$ is the optical depth of one channel at the peak brightness of the cube. The emission term keeps the signed $T_k$, so that $\tau = 0$ returns the reference; the opacity uses $T^{+}$ because an optical depth cannot be negative.

**Orbit.** A cube has no depth axis, and the scale between velocity and depth is arbitrary. The depth coordinate is $z = a k$ in pixels, with $a$ the velocity stretch. The cube is resampled linearly on $z$, rotated by $\phi$ about the vertical sky axis through its center, and summed along the new line of sight:

```math
I_{\phi, a}(x, y) = \frac{\Delta v}{a} \sum_{z} \left(\tilde{T}_a \circ R_\phi\right)(x, y, z)
```

An orbit frame is scored against the face-on map $M_0$. It is also scored against the reference rendered from the same viewpoint, which separates the cost of the viewpoint from the cost of any other operator; this second score is stored with each frame.

## 4. Model reader

The reader models a viewer who matches the color of a pixel to the legend and is limited only by color discrimination. It follows the reconstruction approach of Bujack et al. (2026).

1. The colormap is sampled at 1024 points and its arc length is measured in $\Delta E_{00}$: 75 for linear gray, 121 for viridis, 152 for inferno and 234 for jet.
2. The arc is divided into bins of $\delta = 2.9\ \Delta E_{00}$, about one just-noticeable difference. This gives 26 readable levels for gray, 42 for viridis, 53 for inferno and 81 for jet.
3. Each pixel of the 8-bit frame is assigned to the bin whose center color is nearest in $\Delta E_{00}$. The position of that bin center on the ramp is the value read back, and multiplying by the display scale $s$ returns it to K km/s.

The reader knows the colormap of the legend but not what was applied after it, so a graded or grainy frame is read through the original legend. The implementation also provides an informed mode, in which the legend passes through the same pointwise grade as the frame; it is an upper bound and is not used for the verdicts.

Because the reader conveys a finite number of levels, the reference frame itself is not read back perfectly. This loss is the reference control of Section 6.

## 5. Scores

Three scores compare the map read back, $\hat{M}$, with the data.

| Score | Definition |
| --- | --- |
| Data recovered $\rho$ | Spearman rank correlation between $\hat{M}$ and $M_0$ over the pixels of $\Omega$ |
| Structure kept $S$ | SSIM between the display-normalized $M_0$ and $\hat{M}$, with a Gaussian window of 11 pixels and standard deviation 1.5 and the constants $K_1 = 0.01$, $K_2 = 0.03$ of Wang et al. (2004) |
| Flux visible $V$ | Share of the flux of $M_0$ inside $\Omega$ that lies in pixels whose displayed color differs from the zero color of the legend by at least $2.3\ \Delta E_{00}$ |

Data recovered is the headline score and the only one used for the verdicts. As a rank statistic it is invariant to monotone transfer functions, except where two values fall into one color bin; it measures whether a viewer can still order the pixels by value. The scorecards also store the Pearson correlation, the root-mean-square error, the same scores over all pixels, and the SSIM at half resolution.

## 6. Controls

Five control frames pass through the same reader as every other frame.

| Control | Frame | Purpose |
| --- | --- | --- |
| Reference | the reference frame | cost of reading a finite number of levels; defines $\rho_{\mathrm{ref}}$ |
| Blur | the reference convolved with a Gaussian of FWHM $2b$ | loss of observing with a beam twice as large, which astronomers accept when they convolve data to a common resolution; defines $\rho_{\mathrm{blur}}$ |
| Noise | a frame of noise only | floor of the score |
| Shuffled | the reference with its pixels permuted | floor of the structure score |
| Wrong ramp | the reference displayed with a gamma of 0.5 and read with the linear legend | cost of an unknown monotone legend |

## 7. Bands and limits

For each object, the two controls divide the range of $\rho$ into three bands:

| Band | Condition |
| --- | --- |
| Preserving | $\rho \ge \rho_{\mathrm{ref}}$ |
| Conditional | $\rho_{\mathrm{blur}} \le \rho \lt \rho_{\mathrm{ref}}$ |
| Distorting | $\rho \lt \rho_{\mathrm{blur}}$ |

The bands are relative to the object; no threshold is shared between cubes, and the rule has no tolerance. Bands are defined only when $\rho_{\mathrm{ref}} - \rho_{\mathrm{blur}} \ge 0.005$. Objects that fail this condition are counted and excluded from every statistic that requires a band.

For an operator with an ordered setting $p_1 \lt \dots \lt p_n$, the limit $p^{\star}$ is the largest setting up to which the frame stays out of the distorting band. A dip below the blur control ends the search, even if a larger setting scores higher.

## 8. Output per frame

Every frame is stored with a JSON record of the operator, its settings, the reader configuration, the scores, a hash of the cube and the package version. The scorecard of an object (`scorecard.json`) collects these records with the controls and the band lines, and the tables and figures are computed from the scorecards alone.

## 9. Constants

| Constant | Value | Source |
| --- | --- | --- |
| Reader bin $\delta$ | $2.9\ \Delta E_{00}$ | Bujack et al. (2026) |
| Visibility threshold | $2.3\ \Delta E_{00}$ | Bujack et al. (2018) |
| Mask level | $3\sigma_M$ | Teague (2019) |
| Display scale | 99.8th percentile | this work |
| Blur control | Gaussian of FWHM $2b$ | this work |
| Minimum band width | 0.005 | this work |
| SSIM window | Gaussian, 11 pixels, standard deviation 1.5 | Wang et al. (2004) |

The sensitivity of the verdicts to the blur width, the bin size and the choice of score is reported in Section 4.5 of the report and can be recomputed with `make sensitivity`.

## References

- Bujack, R., Turton, T. L., Samsel, F., Ware, C., Rogers, D. H., Ahrens, J. (2018). The good, the bad, and the ugly: A theoretical framework for the assessment of continuous colormaps. IEEE TVCG 24(1), 923.
- Bujack, R., Lo, L.-T., Stam, E., Biswas, A., Rogers, D. (2026). The truth, the whole truth, and nothing but the truth: Automatic visualization evaluation from reconstruction quality. arXiv:2603.16873.
- Sharma, G., Wu, W., Dalal, E. N. (2005). The CIEDE2000 color-difference formula: Implementation notes, supplementary test data, and mathematical observations. Color Research and Application 30(1), 21.
- Teague, R. (2019). Statistical uncertainties in moment maps of line emission. Research Notes of the AAS 3(5), 74.
- Wang, Z., Bovik, A. C., Sheikh, H. R., Simoncelli, E. P. (2004). Image quality assessment: From error visibility to structural similarity. IEEE Transactions on Image Processing 13(4), 600.
