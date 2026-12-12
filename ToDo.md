## To-Do: Need to wrap up today!

### 1. API Setup & Model Decisions
- Add credits to API key:
  - [x] Google (AI Studio billing, if using Gemini Image / Nano Banana)
  - [x] fal.ai (for cloud Wan 2.2 / Kling V2V and LTX-2.5 Multi-Keyframe I2V)
- [x] Decide Mode B image model: switched default to Nano Banana 2 Lite (`gemini-3.1-flash-lite-image`, ~\$0.03/img, 6.55s live verified) and set 480p budget defaults across video generations
- [x] Run quick live smoke test on all 4 cloud slots once credits are added (all 4 passed; live cloud latencies added to Table 2 & Appendix Table A1)

### 2. Quick Report Metadata (No study data needed)
- [x] Fill affiliation, contact emails, and GitHub repo URL in `report/main.tex` (line 23)
- [x] Replace repo URL placeholder in `report/sec/1_intro.tex` (line 24)
- [x] Fill **Author Contributions** for Debjyoti Mondal, Jaehyuk Kim, Jungwoo Park, and Junhyeong Park in `report/sec/6_discussion.tex` (line 27) *(required by Slide 35)*
- [ ] Mention Student IDs on report.

### 3. User Study Execution & Data Export
- [ ] Run within-subject counterbalanced A/B sessions (`N = 8–12`, AB vs. BA order across T1a & T1b, plus T2 creative explainer)
- [ ] Run Mode B exploratory pilot (`B1`, `n = 4–6`)
- [ ] Conduct short post-session debrief interviews (5 questions from Appendix C)
- [ ] Export Study Mode `Trials CSV` and `Events CSV`, plus participant clip/frame exports for case studies
- [ ] Decide on blinded video-quality ratings (either run them or remove that optional TODO note in `report/sec/5_evaluation.tex`, line 21)

### 4. Report Quantitative Results & Figures
- [ ] Run `report/scripts/analyze_study.py --csv <exported_trials.csv>` to generate real **`report/figs/fig4_study_results.pdf`** and paired statistics
- [ ] Fill **Table 3** (`report/sec/4_system.tex`, lines 65–89): exact `N`, Baseline vs. Ours `M (SD)`, test stat (`t`/`W`), `p`-value, and Cohen's `d_z`
- [ ] Fill §5.1 participant counts & demographics (`report/sec/5_evaluation.tex`, line 8)
- [ ] Write §5.2 Quantitative Results for **RQ1**, **RQ2**, and **RQ3 + T2/B1** and update Fig. 4 caption (`report/sec/5_evaluation.tex`, lines 31–42)
- [ ] Fill **Appendix Table A2** (per-participant summary) and **Appendix Table A3** (NASA-TLX & CSI subscales) in `report/sec/X_appendix.tex` (lines 107–133)

### 5. Report Qualitative Findings & Case Studies
- [ ] Replace placeholder **`report/figs/fig5_case_studies.pdf`** with real participant outputs (T1 drift vs. recovery, T2 explainer, B1 Mode B + LTX-2.5 I2V) and update caption (`report/sec/5_evaluation.tex`, line 52)
- [ ] Write §5.3 Qualitative Findings Themes 1–3 with participant quotes (`report/sec/5_evaluation.tex`, lines 57, 60, 63)

### 6. Final Polish, Citations & Deliverables
- [ ] Update **Abstract** (`report/sec/0_abstract.tex`) with exact `N`, `n`, and headline empirical results
- [ ] Update **§6.2 Limitations** (`N`) and **§7 Conclusion** closing takeaway (`report/sec/6_discussion.tex`, lines 19, 24)
- [ ] Verify citations in `report/main.bib`: I will do this manually
- [ ] Confirm zero `TODO`/`TBD` markers remain, recompile `report/main.pdf`, and verify **≤ 6 pages** before References with 0 errors / 0 overfull boxes
- [ ] Final companion deliverables (Slide 37): push clean GitHub repo, record **30 s–2 min Video Figure**, and prepare 10-min demo slides
