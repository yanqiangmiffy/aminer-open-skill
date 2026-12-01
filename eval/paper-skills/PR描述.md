## What / 改动内容

新增两个本地技能（无需 API Key）：

- `paper-reference-extraction`：论文 PDF / Word / 文本 → 有原文依据的结构化参考文献（JSON / BibTeX / Markdown），定位正文每处引用，标出列而未引、悬空和重复条目。
- `paper-insight-classification`：按 InsightEval 方法评估论文相对被引文献的洞察增量（句子分类、Depth / Breadth / Height 三维评分、章节分型、论文级报告）。

已 rebase 到最新 main；登记 marketplace.json、SKILLS.md / SKILLS.en.md（阅读与整理）、README.md / README.en.md、INSTALL.md / INSTALL.en.md；未改版本号。

在 20 篇 LLM Agent 论文（含 1 篇中文综述）上以 LaTeX `.bbl` / `\cite` 为真值测试后修复了解析问题：参考文献条目切分正确率 90.0% → 99.9%，正文引用定位召回 90.1% → 98.8%，"列而未引"误报 457 → 2，DOI 精确率 74.3% → 97.9%，arXiv 召回 87.3% → 100%；insight 的章节识别召回 86.9% → 98.5%，默认跳过附录。

## Type / 类型

- [x] New skill / 新增技能

## Self-check / 自查清单

- [x] `python3 tools/check_skills.py` reports 0 problems / 返回 0 个问题
- [x] New skills are registered in `marketplace.json`, `SKILLS.md` / `SKILLS.en.md` and the README badge
- [x] `SKILL.md` and `SKILL.zh.md` are in sync
- [x] New dependencies are listed in `requirements.txt` and `INSTALL.md`（PyMuPDF）
- [x] No tokens, keys or machine-specific paths
- [x] I ran the skill's example command

## Verification / 验证方式

- `python3 tools/check_skills.py` → 25 skills checked, 0 problem(s)；`git diff --check` 无输出
- `python3 -m pytest skills/paper-reference-extraction/tests skills/paper-insight-classification/tests -q` → 39 passed
- 端到端：Claude Code（Sonnet 5.5）在 12 篇论文上跑通参考文献技能（标题 / 作者 / 年份正确率 ≥ 99.6%，arXiv / DOI 与原文一致，无编造标识符），在 6 篇论文上跑通 insight 技能（观点句识别 F1 0.83，对照 120 句参照标注）。
