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
- [x] Mention Student IDs on report (`report/main.tex`: Debjyoti 20264763, Jaehyuk 20264253, Jungwoo 20264343, Junhyeong 20264355)

### 3. User Study Execution & Data Export
- [x] Run within-subject counterbalanced A/B pilot sessions (`N = 3` male novices, 0 animation experience, 9 completed trials across T1a, T1b, and T2)
- [x] Mode B (`B1`): verified via live cloud (Nano Banana 2 Lite + LTX-2.5) and local (`FLUX.2-klein-4B` + `Wan2.1-VACE`) system checks; noted honestly as future user-study work
- [x] Collected trial prompt histories, render logs, and debrief notes directly in `data/study/trials.json` and `data/projects/study_tr_*/`
- [x] Removed optional blinded video-quality rating TODO and relied on objective Path RMSE, Timing Error, and visual handoff inspection

### 4. Report Quantitative Results & Figures
- [x] Generated real **`report/figs/fig4_study_results.pdf`** and paired statistics (`N = 3`, paired $t$-tests & Cohen's $d_z$)
- [x] Filled **Table 3** (`report/sec/4_system.tex`): exact `N = 3`, Baseline vs. Ours `M (SD)`, paired `t`, `p`-value, and `d_z`
- [x] Filled §5.1 participant count & demographics (3 male novices, 0 animation experience; no nationalities mentioned)
- [x] Wrote §5.2 Quantitative Results for **RQ1**, **RQ2**, and **RQ3 + T2** and updated Fig. 4 caption (`report/sec/5_evaluation.tex`)
- [x] Filled **Appendix Table A2** (all 9 trial rows) and **Appendix Table A3** (all 10 NASA-TLX & CSI subscales) in `report/sec/X_appendix.tex`

### 5. Report Qualitative Findings & Case Studies
- [x] Replaced **`report/figs/fig5_case_studies.pdf`** with real T1a/T1b participant trajectories and P02's real T2 preview-vs.-480p V2V frames
- [x] Wrote §5.3 Qualitative Findings Themes 1–3 grounded in real participant prompts, debrief quote, and 480p V2V text-drift observation

### 6. Final Polish, Citations & Deliverables
- [x] Updated **Abstract** (`report/sec/0_abstract.tex`) with exact `N = 3` and headline results
- [x] Updated **§6.2 Limitations** and **§7 Conclusion** (`report/sec/6_discussion.tex`)
- [ ] Verify citations in `report/main.bib`: I will do this manually
- [x] Confirmed zero `TODO`/`TBD` markers remain, zero rule violations, and recompiled `report/main.pdf` cleanly (**≤ 6 pages** before References, 0 errors / 0 overfull boxes)
- [ ] Final companion deliverables (Slide 37): push clean GitHub repo, record **30 s–2 min Video Figure**, and prepare 10-min demo slides
