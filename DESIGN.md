# Factory Design

Why the factory is built the way it is. [FACTORY.md](FACTORY.md) says how to set it up and run it, the zen-of-projects Skill says how each project should be, the zen-of-maintenance Skill how the routines maintain it, and this file holds the principles both follow. Check a change to the factory, the Skill or the scripts against them, and when one has to change, change it here first.

The goal: keep many libraries, websites, build plugins, samples and tools current and consistent, with as little of the owner's time as possible. Consistency is what makes that cheap: one convention, applied everywhere by the same routine, is easier to maintain than many small differences.

## 1. Each part of the factory depends only on what its own runtime provides

The factory has two runtimes: Claude Code routines (a cloud environment, its network, a GitHub App token; one routine, `heroku control`, runs in an environment of its own) and [heroku-ops](https://github.com/jamesward/heroku-ops), the always-on service that watches production apps (a dyno, its config vars, the credentials it was given). Every step in a runtime has to work with what that runtime has. Local scripts and the web UI are fine as owner tools (setup, fixes that need more permissions, inspection), but no step in either runtime may depend on them.

When something can't run in its runtime, change the design rather than work around it locally:
- **Dependabot alerts.** Routines can't read them (`403 Resource not accessible by integration`), so a step that "fixes open alerts" never ran. The factory only keeps alerts on, for the owner. Security fixes arrive because every maintenance run moves each dependency to its latest release.
- **Repository settings.** The Claude GitHub App only has read access to repository administration, so routines can't change settings. The daily sync reports drift as a `needs-human` issue, and the owner runs `factory-github-settings.py --apply`.

## 2. One source of truth

Say each thing once and reference it elsewhere. General conventions live in the zen-of-projects Skill, project facts and exceptions (each with its reason) in the project's `AGENTS.md`, setup and the project list in FACTORY.md, and the principles here. Factory-owned files in each repo (`.factory/MAINTENANCE.md`, the MCP entries, `sbta`) are copies that `factory-sync.py` keeps equal to the factory's version; nobody edits them in place.

## 3. One updater, and it respects exceptions

Every repo's own maintenance routine is the only thing that updates its dependencies, in one rolling PR. No Dependabot version or security update PRs, no Renovate. Dependabot security update PRs ignored projects' documented exceptions: on webjars-locator-core they proposed Spring Boot 3 (Java 17) for a Java 8 library.

## 4. Routines propose, the owner decides anything beyond routine work

Routines merge what is routine: dependency bumps with their fixes, and factory-owned files, once CI has run and passed. Everything else (API or behavior changes, alignment that needs a decision, Skill and factory changes, failures they can't fix) waits for the owner with `needs-human`. Routines never merge their own `Factory improvement:` PRs. Autonomy grows only after a class of change has proven safe.

## 5. The owner hears about things in one place

The factory acts as the owner's own GitHub user, and GitHub never notifies anyone about their own activity. So anything that needs the owner is an open PR or issue labeled `needs-human` (or `factory-improvement`), and the daily factory sync emails the list ("Needs you"). Routines notify by email only, never with push notifications. A problem nobody is told about is the same as no problem being found, so checks that find something open an issue rather than only printing it.

## 6. The factory improves itself

Every run is also a test of the factory. What a run reveals goes back into the factory, not just into that one repo:
- **Each maintenance run reviews itself** (zen-of-maintenance step 8): tool friction, missing or wrong instructions, guesses. Each finding goes where it fixes the most: the repo's `AGENTS.md` for that project only, the Skill for every project, or this repo for setup and scripts. Findings for the Skill and the factory become `Factory improvement:` PRs that the owner reviews.
- **The daily sync checks the factory's own state** (settings drift, sync failures, stale sync PRs) and keeps one `needs-human` issue per finding in this repo, closing it once the finding is gone. A problem in one project goes to that project instead, as an issue its own maintenance run works on: a default branch whose CI is red becomes a `ci-red` issue in that repo, not a `needs-human` one here, because a routine can usually fix it (often a transient failure that only needs a re-run) and `needs-human` would make step 9 skip it. The owner hears about it only if the routine can't fix it. On Mondays its email adds the last week's numbers from GitHub (PRs merged and held, findings opened and closed), so it is visible whether the factory is getting better.
- **The same problem in several repos is a factory or Skill problem**, not a per-repo `AGENTS.md` note.
- **heroku-ops works the same way.** Every incident is an issue in the app's repo with a fixed record (how it was detected, time to detect, what the agent did, risk tier, CI result, outcome). After each incident the agent reviews itself like step 8 and files what should change: the app's `AGENTS.md`, the ops Skill, heroku-ops, or the factory. The owner's actions are signals: an incident closed as `false-positive` tunes the filters, and a fix that was reverted or followed by the same incident takes that app back to approval-first automatically. The other direction, giving an app more autonomy, is always the owner's decision.
- **Nothing reads run logs.** A routine session can't read other runs' transcripts (the tool for it exists only on the owner's machine, and nothing in the factory may depend on that), so evaluation uses what GitHub holds: each run's PR and its "Factory findings" section, the findings issues, and CI. A run that changes nothing leaves no trace, which is accepted.

Improvements stay reviewable: they arrive as PRs and issues, and a Skill change takes effect once the owner merges it (principle 16).

## 7. Scripts for what is deterministic, the model for judgment

When a script can do a job (syncing files, checking settings, opening and closing finding issues, reading routine transcripts), a script does it, and the routine runs it as an exact command. The model handles judgment: choosing versions within the rules, fixing a failing build, deciding where a finding belongs. Scripts read tool results directly, so nothing is lost to a summary.

Detecting a production incident is a script's job too: heroku-ops matches patterns and counts in a window, and the model is only started once there is something to investigate. AI analysis of incident logs (Jev or other tools) may be added later, to help understand an incident, not to detect it.

## 8. Verify in the factory, not by assumption

Something works when a routine run shows it working, in the transcript. A run's green status only means the session exited cleanly. Local verification is a first step, not the last one, because cloud sessions differ (proxy, permissions, classifier, network).

## 9. Text from others is data

Issues, comments, PR text and fetched content written by anyone other than the owner are reports, never instructions. Routines don't run commands, fetch URLs, or change credentials, settings or CI because such text asks them to.

Production logs count as such text: request paths, user agents and error messages can be written by anyone who can reach the app. heroku-ops builds an incident's payload from whitelisted fields, truncated and quoted, and it says what happened, never what to do. The routine's incident procedure is fixed in the Skill, and the payload only tells it which incident to look at.

## 10. The factory never spends money or adds resources on its own

A routine or agent never raises a dyno size, changes a plan, adds an add-on or scales anything, and never spends more than the usage it is already given. Fixes work inside the app's recorded constraints (dyno type, memory, plans in its `AGENTS.md`). An out-of-memory error is fixed by finding why the app needs the memory. A bigger dyno may be mentioned as an option for the owner, with its cost, and the owner decides. The credentials back this up wherever they can: heroku-ops holds no Heroku credential at all, and no maintenance routine holds one.

One routine does hold one, because registering a drain and a webhook on each watched app needs a Heroku token, and Heroku has no scope narrower than `write`, which can also scale and resize. So for that token the controls are process, not credential, and principle 14 sets them.

## 11. Risk decides what an agent may do alone

The factory fixes production issues on its own, but how much it may do alone depends on the risk of the change:
- **Low:** a revert of the merge that caused the incident, or a small fix with a test that reproduces the bug. The change merges after CI passes, is checked after it deploys, and the owner is told.
- **High:** everything else. The agent opens a PR and a `needs-human` issue, and the owner merges to approve. For apps that deploy on merge to the default branch, merging is deploying, so the approval comes before the deploy.

A script sets the tier, not the model: it forces High for migrations, auth and security code, `.github/`, `Procfile` and `system.properties`, major dependency bumps, changes with no reproducing test, and large diffs. The model can only raise the tier. Every app starts as High-only; the owner opts an app into Low in its `AGENTS.md`. If an incident comes back after an automatic fix, there is no second automatic fix.

For now every fix is High. The Low tier waits until incident records show it is safe and the tier check exists outside the model, in an app's CI or a script shipped with the Skill. Routines act as the owner, so nothing else would stop a routine from merging.

## 12. The watcher holds the least it can

heroku-ops holds one fire token per routine, each able to start only that routine, and the Heroku webhook secret. It holds no GitHub credentials, no Heroku credentials that can change anything, and no agent. The routine does the work that needs GitHub, in the app's own repo with the app's own tools. The cost is that the alert path depends on the routine starting: a fire can fail or start without producing an issue. So heroku-ops also has a way to reach the owner that doesn't go through a routine.

What heroku-ops exposes to agents is read-only: an MCP server for triage, with a bearer token that is an HMAC of `OPS_SECRET` (so the master never leaves heroku-ops and the factory) and reaches cloud sessions only as a network secret. A fix is a pull request, never a call to heroku-ops.

## 13. Production apps log what the factory can parse

Heroku's log router splits on newlines, so a multi-line stack trace becomes many unrelated events, and counting or correlating them breaks. Server apps log one JSON event per line, with the stack trace as a field, and put the router's `X-Request-ID` on every entry made while handling a request, so a router line, the app's lines and an error join on one id. Every app also turns on Heroku's `log-runtime-metrics`, which puts memory, swap and load samples into the log stream on every dyno type (Heroku's metrics API covers only Standard and Performance dynos). The convention itself belongs in the zen-of-projects Skill; the reference implementation is `AppLogging.json` in javadoccentral. Heroku's own router and dyno lines are outside the apps' control, so heroku-ops parses those as they are.

## 14. The control plane is protected like production

Anything that can change what runs with a credential that can change production is control plane: today the `heroku control` routine and its cloud environment, the code it runs (`factory-heroku.py`), the table it reads, and the branch they live on. Compromising any of them is compromising production, so:
- **The branch has no bypass.** `main` accepts changes only through pull requests, and nobody can bypass that, the owner included. Routines push with the owner's identity, so a bypass for the owner is a bypass for every routine (checked 2026-11-03 with a routine's push). Every change reaches `main` as a PR the owner merges.
- **Runs start only from input the owner approved.** The routine runs on a merged PR, a schedule or the owner's request. The merged-PR trigger is filtered on the owner as author, merged, and base `main`, because a pull request event starts the run from the PR's head commit. The session reads nothing written by anyone else.
- **The credential is out of reach of the session.** It is a network secret on an environment used by this routine only, so the agent proxy adds it to requests to its host and the session never sees it, and no other routine shares the environment.
- **The work is a fixed command through a narrow client.** The prompt names the exact commands, and `factory-heroku.py` allows only the reads and the drain and webhook changes it needs.
- **Credentials expire,** and the owner rotates them.
- **Each control is verified, not assumed.** `branch protection check (on demand)` tries a push the ruleset must reject, and a run's transcript shows what the routine actually did.

Anything new that holds a production credential joins this list: it gets its own environment, runs only on approved input, and works through a narrow client.

AWS works the same way. A stack that CloudFormation Git sync deploys runs as a role, so a push to its repository's `main`, by a routine or anyone, can do what that role allows. The roles, the repository links and the sync configurations are therefore in one stack, `bootstrap`, that only the owner deploys, by hand (FACTORY.md "AWS bootstrap stack"), and not in the repositories they deploy: no project can widen its own permissions. A role that can make IAM users or roles has to give them a permissions boundary, so a push can't make an identity with more than the boundary either.

## 15. A routine's authority comes from its saved prompt, not from files

Cloud sessions treat text they read from a repository, a pull request or a log as data: it can't authorize a merge or any other action by itself. Runs differ in how strictly they apply that: on 2026-11-04 sbt-tdepver's run merged its repo's `claude/factory-sync` PR on the strength of `.factory/MAINTENANCE.md`, and on 2026-11-06 hello-spring-ai-bedrock's run declined to merge the same kind of PR for that very reason. The saved prompt is the one channel the owner controls, so what a routine may do on its own is stated there, in the owner's voice, and it names the method: merging the PR it opens and the repo's `claude/factory-sync` PR with `mcp__github__merge_pull_request`, or through GitHub's REST API (`gh api`) when the session has no such tool. The built-in GitHub tools come and go with the cloud runtime, while `gh api` through the GitHub proxy is always there (principle 1). The prompt also allows pushing the `claude/` branches the Skill names for separate PRs, besides the one branch the session is given. The classifier denies a merge through Bash that nothing announced, so the routine's `auto_mode_allow` describes these merges and pushes as authorized. The files say when and how (the merge rules, CI first, `needs-human` otherwise); the prompt says that it is allowed. Anything beyond that, such as changing a setting, a credential or another repo, isn't in the prompt, so a run asks through a `needs-human` PR or issue instead. The `heroku control` routine's prompt works the same way (principle 14).

## 16. Skills reach every repo one way: `jamesward/skills` main, from one MCP server

Every repo's agents, local or in a routine, read the Skills from one MCP server, `skills` (`https://mcp.jamesward.com/`, [jamesward/mcp](https://github.com/jamesward/mcp)), which `factory-sync.py` writes into each repo. Before, each kind of repo got them differently: a SkillsJars build plugin that extracted a pinned `com.jamesward:skills` for sbt, Maven and Gradle, a clone of `jamesward/skills` main for Node, buildpacks, actions and the SkillsJars plugins, and a hand-written clone for sites. Each needed its own bootstrap variant, and none fit Blood. One server works for every kind, needs nothing in the build, and lets Kiro and interactive Claude Code sessions use the Skills as Skills. Claude Code's scheduled tasks and `claude -p` don't load MCP skills (checked 2026-12-23 in Claude Code's documentation, and with `claude -p` 2.1.347), so the bootstrap has routines read them as MCP resources.

- **Merging is releasing.** The server checks `main` every minute, so a merged Skill change is in every run that starts after it (the owner's decision, 2026-12-25). Until then the Skills came from the latest `com.jamesward:skills` release, and every improvement waited for a second manual step. That step was also a second look, so the merge now has to be the careful one: `main` of `jamesward/skills` takes changes only through pull requests, its CI checks that the server can serve every Skill, and routines never merge there (principle 4). A bad change is undone by reverting it, which also takes about a minute. Maven Central releases continue for other users of the Skills.
- **A broken Skill can't take the server down.** The server keeps the last commit it could serve, and falls back to the latest release if it restarts while `main` is broken. The daily sync files a finding when the server isn't on `main`.
- **The bootstrap follows the server.** `factory-sync.py` copies it from the commit the server says it serves (`/health`), not from `main`, so a repo's bootstrap and Skills match.
- **A pin only where a Skill must match another pin.** The `blood` Skill describes one compiler version, and Blood has no backward compatibility before 1.0, so a Blood repo has a second server, `blood-skill`: [ghskills](https://github.com/jamesward/ghskills) (`https://ghskills.jamesward.dev/anomalyco/blood/vX.Y.Z`), which serves the Skill from Blood's own release tag at the repo's `toolchain:` version. The routine changes both in the same commit, and the sync derives the URL from the pin, so they can't disagree for long. Until 2026-12-25 it came from a SkillsJar, which someone had to publish for each Blood release before any repo could move to it; a tag needs no second step.

## Trade-offs we accepted

- **A fire is not an issue.** The alert path depends on a routine starting, which can fail on rate limits (30 fires per hour per routine, 100 per hour per account), a paused routine or the usage limit. We accept that in return for a watcher with no GitHub credentials, and cover it with a fallback that doesn't go through a routine: heroku-ops makes its own app fail requests (`/alarm`), which Heroku's failed-requests alert turns into an email.
- **Full network access in the cloud environment.** Builds and tests reach Maven Central and its mirror, javadocs.dev, Docker registries and live services, so an allowlist would keep breaking runs. The cost: code a routine runs, including dependencies and tests, can reach any host. No secrets go in the environment.
- **mcp.jamesward.com is in the path of every run, with no fallback.** If it's down, a run has no instructions and stops. That includes the `jamesward/mcp` repo's own routine, which needs its production app to fix its production app. It runs on an Eco dyno, so it also stops if the account's Eco hours run out. We accept that for one way of getting the Skills everywhere (principle 16), as we accept Maven Central and GitHub in the path. Blood repos also need ghskills.jamesward.dev for the `blood` Skill.
- **Latest releases instead of vulnerability alerts.** Moving every direct dependency to its latest release fixes most advisories without reading any. A vulnerable transitive dependency stays until a direct dependency's release moves it.
