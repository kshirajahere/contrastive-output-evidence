# IEEE conference manuscript

The manuscript uses IEEEtran conference mode, US Letter paper, the IEEE two-column layout, and numbered IEEE references. The main file reads the abstract, IEEE keywords, and sections from `body.tex` and bibliographic records from `references.bib`. The author block is blank pending author and affiliation details. [IEEE conference author templates](https://conferences.ieeeauthorcenter.ieee.org/write-your-paper/authoring-tools-and-templates/) · [IEEEtran class and documentation](https://ctan.org/pkg/ieeetran)

From this directory, build with TeX Live or Tectonic. IEEEtran and its bibliography style are provided by the TeX installation or Tectonic bundle.

```text
latexmk -pdf main.tex
tectonic main.tex
```
