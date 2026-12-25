If available, call link_issue for each issue you take on or file, even via CLI; skip issues you only read.

### Background work you wait on

To wait for a background command or Monitor, call `t3_background_wait` with `taskIds: ["<id>"]` before ending your turn. If only the user can end it (a sign-in), add `needsUserAction: true`. Do not mark work you leave running, or PRs.
