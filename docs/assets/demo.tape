# Record a terminal demo of ThetaRelay.
#
# Record (from the repository root, after `just setup`):
#   vhs docs/assets/demo.tape
# Needs https://github.com/charmbracelet/vhs, the `claude` CLI and OPENROUTER_API_KEY.
# Output: docs/assets/demo.gif
#
# This makes real OpenRouter calls (Claude Opus 5.5 and Haiku 5.5) and costs a few cents.

Output docs/assets/demo.gif
Set Shell "bash"
Set FontSize 15
Set Width 1400
Set Height 760
Set TypingSpeed 35ms

Hide
Type `export PATH="$PWD/.venv/bin:$PATH" PS1='> '` Enter
Type `export THETARELAY_LITE_API_KEY="$OPENROUTER_API_KEY" THETARELAY_TURN_LOG=/tmp/demo-turns.jsonl` Enter
Type `export CLAUDE_CONFIG_DIR="$(mktemp -d)" ANTHROPIC_AUTH_TOKEN=unused` Enter
Type `rm -rf /tmp/demo-repo /tmp/demo-turns.jsonl && mkdir /tmp/demo-repo && cd /tmp/demo-repo && git init -q` Enter
Type `printf 'def add(a, b):\n    return a - b\n' > calc.py` Enter
Type "clear" Enter
Show

Type "# 1. Start ThetaRelay: Opus 5.5 for hard steps, Haiku 5.5 for easy ones" Enter
Type "thetarelay proxy --debug 2> proxy.log &" Enter
Sleep 4s

Type "# 2. Run Claude Code through it" Enter
Type `ANTHROPIC_BASE_URL=http://127.0.0.1:8788 claude -p "Fix calc.py and check it with python" --allowedTools Edit,Bash` Enter
Wait@300s

Type "# 3. Which model took each step" Enter
Type "grep -o 'msg .*' proxy.log" Enter
Sleep 3s

Type "# 4. What it cost" Enter
Type "thetarelay report /tmp/demo-turns.jsonl | head -1" Enter
Wait@60s
Sleep 6s

Hide
Type "kill %1" Enter
