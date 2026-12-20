# LaTeX Preamble

This file contains LaTeX packages and commands that are automatically injected into the document compilation process when this manuscript is rendered through the template rendering pipeline.

> **Infrastructure note**: Parsed by `infrastructure/rendering/latex_utils.py` and combined with configuration from `infrastructure/rendering/pdf_renderer.py` before Pandoc runs.

```latex
% Core mathematics
\usepackage{amsmath}
\usepackage{amssymb}
\usepackage{amsfonts}
\usepackage{amsthm}

% Document layout
\usepackage{geometry}
\usepackage{float}
\usepackage{graphicx}

% Tables
\usepackage{booktabs}
\usepackage{longtable}
\usepackage{array}

% Algorithm typesetting
\usepackage[ruled,vlined,linesnumbered]{algorithm2e}

% Code listings
\usepackage{listings}
% Wrap both plain verbatim blocks and Pandoc syntax-highlighted listings.
\usepackage{fvextra}
\fvset{breaklines=true,breakanywhere=true,fontsize=\small}
\RecustomVerbatimEnvironment{verbatim}{Verbatim}{breaklines=true,breakanywhere=true}
\setlength{\emergencystretch}{3em}

% Typography and formatting
\usepackage{microtype}
\usepackage{xcolor}
\usepackage{tikz}
\definecolor{inkred}{HTML}{A2201A}
\usepackage[binary-units]{siunitx}

% Cross-references and citations
% Use dark red for links against white paper.
\usepackage{hyperref}
\hypersetup{
    colorlinks=true,
    linkcolor=inkred,
    citecolor=inkred,
    filecolor=inkred,
    urlcolor=inkred,
    menucolor=inkred,
    runcolor=inkred,
    anchorcolor=inkred
}
\usepackage[capitalise,noabbrev]{cleveref}
\usepackage{natbib}
```
