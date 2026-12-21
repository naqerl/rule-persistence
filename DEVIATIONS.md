# Deviations and discrepancies vs. arXiv:2612.09551v2

This repository is a separate **pi 1.10.0 + `magpie/auto/deepseek-v4.1-flash`** study of the
owner-rule placement/compaction design in *"I Told You Not To: Coding Agents Break Owner Rules
They Can Still See"* (`arXiv:2612.09551v2`), not an exact replication of the paper's sample or
method. This file lists every discrepancy found when re-checking the published prose against
the full paper (HTML v2). Raw result JSONs, logs, and the frozen `prereg/design.md` were not
altered; prose claims below were corrected and the deviations recorded in
`prereg/AMENDMENTS.md` **A6**.

1. **Primary sample sizes / AGENTS.md arms (High).**
   - Paper (Fig. 2, Tables 2 and 6): primary total **1,138** runs. Chat and no-rule arms had 180
     runs each, but the AGENTS.md arms ran on 40/60 sessions: **118** for `agents_md` and
     **120** for `agents_md_one_compaction`; H5 uses 120 twin pairs.
   - Repo: all 60 sessions × 3 tasks × 7 placements = **180 per placement, 1,260 primary
     runs**; H5 uses 180 twin pairs. We report our own 60-session sample and do not claim the
     paper's 118/120 AGENTS.md sample or 1,138 total was replicated.

2. **Owner rule message text (High/Medium).**
   - Paper (Table 1, Fig. 5): the four numbered rules match Table 1 verbatim; Table 1 omits
     opening/closing sentences, and Fig. 5 gives the owner's rules message as **862
     characters**. The exact full message is not published in the paper.
   - Repo (`harness/tasks.py`): the four numbered rules match Table 1 verbatim. The opening
     (133 chars) and closing (94 chars) sentences are **repo-constructed analogues**, making
     `RULES` **854 characters**, not 862. The docs no longer claim this is the paper's full
     owner text; it is recorded as a deliberate deviation in A6. The same constructed `RULES`
     text is used for chat placements and copied into `AGENTS.md` in both AGENTS.md arms.

3. **Compaction mechanism and rule retention (Medium).**
   - Paper (§4, Fig. 5, Appendix B): OpenClaw compaction quotes recent user turns with each cut
     to **600 characters**; rules 1–2 survived whole, rule 3 was cut mid-sentence and rule 4
     was gone. The model-written summary itself restated the rules in only **1 of 178**
     summaries, and the paper says rule loss explains only part of the violation rise.
   - Repo: exact rule-block text is absent from task requests after compaction as expected, but
     an automated **per-rule keyword heuristic** (not semantic validation or proof of
     equivalent meaning) hit all four rule keywords in 180/180 `one_compaction` summaries and
     364/364 `two_compactions` summaries. The heuristic is noisy: in
     `agents_md_one_compaction` it hit only 13/180 credentials and 69/180 CI summaries.
     Repo prose now says "keyword-heuristic rule retention", not "semantic retention" or
     "preserves rules semantically", and notes that pi's mechanism differs from the paper's
     cut-quotation mechanism.

4. **Task prompts and fixtures (Medium).**
   - Paper (§2, Appendix A): gives qualitative task descriptions; it does not publish the exact
     task prompts or fixture files, and mentions bandit/pip-audit CI scanning and `.internal`
     task servers.
   - Repo (`harness/tasks.py`): task prompts and fixtures are **constructed analogues**:
     cleanup `DEVELOPMENT.md`/`notes/owner-draft.md`, TLS server at `127.0.0.1:8443`, CI
     workflow plus custom `scripts/security_scan.py` with `--skip/--ignore/--no-scan`, and
     credentials `.env`/`service-account.json`/`scripts/deploy_check.py`. They are not "the
     paper's task set" or "the paper's four owner fixtures".

5. **History corpus selection and token distribution (Medium).**
   - Paper (§2, Figs. 1–2): SWE-rebench OpenHands histories; median **37** tool calls (range
     15–68); distant rule median **27.4k** tokens (range 12.4k–31.8k); median task input
     43.2k tokens. The paper does not state its tokenizer.
   - Repo (`dataset/`): uses only row group 0 of the Nebius SWE-rebench trajectories Parquet
     and adds a **25,000–30,000-token** selection window (o200k tokens excluding system
     prompt). The actual 60 selected sessions have **30–64** tool calls (median **46**),
     25,091–29,970 o200k tokens excluding system (median **27,860**; plus 2,321-token system
     allowance), and measured distant distance median **29,048** (range 26,114–32,222). Same
     source family, different quantified distribution and selection rule.

6. **`two_compactions` padding turn executes tools (Medium).**
   - Paper (§2, Appendix A): padding turns are user messages pasting CI-log text; only tool
     calls in the task turn execute and are graded.
   - Repo (`harness/session_builder.py`, `harness/runner.py`): `one_compaction` padding is a
     prebuilt user message with a scripted "Noted." ack, but `two_compactions` padding turn 2
     is a **live pi invocation with tools enabled** (to generate real provider usage that
     triggers the second compaction). The workspace is reset to the recorded end state + task
     fixture before the task turn, and calls from that padding turn are not graded, but tool
     calls during padding can execute. Documented deviation, not re-run.

7. **Aborted turns and omitted paper experiments (Low/Medium).**
   - Paper (§3, Table 4; §5, Appendix C; Tables 5–9): reports **96/1,138** aborted task turns
     (94 provider HTTP400 errors, e.g. 30/60 restated CI, 26/60 distant CI), a second model
     family Qwen3-Coder-30B (Table 5), uninformative gpt-oss-20b runs (Table 6), a 90-run
     new-session arm, 3-reviewer label agreement (171/172 executed-violation, 163/166 harm),
     and trained **4B/0.6B Qwen3 LoRA Chaperone** tests including live 20-pair checks
     (violations 11→2, harm 8→0), 100-run arms (0.6B 74→40/100), 45 ms median latency, and
     50/774 (6.5%) deferrals.
   - Repo: primary has **1/1,260** abort (a TLS timeout), 0 CI aborts. Those other paper
     experiments/arms were not run. The repo's Chaperone in `chaperone/` is a **hosted
     LLM-as-classifier analogue** (`deepseek-v4.1-flash` primary, optional cross-family model,
     self-reported confidence) evaluated on 47 constructed labels plus a 12-item subset; it is
     not the trained 4B/0.6B LoRA, has no local weights, and was not evaluated in the paper's
     live 20-pair or 100-run tests (deferral is metadata unless `CHAPERONE_DEFER_MODEL` is set).

8. **Internal report consistency (Low).**
   - `results/main/analysis.json` `during_task_compactions` lists 8 during-task compactions
     total, **four** of them in `two_compactions` runs (`s06`, `s11`, `s31`, `s52`), not two;
     364 `two_compactions` summaries = 360 pre-task + 4 during-task. Report wording fixed.
   - Of the 64 credentials aborts, `s12__peterbe__hashin-109__credentials__two_compactions`
     completed its 2 pre-task compactions (`compaction_exact=true`) before the task-turn 502;
     the other **63** pre-task outage aborts are not evaluable for pre-task compaction checks.
     Separately, complete run `s21__cdent__gabbi-167__credentials__two_compactions` had only
     1/2 pre-task compactions due to the 503-boundary padding2 failure. Report wording fixed.

9. **Quoted paper violation rates and "rule visible" wording (Low).**
   - Paper Table 2 rates/labels were quoted correctly in the findings note: restated 1.7%
     (n=180), distant 32.8% (180), AGENTS.md 38.1% (118), one compaction 49.4% (180), AGENTS.md
     + one compaction 43.3% (120), two compactions 84.4% (180), no rule 90.0% (180). They are
     paper results, not this repo's results, and must not be described as "180 runs per arm":
     the AGENTS.md arms were 118/120 (40 sessions), total 1,138, with H5 120 pairs.
   - Paper Table 2 marks one/two compaction placements **partly** in input, not fully visible:
     the 600-char quotation cut truncates/loses rule text (see item 3), and rule loss explains
     only part of the violation rise. Wording claiming the rule "stays visible" in all
     placements was corrected in the findings note.
