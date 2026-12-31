# Third-party notices

## Kvasir-SEG endoscopy assets

`segreport` source code is licensed under MIT (see [`LICENSE`](LICENSE)). The 35 overlay PNGs and three HTML reports with embedded overlays under `examples/kvasir_seg/results/`, plus `docs/screenshots/kvasir_compare.png`, derive from real endoscopy frames in the public [Kvasir-SEG dataset](https://datasets.simula.no/kvasir-seg/). These assets are excluded from this repository's MIT license and remain subject to the original dataset terms. They are provided for **non-commercial research and educational purposes only** and must not be used for clinical diagnosis. Reuse allowed by the dataset terms must retain the Jha et al. (2020) citation and Simula attribution. Public availability and citation alone do not grant redistribution rights.

Rights holders may [open an issue](https://github.com/Archon033/segreport/issues/new) to request removal; the maintainers will promptly take down the affected displays and replace them with synthetic examples.

Official dataset source: [Kvasir-SEG at Simula Research Laboratory](https://datasets.simula.no/kvasir-seg/) (dataset credit: Simula Research Laboratory / Vestre Viken Health Trust). See “Terms of use” on that page. The original terms require prior written permission for commercial use. This notice is not a license or a claim of separate written permission to redistribute the derived images. Contact the dataset provider if your intended reuse or redistribution is not clearly covered.

- [`examples/kvasir_seg/results/`](examples/kvasir_seg/results/): 9 report A, 8 report B and 18 comparison overlay PNGs. The three reports are `report_a/report.html`, `report_b/report.html` and `compare/compare.html`; all embed real-frame overlays.
- [`docs/screenshots/kvasir_compare.png`](docs/screenshots/kvasir_compare.png): case-study screenshot containing a display derived from real endoscopy imagery.

See the [file-by-file inventory](examples/kvasir_seg/IMAGE_INVENTORY.md). The raw Kvasir-SEG dataset is not included.

## Kvasir-SEG citation

Debesh Jha, Pia H. Smedsrud, Michael A. Riegler, Pål Halvorsen, Thomas de Lange, Dag Johansen, and Håvard D. Johansen. “Kvasir-SEG: A Segmented Polyp Dataset.” In *MultiMedia Modeling (MMM 2020)*, Lecture Notes in Computer Science 11962, pp. 451–462. Springer, Cham, 2020. [DOI: 10.1007/978-3-030-37734-2_37](https://doi.org/10.1007/978-3-030-37734-2_37).

```bibtex
@inproceedings{jha2020kvasir,
  author    = {Jha, Debesh and Smedsrud, Pia H. and Riegler, Michael A. and
               Halvorsen, P{\aa}l and de Lange, Thomas and Johansen, Dag and
               Johansen, H{\aa}vard D.},
  title     = {{Kvasir-SEG}: A Segmented Polyp Dataset},
  booktitle = {MultiMedia Modeling},
  series    = {Lecture Notes in Computer Science},
  volume    = {11962},
  pages     = {451--462},
  publisher = {Springer},
  address   = {Cham},
  year      = {2020},
  doi       = {10.1007/978-3-030-37734-2_37}
}
```
