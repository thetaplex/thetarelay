# Demo recording for the README.
#
# Record:  vhs docs/assets/demo.tape   (needs https://github.com/charmbracelet/vhs)
# Output:  docs/assets/demo.gif
#
# This makes real Anthropic API calls and costs money. It needs ANTHROPIC_API_KEY in the
# environment and the `claude` CLI on your PATH.

Output docs/assets/demo.gif
Set Shell "bash"
Set FontSize 16
Set Width 1400
Set Height 800

Hide
Type "export THETARELAY_TURN_LOG=/tmp/demo-turns.jsonl && rm -f $THETARELAY_TURN_LOG" Enter
Type "rm -rf /tmp/demo-repo && mkdir /tmp/demo-repo && cd /tmp/demo-repo && git init -q" Enter
Type "printf 'def add(a, b):\n    return a - b\n' > calc.py" Enter
Type "clear" Enter
Show

Type "# Start the proxy with debug output" Enter
Type "thetarelay proxy --preset anthropic --debug 2> proxy.log &" Enter
Sleep 3s
Type "tail -f proxy.log &" Enter
Sleep 1s

Type "# Run Claude Code through the proxy" Enter
Type `ANTHROPIC_BASE_URL=http://127.0.0.1:8788 claude -p "Fix the bug in calc.py"` Enter
Sleep 90s

Type "# Show the savings headline" Enter
Type "thetarelay report $THETARELAY_TURN_LOG | head -1" Enter
Sleep 5s
