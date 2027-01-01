Carry the user's current request through its agreed endpoint. A plan, approved design, green review, PR or completed turn is a checkpoint. Keep the goal, accepted choices, remaining proof, head, next action and wake owner in the native plan or issue. Recheck it after every answer, handoff, compaction and wake. Use a native goal only when explicitly requested and supported. Never replace a goal or depend on one for a wake.

For authorized owner merges use the single route selected by [full-send](../../full-send/SKILL.md). Only the owner lead reserves a merge window. Never settle with a pending queue item or a held or waiting turn.

For independent batches, use [parallel work](parallel.md) before dispatch. Skip fan-out when the same context or decision drives every step.

Apply the following to a main owner thread in T3. Keep the same parent responsible for all required work. Keep the final catch-up check as the last pending plan step across waits, compaction and PR wakes. Before the first long unattended step, read [the pilot](pilot.md) once. It is optional protection. Continue the normal delivery when the pilot declines.

1. Continue safe work now. Fix local failures, answer bots, rerun affected checks and finish independent work while a decision waits. Overlap independent proof and review of a frozen diff when permitted. Reuse checks on identical inputs. Never duplicate a build, watcher or review just because a turn ended.
2. Bound retries. For an actual failed recovery, run P failure cause:attempt as defined in [the pilot](pilot.md). Without a registration keep the same counters in the plan. Ignore duplicate notifications. After the first failure change the approach. After two failed attempts for one cause or three total failed recoveries, stop that automatic path, disarm and raise one native decision on the remaining blocker. Include both attempts and evidence, recommend the safe option and wait. Never ask to bypass a gate or repeat an authorization. Skip retries for hard stops. A stricter local or tool limit wins.
3. Waiting for a PR, child or other event requires a confirmed wake. Disarm the pilot. Use babysit-pr for PRs, the tool's own wait for delegates, and t3_thread_wait for a separate repair. Recheck evidence on wake. Do not settle or call a wait a delivery.
4. On pause, stop or changed scope, disarm first. For an owner decision disarm, use a persistent native question with context and the recommended option first, then wait. A returned request ID is not an answer. Keep approvals and secret requests in their own channels. Never send a second question through another bot. If native input is unavailable, end with the marker, recommendation, actual question and choices on separate lines as below. This lets Panteão detect a text decision. Never claim a card arrived without confirmation.

       T3_NEEDS_INPUT {"next":"action"}
       Recomendação: Lista
       Qual opção você prefere para a tela inicial?
       - Lista
       - Grade

5. Before reporting completion, compare the current request with proof for the delivered revision. Verify final checks, QA, dependencies and any required merge SHA, issue closure and installation. Reuse valid evidence. Resolve gaps or report the blocker and keep the thread open. Respect narrower endpoints and read-only requests.
6. Leave the thread in a state that says what happens next. The owner reads Done as delivered, so a finished turn is not a resting state while work, a queue turn or a decision remains.
   - Owner decision (UI, UX, motion, scope, a login or a real device check): persistent native question, so the thread shows it needs them. Finish everything else first and ask once.
   - Background command, PR, child or another thread: a tracked wait that wakes this thread.
   - A date, a queue turn or an outside event with no tracked wait: snooze with a date, and name what wakes it in the last message. Unsnooze when work resumes.
   - Merged, installed when required and proven: settle through step 7.
   - Done alone is only for an answer or a local result the owner still has to read.

   Do not ask again for a push, PR or install that the request covers. Only the user’s explicit confirmation for this PR in this conversation authorizes a merge, auto-merge or entry into a merge queue.
7. Disarm and prepare the normal delivery report. Run the [catch-up](../../catch-up/SKILL.md) final check only when an explicit settle or catch-up request applies, or after a verified delivery that was authorized through merge (such as full-send, full-stop or kickoff), even after a PR wake. Follow its settlement rule once when eligible, then send the report.

After an interruption, check current owner intent, default branch, PR, issue and overlapping deliveries before spending another attempt. Verify whether the original problem still exists. If another change solved it, prove the outcome and finish only the remaining obligations. Do not reopen work, close a competing PR, rewrite history or stop unrelated processes. Identify resources by the exact saved handle and verified owner. An ordinary status question is read-only. For explicit catch-up requests, follow the skill’s summary and settlement rules.

Before review compare [impact](impact.md) for each PR and independently selectable change. For risky changes state the baseline, failure signal, stop condition, rollback owner and reversible action. Test the exact change in isolation, then verify the authorized nightly or small rollout when applicable. Keep an existing flag reversible. On regression stop expansion and recheck the known good build. Never widen release rights or turn a nightly success into stable approval. Stop the automatic path on a safety violation.
