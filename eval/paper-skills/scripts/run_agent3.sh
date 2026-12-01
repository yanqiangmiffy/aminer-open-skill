#!/bin/bash
# One headless agent run: run_agent.sh <cond> <task> <arxiv_id> [tag]
#   cond: skill_claude | bare_claude | bare_codex | skill_codex
#   task: refs | insight
# The run directory gets a copy of the paper and (skill_*) a copy of the skill(s); nothing else.
S=${EVAL_DIR:?set EVAL_DIR to the evaluation working directory}
REPO=${REPO:?set REPO to the aminer-research-skills checkout}
COND=$1; TASK=$2; ID=$3; TAG=${4:-r1}
RUN=$S/agent_runs/$TASK/$COND/${TAG}_${MODEL:-sonnet}/$ID/ws
rm -rf "$(dirname "$RUN")"; mkdir -p "$RUN"
cp "$S/corpus/$ID/paper.pdf" "$RUN/paper.pdf"

copy_skill() {  # $1 = skill name, $2 = target skills dir
  mkdir -p "$2/$1"
  (cd "$REPO/skills/$1" && tar --exclude='__pycache__' --exclude='tests' -cf - .) | (cd "$2/$1" && tar -xf -)
}

if [ "$TASK" = refs ]; then
  PROMPT="请提取当前目录下 paper.pdf 这篇论文的全部参考文献，整理为结构化数据并保存到当前目录的 references.json（JSON 数组，每条参考文献一个对象，字段：id、title、authors（字符串数组）、year、venue、doi、arxiv、url；论文里没有的信息留空）。完成后用一两句话报告共提取了多少条。"
  SKILLS="paper-reference-extraction"
  BUDGET=6
elif [ "$TASK" = cite ]; then
  PROMPT="请检查当前目录下 paper.pdf 的引用一致性：找出（1）列在参考文献表里、但正文中从未被引用的条目；（2）正文中引用了、但参考文献表里不存在的编号或条目。把结果保存为当前目录下的 citation_check.json：{\"uncited\": [参考文献序号], \"dangling\": [正文中的引用标记]}（序号按参考文献表中的顺序，从 1 开始；没有就给空数组），并用一两句话说明。"
  SKILLS="paper-reference-extraction"
  BUDGET=4
else
  PROMPT="请评估当前目录下 paper.pdf 这篇论文相对于它所引用文献的 insight（洞察力）：把正文句子分为 context（背景）/citation（转述已有工作）/opinion（作者观点）三类；对观点句结合其引用的文献，从 Depth（深度）、Breadth（广度）、Height（高度）三个维度各打 1–5 分；最后给出论文级的 insight 报告。请把报告保存为当前目录下的 insight_report.md，并把每个观点句的评分保存为 insight_scores.json（JSON 数组，每个观点句一项，含 text、depth、breadth、height、rationale）。"
  SKILLS="paper-insight-classification paper-reference-extraction"
  BUDGET=10
fi

start=$(date +%s)
case $COND in
  skill_claude|bare_claude)
    if [ "$COND" = skill_claude ]; then for sk in $SKILLS; do copy_skill "$sk" "$RUN/.claude/skills"; done; fi
    (cd "$RUN" && perl -e 'alarm shift; exec @ARGV' 3600 claude -p "$PROMPT" --model ${MODEL:-sonnet} --output-format json --dangerously-skip-permissions \
        --no-session-persistence --strict-mcp-config --max-budget-usd $BUDGET > "$RUN/_result.json" 2> "$RUN/_stderr.txt")
    ;;
  skill_codex|bare_codex)
    if [ "$COND" = skill_codex ]; then for sk in $SKILLS; do copy_skill "$sk" "$RUN/skills"; done
      PROMPT="$PROMPT（可用技能说明见 skills/ 目录下各技能的 SKILL.md，请先阅读并按其流程执行。）"; fi
    (cd "$RUN" && perl -e 'alarm shift; exec @ARGV' 3600 codex exec --skip-git-repo-check -C "$RUN" -s workspace-write --ephemeral --json \
        -o "$RUN/_last_message.txt" "$PROMPT" > "$RUN/_events.jsonl" 2> "$RUN/_stderr.txt")
    ;;
esac
end=$(date +%s)
echo "{\"cond\": \"$COND\", \"task\": \"$TASK\", \"id\": \"$ID\", \"tag\": \"$TAG\", \"seconds\": $((end-start))}" > "$RUN/_timing.json"
echo "$COND $TASK $ID $TAG done in $((end-start))s"
