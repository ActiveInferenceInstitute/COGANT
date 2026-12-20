```{=latex}
\begingroup
\sffamily\raggedright
\noindent\textbf{\textcolor{inkred}{COGANT \quad / \quad 01}}\hfill\textbf{TRANSLATION}\par
\vspace{3mm}\hrule\vspace{11mm}
{\fontsize{27}{31}\selectfont\bfseries How does a program become a model?\par}
\vspace{7mm}
{\large COGANT translates software into a state-space description. Each step changes what a reviewer can infer from the result.\par}
\vfill
\begin{center}
\begin{tikzpicture}[x=1cm,y=1cm,every node/.style={font=\sffamily}]
\node[circle,fill=black,text=white,minimum size=12mm] at (.7,9) {\textbf{01}};
\node[anchor=west] at (1.9,9) {\large\bfseries Read the program};
\node[anchor=west] at (7.2,9.35) {\bfseries Extract symbols and edges};
\node[anchor=west] at (7.2,9-.36) {\small A call site becomes a directed edge.};
\draw[inkred,line width=1.4pt,->] (.7,9-.8) -- (.7,9-2.2);
\node[circle,fill=black,text=white,minimum size=12mm] at (.7,6) {\textbf{02}};
\node[anchor=west] at (1.9,6) {\large\bfseries Assign model roles};
\node[anchor=west] at (7.2,6.35) {\bfseries Apply {{TRANSLATION_RULES}} registered rules};
\node[anchor=west] at (7.2,6-.36) {\small Review the evidence for each mapping.};
\draw[inkred,line width=1.4pt,->] (.7,6-.8) -- (.7,6-2.2);
\node[circle,fill=black,text=white,minimum size=12mm] at (.7,3) {\textbf{03}};
\node[anchor=west] at (1.9,3) {\large\bfseries Build a state space};
\node[anchor=west] at (7.2,3.35) {\bfseries Define variables and actions};
\node[anchor=west] at (7.2,3-.36) {\small Inspect the likelihood and transition axes.};
\draw[inkred,line width=1.4pt,->] (.7,3-.8) -- (.7,3-2.2);
\node[circle,fill=black,text=white,minimum size=12mm] at (.7,0) {\textbf{04}};
\node[anchor=west] at (1.9,0) {\large\bfseries Translate back};
\node[anchor=west] at (7.2,0.35) {\bfseries Compare the two descriptions};
\node[anchor=west] at (7.2,0-.36) {\small Check roles separately from structure.};

\end{tikzpicture}
\end{center}
\vfill
{\Large\bfseries Where the interpretation enters\par}\vspace{4mm}
{\large The calculator yields {{ABLATION_CALCULATOR_BASELINE}} baseline mappings. The Flask application yields {{ABLATION_FLASK_APP_BASELINE}}. Each count measures assignments made by the rules. To evaluate a proposed state or action, follow its mapping back to the source symbol and inspect the supporting edges.\par}
\vfill
\hrule\vspace{4mm}
\textbf{Evidence}\quad Packaged examples and baseline rule mappings
\par
\endgroup
\clearpage
```

```{=latex}
\begingroup
\sffamily\raggedright
\noindent\textbf{\textcolor{inkred}{COGANT \quad / \quad 02}}\hfill\textbf{MATRIX DIAGNOSTICS}\par
\vspace{3mm}\hrule\vspace{11mm}
{\fontsize{27}{31}\selectfont\bfseries Where does the model lose detail?\par}
\vspace{7mm}
{\large Each red bar is a fraction of the available columns or actions for one example. The counts on the right give its numerator and denominator.\par}
\vfill
\begin{center}
\begin{tikzpicture}[x=1cm,y=1cm,every node/.style={font=\sffamily}]
\node[anchor=west] at (0,13.899999999999999) {\large\bfseries Uniform likelihood columns};
\node[anchor=west] at (0,12.8) {Calculator};
\fill[black!9] (4.3,12.8-.19) rectangle (13.1,12.8+.19);
\fill[inkred] (4.3,12.8-.19) rectangle ({4.3+8.8*(({{ABLATION_CALCULATOR_A_COLS_UNIFORM}})/({{ABLATION_CALCULATOR_A_COLS_TOTAL}}))},12.8+.19);
\node[anchor=east] at (16,12.8) {{{ABLATION_CALCULATOR_A_COLS_UNIFORM}} / {{ABLATION_CALCULATOR_A_COLS_TOTAL}}};
\node[anchor=west] at (0,11.84) {Event pipeline};
\fill[black!9] (4.3,11.84-.19) rectangle (13.1,11.84+.19);
\fill[inkred] (4.3,11.84-.19) rectangle ({4.3+8.8*(({{ABLATION_EVENT_PIPELINE_A_COLS_UNIFORM}})/({{ABLATION_EVENT_PIPELINE_A_COLS_TOTAL}}))},11.84+.19);
\node[anchor=east] at (16,11.84) {{{ABLATION_EVENT_PIPELINE_A_COLS_UNIFORM}} / {{ABLATION_EVENT_PIPELINE_A_COLS_TOTAL}}};
\node[anchor=west] at (0,10.88) {Flask mini};
\fill[black!9] (4.3,10.88-.19) rectangle (13.1,10.88+.19);
\fill[inkred] (4.3,10.88-.19) rectangle ({4.3+8.8*(({{ABLATION_FLASK_MINI_A_COLS_UNIFORM}})/({{ABLATION_FLASK_MINI_A_COLS_TOTAL}}))},10.88+.19);
\node[anchor=east] at (16,10.88) {{{ABLATION_FLASK_MINI_A_COLS_UNIFORM}} / {{ABLATION_FLASK_MINI_A_COLS_TOTAL}}};
\node[anchor=west] at (0,9.92) {Flask app};
\fill[black!9] (4.3,9.92-.19) rectangle (13.1,9.92+.19);
\fill[inkred] (4.3,9.92-.19) rectangle ({4.3+8.8*(({{ABLATION_FLASK_APP_A_COLS_UNIFORM}})/({{ABLATION_FLASK_APP_A_COLS_TOTAL}}))},9.92+.19);
\node[anchor=east] at (16,9.92) {{{ABLATION_FLASK_APP_A_COLS_UNIFORM}} / {{ABLATION_FLASK_APP_A_COLS_TOTAL}}};
\node[anchor=west] at (0,8.96) {Requests};
\fill[black!9] (4.3,8.96-.19) rectangle (13.1,8.96+.19);
\fill[inkred] (4.3,8.96-.19) rectangle ({4.3+8.8*(({{ABLATION_REQUESTS_LIB_A_COLS_UNIFORM}})/({{ABLATION_REQUESTS_LIB_A_COLS_TOTAL}}))},8.96+.19);
\node[anchor=east] at (16,8.96) {{{ABLATION_REQUESTS_LIB_A_COLS_UNIFORM}} / {{ABLATION_REQUESTS_LIB_A_COLS_TOTAL}}};
\node[anchor=west] at (0,8.0) {JSON library};
\fill[black!9] (4.3,8.0-.19) rectangle (13.1,8.0+.19);
\fill[inkred] (4.3,8.0-.19) rectangle ({4.3+8.8*(({{ABLATION_JSON_STDLIB_A_COLS_UNIFORM}})/({{ABLATION_JSON_STDLIB_A_COLS_TOTAL}}))},8.0+.19);
\node[anchor=east] at (16,8.0) {{{ABLATION_JSON_STDLIB_A_COLS_UNIFORM}} / {{ABLATION_JSON_STDLIB_A_COLS_TOTAL}}};
\node[anchor=west] at (0,6.3) {\large\bfseries Identity transition slices};
\node[anchor=west] at (0,5.2) {Calculator};
\fill[black!9] (4.3,5.2-.19) rectangle (13.1,5.2+.19);
\fill[inkred] (4.3,5.2-.19) rectangle ({4.3+8.8*(({{ABLATION_CALCULATOR_B_ACTIONS_IDENTITY}})/({{ABLATION_CALCULATOR_B_ACTIONS_TOTAL}}))},5.2+.19);
\node[anchor=east] at (16,5.2) {{{ABLATION_CALCULATOR_B_ACTIONS_IDENTITY}} / {{ABLATION_CALCULATOR_B_ACTIONS_TOTAL}}};
\node[anchor=west] at (0,4.24) {Event pipeline};
\fill[black!9] (4.3,4.24-.19) rectangle (13.1,4.24+.19);
\fill[inkred] (4.3,4.24-.19) rectangle ({4.3+8.8*(({{ABLATION_EVENT_PIPELINE_B_ACTIONS_IDENTITY}})/({{ABLATION_EVENT_PIPELINE_B_ACTIONS_TOTAL}}))},4.24+.19);
\node[anchor=east] at (16,4.24) {{{ABLATION_EVENT_PIPELINE_B_ACTIONS_IDENTITY}} / {{ABLATION_EVENT_PIPELINE_B_ACTIONS_TOTAL}}};
\node[anchor=west] at (0,3.28) {Flask mini};
\fill[black!9] (4.3,3.28-.19) rectangle (13.1,3.28+.19);
\fill[inkred] (4.3,3.28-.19) rectangle ({4.3+8.8*(({{ABLATION_FLASK_MINI_B_ACTIONS_IDENTITY}})/({{ABLATION_FLASK_MINI_B_ACTIONS_TOTAL}}))},3.28+.19);
\node[anchor=east] at (16,3.28) {{{ABLATION_FLASK_MINI_B_ACTIONS_IDENTITY}} / {{ABLATION_FLASK_MINI_B_ACTIONS_TOTAL}}};
\node[anchor=west] at (0,2.32) {Flask app};
\fill[black!9] (4.3,2.32-.19) rectangle (13.1,2.32+.19);
\fill[inkred] (4.3,2.32-.19) rectangle ({4.3+8.8*(({{ABLATION_FLASK_APP_B_ACTIONS_IDENTITY}})/({{ABLATION_FLASK_APP_B_ACTIONS_TOTAL}}))},2.32+.19);
\node[anchor=east] at (16,2.32) {{{ABLATION_FLASK_APP_B_ACTIONS_IDENTITY}} / {{ABLATION_FLASK_APP_B_ACTIONS_TOTAL}}};
\node[anchor=west] at (0,1.36) {Requests};
\fill[black!9] (4.3,1.36-.19) rectangle (13.1,1.36+.19);
\fill[inkred] (4.3,1.36-.19) rectangle ({4.3+8.8*(({{ABLATION_REQUESTS_LIB_B_ACTIONS_IDENTITY}})/({{ABLATION_REQUESTS_LIB_B_ACTIONS_TOTAL}}))},1.36+.19);
\node[anchor=east] at (16,1.36) {{{ABLATION_REQUESTS_LIB_B_ACTIONS_IDENTITY}} / {{ABLATION_REQUESTS_LIB_B_ACTIONS_TOTAL}}};
\node[anchor=west] at (0,0.4) {JSON library};
\fill[black!9] (4.3,0.4-.19) rectangle (13.1,0.4+.19);
\fill[inkred] (4.3,0.4-.19) rectangle ({4.3+8.8*(({{ABLATION_JSON_STDLIB_B_ACTIONS_IDENTITY}})/({{ABLATION_JSON_STDLIB_B_ACTIONS_TOTAL}}))},0.4+.19);
\node[anchor=east] at (16,0.4) {{{ABLATION_JSON_STDLIB_B_ACTIONS_IDENTITY}} / {{ABLATION_JSON_STDLIB_B_ACTIONS_TOTAL}}};

\end{tikzpicture}
\end{center}
\vfill
{\Large\bfseries Read each axis separately\par}\vspace{4mm}
{\large A uniform likelihood column assigns equal probability to every observation in that state. An identity transition leaves every state unchanged for that action. Inspect the edges supporting these entries before attributing the pattern to the behavior of the program.\par}
\vfill
\hrule\vspace{4mm}
\textbf{Evidence}\quad Direct matrix builder for the six packaged examples
\par
\endgroup
\clearpage
```

```{=latex}
\begingroup
\sffamily\raggedright
\noindent\textbf{\textcolor{inkred}{COGANT \quad / \quad 03}}\hfill\textbf{INTERPRETATION}\par
\vspace{3mm}\hrule\vspace{11mm}
{\fontsize{27}{31}\selectfont\bfseries Which properties survive the return trip?\par}
\vspace{7mm}
{\large The first comparison asks whether a reconstructed program retains the original roles. Strict isomorphism requires additional structural agreement. The software checks below use different denominators.\par}
\vfill
\begin{center}
\begin{tikzpicture}[x=1cm,y=1cm,every node/.style={font=\sffamily}]
\node[anchor=west] at (0,9.4) {\large\bfseries Reverse translation};
\node[anchor=west] at (0,8) {Roles preserved};
\fill[black!9] (4.3,8-.19) rectangle (13.1,8+.19);
\fill[inkred] (4.3,8-.19) rectangle ({4.3+8.8*(({{ROLE_PRESERVED_COUNT}})/({{TOTAL_TARGETS}}))},8+.19);
\node[anchor=east] at (16,8) {{{ROLE_PRESERVED_COUNT}} / {{TOTAL_TARGETS}}};
\node[anchor=west] at (0,6.9) {Strict isomorphism};
\fill[black!9] (4.3,6.9-.19) rectangle (13.1,6.9+.19);
\fill[inkred] (4.3,6.9-.19) rectangle ({4.3+8.8*(({{STRICT_ISOMORPHISM_COUNT}})/({{TOTAL_TARGETS}}))},6.9+.19);
\node[anchor=east] at (16,6.9) {{{STRICT_ISOMORPHISM_COUNT}} / {{TOTAL_TARGETS}}};
\draw[black!50] (0,5.65) -- (16,5.65);
\node[anchor=west] at (0,4.4) {\large\bfseries Implementation checks};
\node[anchor=west] at (0,3) {Tests passed};
\fill[black!9] (4.3,3-.19) rectangle (13.1,3+.19);
\fill[inkred] (4.3,3-.19) rectangle ({4.3+8.8*(({{TEST_COUNT_PASSING}})/({{TEST_COUNT_TOTAL}}))},3+.19);
\node[anchor=east] at (16,3) {{{TEST_COUNT_PASSING}} / {{TEST_COUNT_TOTAL}}};
\node[anchor=west] at (0,1.9) {Tests skipped};
\fill[black!9] (4.3,1.9-.19) rectangle (13.1,1.9+.19);
\fill[inkred] (4.3,1.9-.19) rectangle ({4.3+8.8*(({{TEST_COUNT_SKIPPED}})/({{TEST_COUNT_TOTAL}}))},1.9+.19);
\node[anchor=east] at (16,1.9) {{{TEST_COUNT_SKIPPED}} / {{TEST_COUNT_TOTAL}}};
\node[anchor=west] at (0,0.8) {Line coverage};
\fill[black!9] (4.3,0.8-.19) rectangle (13.1,0.8+.19);
\fill[inkred] (4.3,0.8-.19) rectangle ({4.3+8.8*(({{COVERAGE_PCT}})/(100))},0.8+.19);
\node[anchor=east] at (16,0.8) {{{COVERAGE_PCT}} / 100};

\end{tikzpicture}
\end{center}
\vfill
{\Large\bfseries Why both comparisons matter\par}\vspace{4mm}
{\large Across {{TOTAL_TARGETS}} native targets, the mean role preservation score is {{MEAN_ROLE_PRESERVATION_SCORE}}. A preserved role can still belong to a different graph. To assess behavior, run the original and reconstructed programs on matched inputs and compare their outputs. Test coverage does not establish behavioral equivalence.\par}
\vfill
\hrule\vspace{4mm}
\small
```

**Records** `cogant/evaluation/dataset/roundtrip_results.jsonl`

**Check** From `cogant/`, run `uv run python ../tools/check_metrics_fresh.py`.

```{=latex}
\par
\endgroup
\clearpage
```
