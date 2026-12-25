#!/usr/bin/env bash
# PreToolUse guard: refuse a foreground Bash call that only waits. Claude Code
# wakes the agent when a background command ends, so these calls waste the time.
# Refused: a command that starts with `sleep` of 30 s or more, and a loop that
# sleeps while it reads a background task's /tasks/*.output file.
# Any error here lets the command run.
input="$(cat)"
[[ "$input" == *sleep* ]] || exit 0

# The limit keeps a pathological command from stalling the tool call.
reason="$(timeout 1 jq -r '
  .tool_input | select(.run_in_background != true) | .command // ""
  # Heredoc bodies are file content, not commands of this call.
  | gsub("<<-?\\s*[\"\u0027]?(?<d>[\\w.-]+)[\"\u0027]?(?<rest>[^\n]*)\n(?:[^\n]*\n)*?\\s*\\k<d>(?=\\s*(?:\n|$))"; .rest)
  # A trailing & sends the whole list to the background.
  | select(test("(?:^|[^&])&\\s*$") | not)
  | . as $command
  | [capture("^(?:\\s*#[^\n]*\n)*\\s*sleep\\s+(?<n>[0-9]+)(?:\\.[0-9]+)?(?<unit>[smhd]?)(?=\\s*(?:$|\n|;|\\||&&))")
      | (.n | tonumber) * {"": 1, s: 1, m: 60, h: 3600, d: 86400}[.unit]] as $sleep
  | if ($sleep[0] // 0) >= 30 then "this command starts with a long foreground sleep."
    else
      # Read O=/x/tasks/id.output; ... $O ... as the path itself.
      reduce ([scan("(?:^|[\\s;&])(\\w+)=([^\\s;&]*/tasks(?:/[^\\s;&]*)?)(?=[\\s;&]|$)")] | .[]) as [$name, $value]
        ($command; gsub("\\$(?:\($name)\\b|\\{\($name)\\})"; $value))
      | if any(scan("(?:^|[\n;&|({\"\u0027]|\\b(?:do|then|else)\\s)\\s*(?:while|until|for)\\s(?:.|\n)*?[\\s;]done\\b");
          test("[\\s;]do\\s") and test("\\bsleep\\s") and test("/tasks/[^\\s;&|]*\\.output"))
        then "this loop polls the output of a background task."
        else empty end
    end
' <<<"$input" 2>/dev/null)"
[[ -n "$reason" ]] || exit 0

cat >&2 <<EOF
Foreground wait guard: $reason

You are woken when a background command ends. Do other work, or end the turn and
read the output then. To wait for something else, run one command that exits when
it is ready, such as \`until CHECK; do sleep 2; done\`, with run_in_background.
EOF
exit 2
