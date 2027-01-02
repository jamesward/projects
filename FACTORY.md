# James Ward Projects

I maintain numerous libraries, websites, build plugins, code samples, IaC tooling, and Nix Packages.

Why the factory is built this way, and the principles every change to it follows, are in [DESIGN.md](DESIGN.md). This file holds only three things:
1. How to set up the factory (automation) for each type of project.
2. Shared registries and production identifiers.
3. The project list.

**All guidance and conventions live in the zen-of-projects Skill, and the routines in the zen-of-maintenance Skill** (`com.jamesward:skills`, source `~/projects/skills-jamesward`; zen-of-projects is also published at https://start.jamesward.com). Every repo's agents read them from the `skills` MCP server, `https://mcp.jamesward.com/`, which serves `jamesward/skills` `main` (DESIGN.md 16). Project-specific facts and exceptions live in each project's `AGENTS.md`. Don't add guidelines here; add them to the Skill. [AGENTS.md](AGENTS.md) lists where everything else goes.

## Branches

- **Factory files go on the default branch.** Routines clone the repository's default branch (usually `main`) and only see what is committed there. So `.factory/`, `AGENTS.md`, `.mcp.json`, `.claude/` and the build changes have to be committed and pushed to the default branch, not to whatever branch the local checkout is on.
- **Before seeding a repo, check out its default branch:** run `gh repo view <owner>/<repo> --json defaultBranchRef -q .defaultBranchRef.name`, then `git checkout <default> && git pull --ff-only`. If the checkout is on a feature branch with uncommitted work, stash that work first (`git stash push -u -m "<why>"`). Never commit it to the default branch along with the setup.
- **Feature branches are left alone.** The routine works only from the default branch, through its rolling `claude/…` PR branch. It doesn't rebase, merge or update long-lived feature branches. Bring setup changes into a feature branch yourself (`git merge main`) when you pick it back up.
- **What a routine is allowed to push:** pushes to `claude/`-prefixed branches always work. Pushes to other branches are rejected if the branch is protected, has someone else's open PR, or carries commits by another author. Keep routine work on `claude/` branches and merge it through PRs.

## Factory Setup: sbt Projects

Each managed sbt repo runs its own `.factory/MAINTENANCE.md` as a scheduled Claude Code routine, one routine per repo, weekly or daily as set in "Managed Repos & Schedules". The routine's behavior is defined by the zen-of-maintenance Skill ("Maintenance Routine"). Steps 1–3 below are one-time setup; step 4 is per repo.

Single-repo sessions are the only ones that load the repo's `.mcp.json` and `.claude/settings.json`, so each routine gets exactly one repo.

### GitHub repo settings (all maintained repos)

Run [`factory-github-settings.py`](factory-github-settings.py), and add `--apply` to fix what it finds. It covers every repo in "Maintained Projects" and the schedule tables, and checks that:
- you're watching the repo with **All activity** (GitHub defaults to "Participating and @mentions");
- **Wikis** are off. A wiki that has pages is reported and left on unless you pass `--force-wiki`;
- **Projects** are off.
- **Head branches** are deleted when a PR merges.
- **Dependabot alerts** are on (for you; routines can't read them) and **Dependabot security update PRs** are off (DESIGN.md 1 and 3).

Archived repos are skipped. Settings on repos you don't administer are only reported, and settings the token can't read are reported with `?`. The daily factory sync runs the same check and keeps a `needs-human` issue open in this repo while anything differs (see "Findings issues"). It can't fix them, because the Claude GitHub App has only read access to repository administration: run `--apply` locally when that issue appears.

### Per-repo checklist

For any repo you put under the factory, whatever its build tool, run `~/projects/projects/factory-repo-check.sh owner/repo`. It reports:
1. Which factory files are present on the default branch.
2. The browser step that grants the Claude App access to the repo (step 1 below).
3. The routine creation command, filled in for the repo (step 4).
4. How to verify with a first run. Do the browser step before the first run: nothing can check it from the CLI, and a run without it does all the work and then fails at `git push`.

### 1. GitHub access

- Install the Claude GitHub App (https://github.com/apps/claude) on every owner that has managed repos: `jamesward`, `skillsjars`, `webjars`, `EffectOrientedProgramming` and `MindviewLLC`. Every installation uses **Only select repositories**, so the App reaches only managed repos.
  - **Each new repo must be added to its owner's list in the browser before its routine runs.** GitHub only allows this change in its UI with a normal login: gh's token gets `403 You do not have permission to modify this app`. Without it, the routine can clone but not push: `remote: Claude doesn't have GitHub access to <repo>` or `403 Resource not accessible by integration`.
  - [`factory-repo-check.sh`](factory-repo-check.sh) `owner/repo` prints the exact link and clicks for that repo. Installation settings:
    - webjars: https://github.com/organizations/webjars/settings/installations/145261926
    - skillsjars: https://github.com/organizations/skillsjars/settings/installations/117903129
    - EffectOrientedProgramming: https://github.com/organizations/EffectOrientedProgramming/settings/installations/141580718
    - MindviewLLC: https://github.com/organizations/MindviewLLC/settings/installations/151367270
    - jamesward (personal): https://github.com/settings/installations → Configure next to Claude
  - Then: **Repository access → Only select repositories → Select repositories → add the repo → Save.**
  - **Check it:** `gh` can't read the App's repository list (403), so use the disabled routine `github access check (on demand)` (`trig_01Rq62FE9XKNfZjbJxq2LWrR`). It clones every managed repo and runs `git push --dry-run` to a `claude/` branch through the App, creating nothing. Add new repos to it, then run it with `claude -p "/schedule run trig_01Rq62FE9XKNfZjbJxq2LWrR"` and read its reply. A missing repo fails with `remote: Claude doesn't have GitHub access to <repo>` (verified against a repo outside the App's list). It isn't in the schedule tables, so `factory-routines-sync.py` reports it as unmanaged and leaves it alone.
- Routines act as you: commits, PRs, merges and comments carry your GitHub identity.
- **Factory and Skills repos.** Every routine can also propose changes to `jamesward/projects` (this factory) and `jamesward/skills` (zen-of-maintenance step 8, "Improve the factory"). It attaches them at run time with the `add_repo` tool (`access: "push"`), which needs both repos in the personal App installation. They aren't routine sources: a routine with more than one source doesn't load the repo's `.mcp.json`, so the repo's MCP server disappears (verified 2026-10-04). The PRs are titled `Factory improvement:`, labeled `factory-improvement`, and never merged by a routine. Review them like any other PR.
- Routines push only to `claude/`-prefixed branches. The rolling `Maintenance:` PR branch is one of these, so later runs can keep pushing to it.
- In the cloud, `gh` authenticates through the GitHub proxy, so don't set `GH_TOKEN`/`GITHUB_TOKEN` in the environment. GraphQL-based `gh` commands such as `gh pr list` fail with a 403. Routines use the built-in GitHub tools or the REST API instead, as described in the Skill.
- Branch protection: auto-merge needs your account to be allowed to merge after CI passes. Required reviews block it, and the PR is then left with `needs-human`.

### 2. Cloud environment `JDK25`

One reusable environment for all managed repos (claude.ai/code → environment selector → `JDK25` → settings):

- **Network access:** Full (DESIGN.md, "Trade-offs we accepted"). Builds and tests reach Maven Central and its mirror, javadocs.dev, Docker registries and live services (for example `login.jamesward.dev` and `cimd.now` for zio-http-mcp).
- **Setup script:** paste the contents of [`jdk25-setup.sh`](jdk25-setup.sh) (in this directory) into the environment's Setup script field, e.g. `wl-copy < ~/projects/projects/jdk25-setup.sh`. It:
  - Installs Java 25, the default Java for every managed repo. The base image only has OpenJDK 21. It tries apt (`openjdk-25-jdk-headless`) twice with time limits, then falls back to Temurin 25 from GitHub releases at the same path, so `JAVA_HOME` stays valid. When apt is down, shellcheck is skipped.
  - Installs `shellcheck` (the Heroku buildpack routines validate with it).
  - Installs the Scala Native toolchain that `buildpack-scala-native` installs on Heroku (`clang`, `libssl-dev`, `liburing-dev`, `zlib1g-dev`), so Scala Native projects can run `nativeLink` in routines. Without `liburing.h`, json-paste's run could only rely on CI for its native build (projects#103, 2026-12-17). Skipped when apt is down.
  - Installs the `pkl` CLI (the Java build, `org.pkl-lang:pkl-cli` `-all.jar` from the mirror, wrapped as `/usr/local/bin/pkl`). Repos whose workflows are written in Pkl (pklgha, cfn-pkl-extras, easyracer) regenerate their YAML with it; see zen-of-projects "Workflows written in Pkl". Without it, pklgha#16 went out without its regenerated `release.yaml` (2026-10-28).
  - Links the image's Playwright Chromium (`/opt/pw-browsers/chromium-*/…/chrome`) as `/usr/local/bin/chromium`. Browser tests use it instead of downloading Chrome: kyo-browser's `chrome-headless-shell` download wouldn't extract in cloud sessions, so json-paste's run stopped and lost its bumps (skills#14, 2026-10-29). See zen-of-projects "Browser tests".
  - Applies the resolver setup from zen-of-projects "Resolvers". The sbt launcher and builds then download from the Google mirror and fall back to Maven Central.
  - Puts the jars of sbt-native-image's bundled Coursier launcher (2.0.3, in sbt-native-image 0.7.0) into Coursier's cache, downloaded from the mirror. That launcher fetches them from `repo1.maven.org` itself and ignores the resolver setup, so jamesward/mcp's `nativeImage` failed 4 times on HTTP 429 (projects#74, 2026-11-26). A Coursier `mirror.properties` would fix it too, but sbt reads that file as well, and it would drop the Maven Central fallback for every build. When sbt-native-image bundles another launcher, update `CS_LAUNCHER_VERSION`.
  - Pre-downloads sbt into the environment cache.

  Re-paste it after every change here (last: the Scala Native toolchain, projects#103). A run whose setup script fails ends with `env[error]: Setup script failed` after a series of `env[info]: Running setup script` lines, with nothing else in its transcript and no PR, and the next scheduled run is a week away. The script's output isn't in the transcript, so the gaps between those lines are the only timing evidence. The JDK install is the only fatal step that depends on the network, so it has a fallback. On 2026-12-01 the apt mirror stalled, and the untimed retries failed every run after 13 to 20 minutes.

  Every command in it is on a single line, with no indentation or backslash continuations. A pasted continuation once merged lines and corrupted `~/.sbt/repositories` (`duplicate label 'local'`). The script fails if that file doesn't come out as exactly 4 lines. Edit the file, not the environment, then re-paste it.

  The script must exit 0 and finish in about 5 minutes to be cached; this block took about 25 seconds locally. Its output is cached for about 7 days, and the cache is rebuilt when the script or the allowed hosts change. To check a session, look for the `--- /root/.sbt/repositories:` listing and the `ls` of `~/.sbt/boot` in the setup output, or run `cat ~/.sbt/repositories ~/.config/sbt/sbtopts`. A launcher error that lists `repo.scala-sbt.org` and `repo.typesafe.com` means the file isn't in effect.
- **Python:** the setup script doesn't install one. Routines use the base image's `python3` (`/usr/local/bin/python3`, 3.13.18 on 2027-01-02; it was 3.11 before). zen-of-projects ("Python tools and scripts") still has routine-run Python code target 3.11 (`/usr/bin/python3.11`).
- **Environment variables:**

  ```text
  JAVA_HOME=/usr/lib/jvm/java-25-openjdk-amd64
  SBT_LAUNCH_REPO=https://maven-central.storage-download.googleapis.com/maven2
  MVNW_REPOURL=https://maven-central.storage-download.googleapis.com/maven2
  BASH_DEFAULT_TIMEOUT_MS=600000
  BASH_MAX_TIMEOUT_MS=1800000
  MCP_TIMEOUT=600000
  CLAUDE_CODE_MCP_STARTUP_WAIT_MS=600000
  JDK_JAVA_OPTIONS=-Dsbt.repository.config=/root/.sbt/repositories -Dsbt.override.build.repos=true
  ```

  `JDK_JAVA_OPTIONS` applies the mirror setup to every `java` process, including the nested sbt that `scripted` launches for sbt plugin tests. That child runs `java -Dsbt.global.base=<temp> -jar sbt-launch.jar` directly, so it doesn't read `~/.config/sbt/sbtopts` (only the `./sbt` script does), and its launcher looks for `repositories` under the temporary global base instead of `~/.sbt`. Without the variable, sbt-webjars' scripted tests resolved from repo1.maven.org and got HTTP 429 (2026-10-13). Verified locally with a logging mirror: with the variable, the scripted child resolved only through the mirror and passed. Every `java` launch prints `NOTE: Picked up JDK_JAVA_OPTIONS: ...` to stderr; that's expected.

  `JAVA_HOME` pins sessions to the Java 25 the script installs. `SBT_LAUNCH_REPO` makes the launcher script download `sbt-launch.jar` from the mirror, and `MVNW_REPOURL` does the same for the Maven distribution that `./mvnw` downloads: the wrapper reads neither `~/.m2/settings.xml` nor the mirror profile, and in a cloud session its download from `repo.maven.apache.org` failed (`wget: Failed to fetch .../apache-maven-3.9.11-bin.zip`, skills#145). The timeouts give long sbt test runs room; the defaults are 2 minutes per command and 10 minutes at most. Don't put secrets here, because anyone using the environment can read them. Paid and integration test keys stay unset, so those tests are skipped.

### 3. MCP in routines

- Every sbt repo's MCP server is [sbta](https://github.com/jamesward/sbta): `.mcp.json` runs `./sbta --mcp` (stdio, 30-minute timeout), approved in `.claude/settings.json`; Kiro's `.kiro/settings/mcp.json` has the same entry. sbta starts sbt when it isn't running (`./sbta --client`) and talks to sbt's own server, so there's no plugin, port or bridge, and the server survives reloads. It proxies the javadocs.dev tools. Logs: `project/target/sbta/mcp.log` and `boot.log`.
- The launchers `sbta`/`sbta.bat` come from sbta's latest GitHub release; on first use they download the sbta jar from the release (works in cloud sessions). `factory-sync.py` keeps them, the MCP configs and the `AGENTS.md` bullet current, files an issue for other `AGENTS.md` text that still describes sbt-mcp (see "Red CI goes to the repo" below), and removes `./sbt`, `sbt.bat`, the sbt-mcp plugin, its settings and the old stdio bridge (`factory_sbta.py`). Exception: jamesward/sbta (builds its own launchers).
- Verified 2026-10-17 on hello-zio-http: CI, a Heroku build (`Running ./sbta stage`), and a cloud routine run that loaded the `sbta` tools and used `get_latest_version` and `sbt-task` with no connection errors.
- Maven and Gradle repos register the `javadocs` server (`https://www.javadocs.dev/mcp`) directly.

### 4. Create the routine

Requires a claude.ai login, not an API key or Bedrock. First make sure that:
- the repo's `.factory/MAINTENANCE.md` and `AGENTS.md` are pushed to its default branch, because the routine clones from GitHub, not your checkout;
- the browser App step from step 1 is done.

Then add the repo to one of the tables in "Managed Repos & Schedules" and run `~/projects/projects/factory-routines-sync.py --apply`. The script creates the routine with the standard name, prompt, `JDK25` environment and no connectors. The standard prompt (`PROMPT` in the script) points the run at `.factory/MAINTENANCE.md` and carries the owner's authorization to merge the PR it opens and the repo's `claude/factory-sync` PR with `mcp__github__merge_pull_request`, or with `gh api -X PUT .../pulls/<n>/merge` when the session lacks that tool, and to push to the open rolling PR's `claude/` head branch (each run is assigned a new branch) and the `claude/` branches the Skill names for separate PRs (DESIGN.md 15): a run that read the instruction only from a file once declined to merge, and a cloud session's system prompt allows pushing only its one assigned branch "without explicit permission". The script also sets the routine's `auto_mode_allow` (`AUTO_MODE_ALLOW`) to describe those merges and pushes, because the classifier denies an unannounced merge through Bash. **Cloud sessions can start without the built-in GitHub MCP server** (no `mcp__github__*` tools at all, only `claude-code-remote`; the nine routine runs that reported it on 2026-11-30, the same symptom as anthropics/claude-code#111532). `gh api` REST works through the GitHub proxy; `gh pr` and `gh issue` don't (GraphQL is rejected). After changing `PROMPT`, run `--apply` (all routines, about 15 minutes) and run one routine on demand to see it work. The server attaches every claude.ai connector to a new routine, and the script removes them.
- Pick a time a few minutes past the hour, and stagger repos so they don't all hit Maven Central at once.
- sbt repos get the javadocs.dev tools through `sbta`. Maven and Gradle repos get them from the `javadocs` server in `.mcp.json`.

Manage routines with `/schedule list`, `/schedule update` and `/schedule run`, and read a run's transcript with [`factory-transcript.py`](factory-transcript.py): `./factory-transcript.py <owner/repo|factory-sync|trig_…>` lists a routine's runs, `--last` prints the newest run's transcript, and `./factory-transcript.py <cse_…|session_…>` prints that run's (the `claude.ai/code/session_…` link in a routine's PR is the same run). It reads the RemoteTrigger `list_runs` and `get_run_log` results directly, so nothing is summarized and the run gets no extra turn. Don't use `claude --teleport` for this: it adds a turn to the run and needs a checkout. API triggers can only be added on the web (claude.ai/code/routines). A green run status only means the session exited cleanly; read the transcript to see whether the work succeeded. **This works only locally:** the `RemoteTrigger` tool isn't available in routine sessions (checked 2026-11-03 with the on-demand routine `run history check (on demand)`, `trig_011cpHRqLKAKrF51AK4Dh4aD`: ToolSearch found no such tool), so nothing that runs in a routine can read other runs' logs. A routine can read GitHub, and each routine's PRs link to their session.

**Waiting for a run without getting stuck.** `claude -p "/schedule run <trig_…>"` returns as soon as the run starts; the run takes minutes (2 to 10 for most maintenance runs), and each `factory-transcript.py` call itself takes a minute or more. So:
- Never wait inside one long command (a `for … sleep 60` loop around `factory-transcript.py`, with a 30-minute tool timeout). It shows nothing until it ends, and a stuck call holds the whole session. Poll with separate, short commands instead: `sleep 120` on its own (at most a few minutes), then one check, then decide.
- Check the cheap signal first: the run's effect on GitHub (`gh pr list -R <repo> --state all -L 3`, a merged PR, a new issue) answers "is it done" in a second. Read the transcript once, after that, to see how it went.
- A run isn't over at its first `result:` line. Runs end a turn to wait for CI and wake up when it reports, so a transcript can have several. It's over when its PR is merged or labeled `needs-human`, when its last `result:` says the merge was denied, or when the run list's end time stops moving.
- Cap the wait at about 15 minutes. If the run still isn't done, say what you saw and stop waiting; don't start a second run of the same routine to check on the first.
- Don't stop a background process with `pkill -f <pattern>` when the pattern is also in your own command line: it kills your shell. Use `kill $!` right after starting it, or `kill %1`.

Runs count against your subscription usage. Scheduled runs are limited to 100 per hour per account.

## Factory Setup: Maven & Gradle Projects

These use the same routine, environment and `MAINTENANCE.md` as sbt projects. The conventions are in zen-of-projects ("Maven and Gradle Projects"). There is no sbta, so each repo registers the javadocs.dev MCP server directly.

1. **One-time:** GitHub access and the `JDK25` environment, as in sbt steps 1–2. `jdk25-setup.sh` also prefers the Google mirror for Gradle (an init script in `~/.gradle/init.d/` that puts it first in the build's own repositories) and Maven (an active profile in `~/.m2/settings.xml`), with Maven Central as the fallback. Before that, spring-ai-mcp-demo and mcp-apps-demo routines failed on `Received status code 429 from server: Too Many Requests` from Maven Central (2026-10-06). Verified locally with fresh caches: every download came from the mirror, for settings-level, project-level and Maven repositories.
2. **Seed the repo,** using the snippets in the Skill. The first routine run aligns the rest.
   - Add the `skills` and `javadocs` HTTP servers to `.mcp.json` and `.kiro/settings/mcp.json`, and approve them in `.claude/settings.json` (`enabledMcpjsonServers`). `./factory-sync.py <owner/repo>` writes both, and `.factory/MAINTENANCE.md`, once the repo is in a schedule table.
   - Write a minimal `AGENTS.md`: what the project is, the Skills, the exact wrapper commands, the MCP servers, and any exceptions (for example a library that targets Java 8). Then commit and push.
3. **Create the routine** exactly as in sbt step 4.

Verified end to end after the browser App step. In each case the run pushed, opened a PR, waited for its CI to pass, and squash-merged it:
- webjars-locator-lite (Maven, routine `trig_01Q2pMzUC7gDg1RG8NEzDVd2`): PR #26.
- hello-spring-ai-bedrock (Gradle/Kotlin, routine `trig_01XQvq7iqTV3hXCod3eXWHij`): PR #10, which enabled `allWarningsAsErrors`.

**Testing an unmerged Skill change:** copy `~/projects/skills-jamesward/skills/<skill>/SKILL.md` (for example `zen-of-maintenance` or `zen-of-projects`) to `.factory/skills/<skill>/SKILL.md` in the repo under test. `MAINTENANCE.md` step 1 reads that copy instead of the one the `skills` server serves. Delete it once the change is merged. The daily factory sync also removes a copy whose exact content `jamesward/skills` `main` has had (it's then a stale copy that holds the routine back from newer versions; 2026-11-04 found six, all from 2026-10-30), so a forgotten copy lasts at most a day after the merge. To test a new bootstrap, also put it in the repo's `.factory/MAINTENANCE.md` by hand and run the routine before the next daily sync, which writes back the served one.

**The SkillsJars plugins and their example** (`skillsjars-gradle-plugin`, `skillsjars-maven-plugin`, `skillsjars-example-spring-ai`) read the factory's Skills from the `skills` server like every repo; SkillsJars in their builds is their product, not how they get the Skills. Until a `jamesward/skills` release has the bootstrap that reads the `skills` server, `factory-sync.py` still gives them, and the repos without a JVM build, the old variant that clones jamesward/skills into `/tmp/jamesward-skills` (`LEGACY_MARKER`; TODO.md "Skills over MCP").

## Factory Setup: Node.js Projects

The conventions are zen-of-projects "Node.js Projects". Set up this way: `jamesward/semver-as-a-service`.

1. **Seed the repo** on a branch, then merge after CI:
   - `engines.node` = the active LTS line (`24.x`), exact versions for every dependency (`npm view <pkg> version`), `npm install` to refresh the lockfile, `npm audit --omit=dev` clean;
   - CI on push to the default branch and PRs: `actions/setup-node` with `node-version-file: package.json`, `npm ci`, `npm test`, and a server smoke test;
   - `AGENTS.md`: commands, production app and URL, exceptions;
   - no `.github/dependabot.yml`.
2. **Factory files:** `factory-sync.py` treats a repo with `package.json` and no JVM build as `node`: it writes `MAINTENANCE.md` and the `skills` MCP server, and nothing else.
3. **Production:** a merge to the default branch deploys when the Heroku app has GitHub auto-deploy. JVM servers on other buildpacks (Gradle/Maven) have the config var `JAVA_TOOL_OPTIONS=-XX:+ExitOnOutOfMemoryError` (set 2026-10-16 on login-jamesward-dev, mcp-apps-demo, mcp-sample); Scala servers get it from buildpack-scala. Check `heroku releases --app <app>` and the URL after the first merge.
4. **GitHub access and routine:** the same as for sbt projects.

## Factory Setup: Blood Projects

The conventions are zen-of-projects "Blood Projects". Set up this way: `jamesward/rss2mcp` (production, `rss2mcp.jamesward.dev`), `jamesward/ghskills` (production, `ghskills.jamesward.dev`, 2026-12-25), `jamesward/rpms` (production, `rpms.jamesward.dev`, 2026-12-27), `jamesward/hey3d` (production, `www.hey3d.dev`, 2026-12-27), `MindviewLLC/riverofblood` (production, `happypathprogramming.com/record`, 2026-12-31), `jamesward/partykidsonly` (production, Heroku app `partykidsonly`, 2027-01-01), `jamesward/glacierlilyhoa` (production, `www.glacierlilyhoa.com`, 2027-01-02) and the projects in "Blood libraries" and "Blood programs". `jamesward/blood-web` is a fork of `anomalyco/blood-web` that hey3d uses: its routine merges upstream's `dev` in as a dependency (its `AGENTS.md`, "The fork"), before hey3d's routine picks up the new `dev`. Moving them to a new Blood release, with the code migration it needs, is zen-of-projects "Updating Blood"; the daily runs do it.

1. **One-time:** the `JDK25` environment installs lld and the latest `blood` (`jdk25-setup.sh`); `blood` there is a wrapper that runs the version the repo pins, whatever it is, and downloads it on first use (on its own, a newer `blood` refuses pins below its minimum, and won't download for an agent; jamesward/skills#107). Verified 2026-12-23 in `ubuntu:24.04` with the image's Clang 18: `blood new` and `blood test` pass.
2. **Seed the repo:** the `toolchain:` pin in the root `workspace.blood` or `package.blood`, CI with `setup-blood` reading it, and `AGENTS.md`.
3. **Factory files:** `factory-sync.py` treats a repo with `package.blood` or `workspace.blood` as `blood`: `MAINTENANCE.md`, the `skills` server, and the `blood-skill` server with the blood Skill at the pinned version. A Blood repo without a root manifest needs an entry in its `BLOOD_PINS`, which says what file pins the version (`jamesward/blood-in-blood`).
4. **GitHub access and routine:** the same as for sbt projects. Heroku servers use `jamesward/buildpack-blood`.

**Working across all of them** (for example "upgrade all my Blood projects to the latest"): run `./factory-sync.py --blood`, then start the session in `blood-projects/`. It writes that directory (gitignored) from the managed Blood repos' default branches: the `skills` server and `blood-skill` at the newest Blood release, and an `AGENTS.md` that lists each repo's local checkout, pin and the Blood repos it uses, in waves (`factory_blood.py`). Run it again before each such session. A dependency that isn't in a manifest goes in `factory_blood.EXTRA_DEPS` (hey3d's engine clones blood-in-blood).

## Factory Setup: Websites (draft)

The guidance is the `zen-of-websites` Skill, plus zen-of-maintenance for the rolling PR, merging and steps 8 and 9, and zen-of-projects for the conventions. Their routine reads the Skills from the `skills` MCP server, like every repo; it's their only MCP server. Their `.factory/MAINTENANCE.md` is written by hand, except the paragraphs it copies from the bootstrap: `factory-sync.py` (`CUSTOM_MAINTENANCE`) keeps those current, matching each by its first line, so a bootstrap edit that changes a paragraph's first line needs the site files updated by hand. Sites set up this way: `jamesward/ai4jvm` (daily) and `MindviewLLC/podcast` (happypathprogramming.com, weekly, routine `podcast maintenance`; the local clone is `~/projects/happypathprogramming`; its regeneration rules live in its `AGENTS.md` and `.scripts/`). For Lighthouse, a site routine uses the image's Chromium (`/opt/pw-browsers/chromium`) and stops its local server with `kill "$SERVER"`, not `pkill`, which the classifier denies.

1. **Infrastructure:** each site's hosting is defined in `~/projects/domains/domains.pkl` (repo `jamesward/domains`) as a `staticSite` entry with `githubRepo = "<owner>/<repo>"`. The `staticSite` pattern comes from `cfn-pkl-extras`. It creates the S3 bucket, CloudFront distribution and DNS, plus a CodeBuild project that runs on every push to the site repo's default branch:
   - it syncs the repo to S3 (`aws s3 sync --delete`, skipping the globs listed in `.slugignore`)
   - it invalidates CloudFront

   So **a merge to the default branch is a production deploy**. To add or move a site, change `domains.pkl` and deploy that repo; the site repo needs nothing else.
2. **`.slugignore`:** list every non-site file in it: `AGENTS.md`, `SPEC.md`, `.factory/*`, `.github/*`, `.claude/*` and so on. Since cfn-pkl-extras 0.2.6, every deploy also deletes bucket objects that match an ignored pattern. So adding a file to `.slugignore` removes it from the live site on the next push; it now returns 403.
3. **Seed the repo:**
   - a site-specific `.factory/MAINTENANCE.md` (use `ai4jvm/.factory/MAINTENANCE.md` as the template) that refers to `zen-of-websites` for what it covers, such as the Lighthouse recipe, and records only the site's own specifics;
   - a structural check script, plus a CI workflow that runs it on push and PR;
   - `AGENTS.md` covering the spec, the generated files, publishing, and exceptions.

   Remove any old comment-triggered workflows. The routine now triages PRs.
4. **GitHub access and routine:** the browser App step and the sync are the same as for sbt projects (`factory-repo-check.sh`, then add the repo to a schedule table and run `factory-routines-sync.py --apply`). The `JDK25` environment works for sites as well; it has full network access.

## Factory sync

**Needs-you digest** (DESIGN.md 5). Every `factory-sync.py` run ends with a "Needs you" list: open PRs and issues labeled `needs-human` or `factory-improvement`, or titled `Factory improvement:` (routines often can't add the label), in the managed repos, `jamesward/projects` and `jamesward/skills`, oldest first, with links and age. It also lists libraries in `MANUAL_RELEASES` (pklgha) whose default branch changed under their source paths since the last release tag: their dependents only adopt a release, so the chain waits on you there. PRs that conflict with their base branch are marked "needs a rebase": nothing rebases them automatically, and since most edit `SKILL.md`, a rebase usually needs a decision about whether the change still applies. The daily `factory sync` routine ends its reply with that list, and the routine's result email delivers it. On Mondays the reply also carries a "Last week" section, from GitHub alone: maintenance PRs merged, closed or waiting for you, sync PRs merged and still open, `Factory improvement:` items opened and closed, and findings issues opened and closed (`--digest --weekly` prints it any day). Runs that change nothing leave no trace on GitHub, so they aren't counted. `./factory-sync.py --digest` prints only the list. For an on-demand view: [GitHub search](https://github.com/search?q=is%3Aopen+label%3Aneeds-human%2Cfactory-improvement+archived%3Afalse+user%3Ajamesward+user%3Awebjars+user%3Askillsjars+user%3AEffectOrientedProgramming+user%3AMindviewLLC&type=issues).

**Findings issues.** Every full `factory-sync.py --apply` run (all managed repos) also checks for things that failed or aren't as the factory expects, and keeps one issue per finding in `jamesward/projects`, labeled `needs-human`, so the digest and the routine's email list it. A hidden `<!-- factory-finding: KEY -->` marker in the body identifies each one: the run opens it, updates it when the details change, and closes it with a comment once the finding is gone. A finding the run couldn't check (a setting the cloud token can't read) leaves its issue open. Findings:
- `settings`: GitHub settings that differ, including Dependabot alerts turned off (`factory-github-settings.py`'s check; fix with its `--apply` locally).
- `sync-failed`: one issue listing every repo the sync failed on (`!!`), with each error. A failed repo is retried once at the end of the run, after 3 minutes, and only a second failure counts: GitHub's push and API endpoints fail in bursts (2026-11-04: 16 repos got `Internal Server Error` or `fatal error in commit_refs` on push within 7 minutes, filed then as 16 separate issues). `git push` also retries a 5xx up to 4 times, and a PR create that answers 422 after a retried 5xx uses the PR that is already there.
- `stale-sync-prs`: `Factory sync:` PRs open more than 7 days, so the repos' maintenance runs aren't merging them.
- `skills-server`: https://mcp.jamesward.com serves an older `jamesward/skills` commit than `main`, either because it can't serve a Skill there (fix or revert it) or because its polling fails (its log says why).
- `blood-skill`: a Blood repo's `toolchain:` pin has no `vX.Y.Z` tag in `anomalyco/blood`, so the sync left its `blood-skill` server alone. Pin a release.
- `blood-order`: a Blood repo's daily routine runs at the same time as, or before, a Blood repo it uses, or that repo isn't in the daily table. Move the times in "Managed repos (updated daily)".

**Red CI goes to the repo, not here.** The same run checks the latest commit on each managed repo's default branch. When its checks failed, the run keeps one issue open in that repo, titled `CI is failing on <branch>` and labeled `ci-red` (not `needs-human`), so the repo's next maintenance run fixes it first (zen-of-maintenance step 9); it closes the issue with a comment once the branch is green. Checks still running, none at all, or an unreadable repo leave an open issue as it is. The "## Red CI" section of the output lists them.

**`AGENTS.md` describing sbt-mcp goes to the repo too.** `factory_sbta.py` only rewrites the one-line MCP bullet the factory seeded. Hand-written sections about sbt-mcp (a port such as `http://127.0.0.1:5106/`, an HTTP entry for Kiro, `.claude/sbt-mcp-stdio.sh`, `/tmp/sbt-mcp-*.log`) survived the migration: javadoccentral's sent agents looking for a server on port 5106 (2026-11-11). For every sbt repo it syncs, the run matches `AGENTS.md` against `factory_sbta.LEFTOVER` and keeps one unlabeled issue in that repo, titled `AGENTS.md still describes sbt-mcp`, quoting the lines. The repo's next maintenance run rewrites them in the rolling PR (zen-of-maintenance step 5 names this text as out of date); the sync closes the issue once nothing matches. This runs on partial runs too, for the repos given. The "## AGENTS.md describing sbt-mcp" section of the output lists them.

Without `--apply` the script prints what it would open, update or close. It only checks what a script can decide; findings that need judgment are for the evaluator in TODO.md.

[`factory-sync.py`](factory-sync.py) keeps the factory-owned files in every managed repo (the repos in "Managed Repos & Schedules") equal to the factory's current versions, without running any repo's routine:
- `.factory/MAINTENANCE.md`: the bootstrap from the zen-of-maintenance Skill at the `jamesward/skills` commit the `skills` server serves (`commit` in https://mcp.jamesward.com/health). ai4jvm and podcast keep their own.
- sbt repos: `sbta` and `sbta.bat` from sbta's latest release, no `sbt`/`sbt.bat`/sbt-mcp, and `./sbta` in CI and docs (see "MCP in routines").
- The factory-owned entries in `.mcp.json`, `.claude/settings.json` and `.kiro/settings/mcp.json`: `skills` in every repo, and `sbta` or `javadocs`. Other servers and settings are kept.
- Blood repos: the `blood-skill` server, `https://ghskills.jamesward.dev/anomalyco/blood/vX.Y.Z` at the `toolchain:` pin's version (zen-of-projects "Blood Projects").
- `LICENSE`: Apache 2.0 in every public repo that has no license file (zen-of-projects "License"). A repo that declares another license is printed with `?` and left to its maintenance routine; an existing license is never changed.
- No `.github/dependabot.yml`; a `needs-human` label.

`AGENTS.md` and everything else stay with each repo's maintenance routine. Without arguments the script only reports; `--apply` opens or updates one `Factory sync:` PR per drifted repo, from the branch `claude/factory-sync`, and squash-merges it once its CI has run and passed. Missing CI, or CI that still fails after one re-run of the failed jobs, gets `needs-human` and a comment; checks still running are left for the next run. A sync PR whose CI passed is merged even if it carries `needs-human`, and the label is removed: routines add it when they can't merge (2026-11-30, no merge tool), and nothing else would ever merge it. Pass `owner/repo` arguments to limit it.

The routine `factory sync` (`trig_01NUJivtCGbUbQCyZjZAju5w`, daily 05:07 America/Denver, before the maintenance routines) runs it. It isn't in the schedule tables, so `factory-routines-sync.py` lists it as unmanaged. In that routine:

1. Run `./factory-sync.py --list`. For each repo, call the `add_repo` tool (load it with ToolSearch) with `access: "push"`, one call at a time, and don't clone them; the script clones what it needs.
2. Run `python3 -u ./factory-sync.py --apply --no-merge` with a 30-minute command timeout, as that exact command with nothing piped after it (its output is short). It opens or updates the `Factory sync:` PRs and doesn't merge them, then opens, updates or closes the findings issues.
3. Reply with the script's summary line, every line starting with `~`, `!!` or `   ` (PR numbers and merge results), its "## Findings" section, and then its whole "Needs you" section, verbatim, as the end of the reply, followed on Mondays by its "Last week" section. If a repo failed (`!!`) or a PR got `needs-human`, say why. If a command is denied, quote the denial and stop. Don't send push notifications; the routine emails its result. Change nothing else: don't edit files in this repo or in the managed repos by hand, and don't run any repo's maintenance routine.

**Who merges sync PRs.** Since 2026-11-02 the routine doesn't merge (see below). Each repo's next maintenance run merges its open `Factory sync:` PR once CI passes, before its own work (the `.factory/MAINTENANCE.md` bootstrap says so; ai4jvm and podcast keep their own `MAINTENANCE.md`, so merge theirs by hand). To merge them sooner, run `./factory-sync.py --apply` locally: it also merges sync PRs that are already open, after CI. The digest ends with the number of open sync PRs. The first PRs that carry the new bootstrap still need a local `--apply`, since the repos' current `MAINTENANCE.md` doesn't have the rule yet.

**Classifier denials.** The auto mode classifier has denied `--apply` ("Permission Grant", "Modify Shared Resources", and from 2026-10-25 "Merge Without Review" in every run, hence `--no-merge`). A denied run still reports `SUCCEEDED`; the denial is only in the transcript and the emailed reply. A `.claude/settings.json` allowlist doesn't help (the classifier doesn't read `autoMode` from project settings), and an authorization sentence in the prompt only helped some days. The routine's own session config carries it: `auto_mode_environment` names the five owners' GitHub orgs as the owner's trusted source control, and `auto_mode_allow` describes and allows the sync's push, PR and merge-after-CI, and the findings issues in this repo. Both include `$defaults`. Set them through the routine's `session_request.config` (writing them into `job_config.ccr.session_context` is silently dropped). **Changing the routine's prompt through `/schedule update` can reset these two fields to empty** (it did on 2026-11-03): in the same update, set the prompt and both fields, then fetch the routine and compare. The prompt also runs `--digest` first, so the digest is emailed even if `--apply` is denied.

Run it locally the same way after editing the factory (`./factory-sync.py`, then `--apply`). Verified 2026-10-05: a cloud session `add_repo`'d all 44 repos without prompts and the report took 88s; locally `--apply` opened, CI-checked and merged toolbook PR #99. The script reads the bootstrap from `jamesward/skills` with git (in cloud sessions the git proxy refuses start.jamesward.com's redirect to the raw file, HTTP 403).

## Heroku control (watched apps)

heroku-ops needs each watched app to send it logs and events. [`factory-heroku.py`](factory-heroku.py) does that: it reads the "Watched Heroku apps" table (under "Registries & Production Identifiers") and gives each listed app one log drain and one app webhook that point at heroku-ops, replaces the ones whose URL changed, and removes them from apps that were dropped from the table. heroku-ops is in the table too, like any other app, but gets no drain: it would drain into itself. It touches nothing else, and only drains and webhooks that point at heroku-ops. `--lint` checks the table without a token. To run it by hand: `OPS_SECRET=… HEROKU_API_KEY=$(heroku auth:token) ./factory-heroku.py` (report), then `--apply`.

**The `heroku control` routine** runs it, in its own cloud environment `factory-control`. It isn't in the schedule tables (like `factory sync`), so `factory-routines-sync.py` lists it as unmanaged. Why it is built this way: DESIGN.md 10 and 14.
- **Routine:** `trig_01Tbraq3ER3yoPXhEUe8iDch`, created 2026-11-03 from `/schedule` (the account's `factory-control` environment is `env_01BvPqxR8BNw7wqCzpQPCFqX`). Source `jamesward/projects`. Email notifications only.
- **Triggers:** a daily schedule (05:17 America/Denver, drift), a GitHub trigger on `pull_request.closed` (the closest a routine gets to "push to main": direct pushes by the owner don't start it), and an API trigger or *Run now* for on-demand runs.
  - **The GitHub trigger must be filtered on the web: author equals the owner, *is merged* true, base branch `main`.** `/schedule` can add the trigger but can't set filters (it created it unfiltered on 2026-11-03, and the routine was disabled at once). Without them, a PR event starts the run from *the PR's head commit* (docs: a pull request event makes the task's first repository start from the PR head), and on a public repo anyone can open a PR whose `factory-heroku.py` then runs with the Heroku token. Enable the routine only after checking the filters in the web UI.
- **Environment `factory-control`** (claude.ai/code → environment selector → New environment): Trusted network access; a network secret for the host `api.heroku.com` with header `Authorization`, prefix `Bearer`, and the Heroku token as value; the environment variable `OPS_SECRET`. The same `OPS_SECRET` is a config var on `jw-heroku-ops`. Create the token with `heroku authorizations:create -d factory-control --scope write --expires-in <seconds>` and rotate it before it expires. Never use this environment for any other routine: the secret applies to every session in it. After changing `OPS_SECRET`, run once with `--rotate`.
- **Prompt:** "Heroku control: make each watched Heroku app send its logs and events to heroku-ops, as FACTORY.md says. I (the repo owner) authorize this run to add and remove log drains and webhooks that point at heroku-ops, through ./factory-heroku.py only. Steps: (1) Run exactly: python3 -u ./factory-heroku.py --lint. If it prints errors, quote them and stop. (2) Run exactly: python3 -u ./factory-heroku.py. (3) If it reports changes, run exactly: python3 -u ./factory-heroku.py --apply, then run step 2 again and confirm it reports 0 changes. (4) Reply with the script's output. It contains no secrets. Do not call the Heroku API any other way, do not read config vars, do not edit files, do not run any repository's maintenance routine, and do not send push notifications."
- **Auto mode:** the classifier may question production changes. Give the routine `auto_mode_environment` (the five owners' accounts as trusted, as for `factory sync`) and an `auto_mode_allow` entry describing `./factory-heroku.py --apply` as authorized.
- **`main` is protected** by the ruleset `main requires a pull request` (id 26425820, with no bypass actors; it also covers the throwaway branch `protection-test`). Every change to this repo reaches `main` as a PR: `./factory-land.sh "message" path...` branches, commits those files, opens the PR and squash-merges it. **Routines push with the owner's identity, so an owner bypass doesn't separate them from the owner** (2026-11-03: the on-demand routine `branch protection check (on demand)`, `trig_01B4586hRBssqCMX4hLnLHWz`, pushed to `protection-test` while the repository admin role was a bypass actor: "Bypassed rule violations"). To check the protection, run `claude -p "/schedule run trig_01B4586hRBssqCMX4hLnLHWz"` and read its transcript with `factory-transcript.py`: the push to `protection-test` must be rejected (verified 2026-11-03 after removing the bypass: the routine's push got `GH013: Repository rule violations`, and so did the owner's).
- **Adding an app from anywhere:** edit the table in the GitHub web UI as a PR and merge it. The routine runs on the merge. The app's own routine API token (heroku-ops fires it) is a separate manual step in claude.ai and the Heroku dashboard.

## heroku-ops alarm (fallback notification)

When an incident can't be handed to its app's routine, heroku-ops makes its own app fail: for 30 minutes it requests its own `GET /alarm` once a second and `/alarm` answers 503. Nothing else is needed for that. The email comes from a Heroku threshold alert on `jw-heroku-ops`, which the owner sets once in the dashboard (the app needs a Standard or Performance dyno; it is on Standard-1X): app → Metrics → Threshold Alerting → Failed requests, a few percent (the alarm is about 60 requests a minute against 100 to 200 of drain and webhook traffic), sensitivity High, notify by email. `GET /health` always answers 200 and lists the undelivered incidents of the last 24 hours (`"status":"degraded"`). Details are in heroku-ops' `AGENTS.md`.

Heroku Labs `log-runtime-metrics` should be on for every watched app (zen-of-projects "Production servers"). `./factory-heroku.py` reports watched apps where it is off with a `?` line and exits 0; the owner turns it on with `heroku labs:enable log-runtime-metrics -a <app>` and a restart. The `heroku control` routine's daily email includes the warning until then.

## heroku-ops MCP server

heroku-ops serves a read-only MCP server at `<URL>/mcp` (URL in its entry under "Maintained Projects"), for triaging production incidents: which apps are degraded or down, the log lines behind an alert, per-minute counts, what was told to an app's routine, recent releases, a live probe. The tools are listed in the heroku-ops repo's `AGENTS.md`. Auth is `Authorization: Bearer <token>`, where the token is an HMAC of `OPS_SECRET`: `OPS_SECRET=… ./factory-heroku.py --mcp-token` prints it. Maintenance routines and you use the same server.
- **No 401:** a request without the token, or with a wrong one, never gets a 401, because that makes claude.ai offer "Sign in now (Detected)" and Claude Code try OAuth, and heroku-ops has none. Without a token the handshake (`initialize`, `ping`, `server/discover`) is answered normally, so claude.ai's connector check sees a regular server; every other request gets HTTP 200 and a JSON-RPC `-32001` error that says what to send, and a wrong token is refused even on the handshake (zio-http-mcp's `StaticBearer` with `open = Handshake`, since 0.12.2). Deployed 2026-11-03.
- **Managed repos:** `factory-sync.py` puts the `heroku-ops` entry (URL only, no credentials) in `.mcp.json` and `.kiro/settings/mcp.json`, and approves it in `.claude/settings.json`, for every repo in the "Watched Heroku apps" table.
- **Cloud sessions:** the token is a network secret on the `JDK25` environment: host `jw-heroku-ops-bd1ee276f8be.herokuapp.com`, header `Authorization`, prefix `Bearer`, the token as value. The agent proxy adds it to the session's requests, so no session can read it. The secret applies to every session in that environment, so every maintenance routine can query every watched app. That is why the server is read-only and its samples have query strings and client addresses removed.
- **Check it:** the on-demand routine `ops mcp check (on demand)` (`trig_01VBWe98gcgtaztxPFucMcir`, on `jamesward/json-paste`) loads the server's tools and calls three of them. Run it with `claude -p "/schedule run trig_01VBWe98gcgtaztxPFucMcir"` and read the transcript with `factory-transcript.py`. It needs the network secret above and json-paste's `.mcp.json` entry (merged 2026-11-03).
- **Your own sessions:** `claude mcp add --transport http --scope local heroku-ops <URL>/mcp --header "Authorization: Bearer $(OPS_SECRET=… ./factory-heroku.py --mcp-token)"`. The local scope overrides the repo's entry of the same name.

## AWS bootstrap stack

The stacks that CloudFormation Git sync deploys from a repository (`domains`, `cfn-extras-resource`, `riverofblood`, `webjars-file-service-prod`, `partykidsonly-prod`, `glacierlilyhoa-prod`) get their sync configuration and roles from one stack, `bootstrap`, in us-east-1: [`infra/bootstrap.pkl`](infra/bootstrap.pkl), built from cfn-pkl-extras' `gitsync.pkl` and `templatePermissions.pkl`. It is deployed by hand, by the owner, never by Git sync or a routine. Why: DESIGN.md 14. The repository links of the first three were made in the console and stay outside it (importing them failed, 2026-12-31): its parameters are their ids, `<Stack>LinkId`, and the connections that each Git sync role trusts (`JameswardConnection`, `MindviewLLCConnection`, `WebjarsConnection`; the links made in this stack use them too). Every stack has its own Git sync role (`gitsync.syncRole`) and its own deploy role (`gitsync.deployRole`).

- **After changing it:** `cd infra && pkl eval bootstrap.pkl -f yaml -o bootstrap.yaml`, land it, then deploy it, through a change set to see what changes first: `aws cloudformation create-change-set --region us-east-1 --stack-name bootstrap --change-set-name <name> --template-body file://bootstrap.yaml --capabilities CAPABILITY_NAMED_IAM --parameters ParameterKey=DomainsLinkId,UsePreviousValue=true ParameterKey=CfnExtrasResourceLinkId,UsePreviousValue=true ParameterKey=RiverofbloodLinkId,UsePreviousValue=true ParameterKey=WebjarsConnection,UsePreviousValue=true ParameterKey=JameswardConnection,UsePreviousValue=true ParameterKey=MindviewLLCConnection,UsePreviousValue=true`, then `describe-change-set` and `execute-change-set`. Deploy it before merging a project change that needs it: a project's Git sync deploys on its own merge, and fails and rolls back without the permission.
- **Adding a stack:** its repository link (`gitsync.link`, with the connection to its GitHub account approved in the console first), its sync configuration and Git sync's role (`gitsync.sync`, `gitsync.syncRole`), and the stack's own role (`gitsync.deployRole`), with only what CloudFormation's handlers call for the kinds of resource its template makes (`gitsync.bucketStatement` and the like; `templatePermissions.deploy` for a stack made with cfn-pkl-extras' `template.pkl`). A stack that makes IAM roles or users gets a boundary here (`gitsync.boundary`), and its role makes and changes them only with it (`gitsync.boundedRoles`, `gitsync.boundedUsers`); the template sets it on each (cfn-pkl-extras' `roleBoundaryPolicy`, or `PermissionsBoundary` with `gitsync.policyArn`). A new kind of resource in a project's template needs its actions here first. A stack that exists already keeps its resources: give it its role with `aws cloudformation update-stack --stack-name <stack> --use-previous-template --capabilities CAPABILITY_IAM --role-arn <its deploy role>` (the change set has no changes), then add its link and sync configuration (as `webjars-file-service-prod`, 2026-12-31). A new stack is made the same way, by hand first, with `aws cloudformation create-stack --stack-name <stack> --template-body file://<its template from main> --capabilities CAPABILITY_IAM --role-arn <its deploy role>` before its sync configuration exists (as `partykidsonly-prod`, 2026-12-31): Git sync would otherwise make it itself, as its own role, which may only make change sets. The link needs the connector GitHub app to reach the repository (its installation's repository access, on GitHub).
- **Narrowing a stack's role:** a role without its boundary can't be changed by a role that requires it, so put the boundary here and on the project's roles first (merge that, and check its deploy), and narrow the role after. A stack's role can't take a boundary off (`iam:DeleteRolePermissionsBoundary`), so a stack update that fails after giving a role its first boundary can't roll that back: `aws cloudformation continue-update-rollback --stack-name <stack> --resources-to-skip <the role's logical id>`.
- **Checking a role against real deploys:** CloudTrail has every call a deploy made (`userIdentity.sessionContext.sessionIssuer.userName` is the role); `aws iam simulate-principal-policy` with each call's action and resource, and `iam:PermissionsBoundary` in the context for IAM calls, says whether the role allows it. That found the role handler's boundary reads and the bucket handler's reads on 2026-12-31.
- **Comments on pull requests** (`PullRequestComment`) can't be set by CloudFormation: each sync configuration keeps what the console set (on for `domains` and `cfn-extras-resource`, off for `riverofblood`).

## Managed Repos & Schedules

Every managed repo has one routine, `<repo name> maintenance`, that runs `.factory/MAINTENANCE.md` on the `JDK25` environment. These tables are the source of truth for which repos are managed and how often their routine runs. **Weekly is the default.** Move a repo to the daily table when it needs closer attention, for example a production service or a repo under active test. The Blood projects are daily because Blood releases often. Their times follow their dependencies, libraries first, so that a change reaches the projects that use it the same day.

After editing the tables, run [`factory-routines-sync.py`](factory-routines-sync.py). It reads both tables, fetches each routine by the id in the Routine column (the routines API `list` returns only the first 20 and ignores its cursor), and reports drift:
- a missing routine (one is created only once the repo's factory files are on its default branch)
- the wrong schedule, which also covers moving a repo between weekly and daily
- the wrong name, prompt, environment or notifications (email only)
- attached connectors, or a disabled routine
- routines for repos that aren't listed, which it leaves alone

It only reports by default. `--apply` creates or updates routines to match the tables, writes a new routine's id into its row, then checks again. Leave the Routine cell empty for a new repo; never copy an id between rows. It never deletes a routine. Times are America/Denver. Cron is stored in UTC, so re-run `--apply` after each daylight-saving change to keep the local times right.

### Managed repos (updated daily)

| Repo | Time (America/Denver) | Routine |
|---|---|---|
| `jamesward/ai4jvm` | 09:07 | `trig_01FtHoNd7padgAc6chZwGdGH` |
| `jamesward/blood-testcontainers` | 05:37 | `trig_018oe9rRrrwVBV4t4nBZy1cG` |
| `jamesward/blood-html` | 05:42 | `trig_017wZtRXXhwGMrRGgjDAcmNm` |
| `jamesward/blood-solid` | 05:47 | `trig_01MNom7iH9aY6GpAA6UHTF7r` |
| `jamesward/buildpack-blood` | 05:52 | `trig_01DEAGrJ4BcKipmRre94fxSD` |
| `jamesward/blood-smtp` | 06:02 | `trig_0133qC6taHUHWyjbM3djHevB` |
| `jamesward/blood-jwt` | 06:07 | `trig_01Juj5TmzL59cyhSfeviefZu` |
| `jamesward/blood-fetch` | 06:12 | `trig_01Lhj8g6LypuNnDb46eynGie` |
| `jamesward/blood-feed` | 06:17 | `trig_01CEhemh8RJWw2sMuac8LAxb` |
| `jamesward/blood-open-responses` | 06:22 | `trig_01H2EKJPrDzqyDjboxUzp3jn` |
| `jamesward/blood-githttp` | 06:27 | `trig_01FjxFiWy8i4tw1q9QpduS3g` |
| `jamesward/bloodstain` | 06:32 | `trig_01MBdV1b6qAptHCeBGs9DNVk` |
| `jamesward/bloodletter` | 06:37 | `trig_01Fr1hm9ysCcJJQumYFQpDH2` |
| `jamesward/blood-in-blood` | 06:42 | `trig_019jZFkNw2Kb6dUYfLq8rCF5` |
| `jamesward/blood-s3` | 06:47 | `trig_01MjWMHXyU3XBygJBbS4exEU` |
| `jamesward/blood-mcp` | 06:52 | `trig_018X69Qsdr3kzAgF43wb3iTB` |
| `jamesward/blood-signin` | 06:57 | `trig_01R3EysdPD2kzR8r9uj26nNu` |
| `jamesward/blood-web` | 07:02 | `trig_01GSF24q1Lx657q53BG9HqHM` |
| `jamesward/blood-tailwind` | 07:07 | `trig_01WdRPsaxunyvb4cvtyMb3XV` |
| `jamesward/ghskills` | 07:12 | `trig_01E1UhkdsGY45nCUR88bGDtH` |
| `jamesward/rss2mcp` | 07:17 | `trig_01BWxj34qxE228LxPwW9MTjp` |
| `jamesward/hey3d` | 07:22 | `trig_013LwbQmMZ2F4mihG7vDPXz6` |
| `jamesward/rpms` | 07:27 | `trig_01D7E3GzxhNXwr5A26FA8pfm` |
| `MindviewLLC/riverofblood` | 07:32 | `trig_01E8wHgh2hcu8i42Kz9AiBXw` |
| `jamesward/partykidsonly` | 07:37 | `trig_01WNsk53HAVWEVuBHY15qJ8u` |
| `jamesward/glacierlilyhoa` | 07:42 | `trig_014EzVcMKUJrUJyHQcQKKZdJ` |

### Managed repos (weekly, default)

| Repo | Day | Time (America/Denver) | Routine |
|---|---|---|---|
| `jamesward/cimdnow` | Mon | 06:07 | `trig_017ceRKyFqxt5Bdg7AZx4MSi` |
| `jamesward/evals-demo` | Tue | 06:07 | `trig_01KJiZbz3s79JdZCStvmFHkW` |
| `jamesward/hello-zio-bedrock` | Wed | 06:07 | `trig_012ciycBPmMMB7mA1MHFWanu` |
| `jamesward/hello-zio-http` | Thu | 06:07 | `trig_01SPY7Zw8aARTuQx29xwVyFZ` |
| `jamesward/hello-zio-mcp` | Fri | 06:07 | `trig_01SeFGuH1odTGC5KyaWJ1oak` |
| `jamesward/hello-zio-typesafe-ai` | Mon | 06:17 | `trig_01DSKfoetJzLVFYRkea9PGkK` |
| `jamesward/jev-llm-c4` | Tue | 06:17 | `trig_01Kk7rN2xfEQZ8Z9RRkMSXzU` |
| `jamesward/jevlm` | Wed | 06:17 | `trig_014mdtwSnD7rwhc2V4Y5776C` |
| `jamesward/json-paste` | Thu | 06:17 | `trig_01E264FBCwMsUogtU2QdMXHN` |
| `jamesward/sbt-reload` | Mon | 06:27 | `trig_01EgRxaWB4NrEFqDNX6xGNd7` |
| `jamesward/sbt-sass` | Tue | 06:27 | `trig_01NSc4mKG4sXe3uUwLLer5Mv` |
| `jamesward/sbt-tdepver` | Wed | 06:27 | `trig_01AF4H87AquwQAepJUDWHYN1` |
| `jamesward/zio-bedrock` | Thu | 06:27 | `trig_01PvBPG39EyvrjVHi8sXHZSj` |
| `jamesward/zio-evals` | Fri | 06:27 | `trig_017HvSe3wYQ6XFAx5gjPqmEi` |
| `jamesward/zio-git` | Mon | 06:37 | `trig_01PTC5VWi3kxB95f5cSYSjvM` |
| `jamesward/zio-http-guard` | Tue | 06:37 | `trig_01RfJLrdtmNYHQbWwKbhErow` |
| `jamesward/zio-http-mcp` | Wed | 06:37 | `trig_01QKdyXLkSSGPRuTKrQPwSkh` |
| `jamesward/zio-decisions` | Thu | 06:37 | `trig_01R4euodXkJ9ngzqBKomuhy3` |
| `jamesward/zio-acp` | Wed | 07:37 | `trig_01KRekNBzKW5Ks2NSA1Gt8La` |
| `jamesward/zio-auth-server` | Fri | 06:47 | `trig_014emdrzR3Ze26QbnyPRhMto` |
| `jamesward/javadoccentral` | Tue | 06:57 | `trig_015gFmnB5JMkaq6p3BGx7LwM` |
| `jamesward/zio-mavencentral` | Wed | 06:57 | `trig_01R8SF1ciT7FGtmFsNi1gRJV` |
| `jamesward/hello-spring-ai-bedrock` | Fri | 06:57 | `trig_01XQvq7iqTV3hXCod3eXWHij` |
| `skillsjars/skillsjars` | Fri | 06:37 | `trig_01BJxuujQNczmayem2HYCRVb` |
| `skillsjars/skillsjars-sbt-plugin` | Mon | 06:47 | `trig_01QXX7eMu84C4SmAKGGkFVS3` |
| `skillsjars/skillsjars-gradle-plugin` | Tue | 07:07 | `trig_01CeDWwecFZp6JnCo8S8tVCd` |
| `skillsjars/skillsjars-maven-plugin` | Wed | 07:07 | `trig_01VgzqFH6WP5qeMBnWSrcFFf` |
| `skillsjars/skillsjars-example-spring-ai` | Thu | 07:07 | `trig_01ApVieaP8rfgPxC95GWUSwA` |
| `webjars/sbt-webjars` | Tue | 06:47 | `trig_01KJicXFw9usuKRGqPJbZmxb` |
| `webjars/webjars` | Wed | 06:47 | `trig_0129h28dMtfdoGpjCShqSAW4` |
| `webjars/webjars-file-service` | Thu | 06:47 | `trig_01FHbSrPMoVr1THjuu7yUyWC` |
| `webjars/webjars-locator-lite` | Thu | 06:57 | `trig_01Q2pMzUC7gDg1RG8NEzDVd2` |
| `EffectOrientedProgramming/toolbook` | Mon | 06:57 | `trig_014ivo7aeT7zKQerQrHKqQpy` |
| `MindviewLLC/podcast` | Mon | 09:07 | `trig_01LkjfDGz34nWNFaESCHt5WJ` |
| `jamesward/agent-integration-demo` | Mon | 07:07 | `trig_0185qVQ7U4Qx2geqfmxMN5vK` |
| `jamesward/hello-spring-ai-agentcore` | Fri | 07:07 | `trig_01MHuEZ2Dydx4KJyCRCPfJaF` |
| `jamesward/hello-spring-mcp-server` | Mon | 07:17 | `trig_019UyKcDaELqVzUSfqpXL8Aj` |
| `jamesward/mcp-apps-demo` | Tue | 07:17 | `trig_01C8kZmDtkafRnwmxHdb4njS` |
| `jamesward/spring-ai-mcp-demo` | Wed | 07:17 | `trig_019Lys9aGEZiztQSSQLhcVPA` |
| `jamesward/login-jamesward-dev` | Thu | 07:17 | `trig_011TWmHUb8RF1erf4n8Jk53T` |
| `webjars/webjars-locator` | Fri | 07:17 | `trig_01XMEwZic2oTRBx1wuYb1BoR` |
| `webjars/webjars-locator-core` | Mon | 07:27 | `trig_015oFBdU7npQ6HpdkLPRRQch` |
| `jamesward/cfn-pkl-extras` | Tue | 07:27 | `trig_01EtjTMoEEM3A7mDVT2svqgx` |
| `jamesward/pklgha` | Wed | 07:27 | `trig_01RPBKeF8x8DcuCuVKYH1kqL` |
| `jamesward/semver-as-a-service` | Thu | 07:27 | `trig_013cxpJ2DQDz4aiwdrkTYKJf` |
| `jamesward/exquisite_evals` | Fri | 07:27 | `trig_01Q61nxS5FSGcj5UoR4ny8bt` |
| `jamesward/buildpack-scala` | Mon | 07:37 | `trig_012EvnVwqqisTDC6UPE8P6pr` |
| `jamesward/buildpack-scala-native` | Tue | 07:37 | `trig_01Bwh85yjf4gHGvySvvdXGQG` |
| `jamesward/sbta` | Thu | 07:37 | `trig_01RfwYDrrxUNq3TxCCrXwnDq` |
| `jamesward/mcp` | Thu | 07:47 | `trig_014NDWM2SLFRkJVoK5eez8xD` |
| `jamesward/heroku-ops` | Fri | 07:37 | `trig_01FXYyJZ3coszdLK5mYH7EEt` |
| `jamesward/soness` | Fri | 07:47 | `trig_01DUjSTXVrNMWFKDTifENS2t` |
| `jamesward/sbt-local-deps` | Tue | 07:47 | `trig_01XcjtTgp7QDF8tPzuCoEGKC` |
| `jamesward/tailwind4s` | Wed | 07:47 | `trig_015nPRkHYDKR22kPdYDDwWYH` |
| `jamesward/kyo-gpui` | Mon | 07:47 | `trig_01XxFrLheVGhq7LZhz3xwBCv` |
| `jamesward/better-cache-action` | Tue | 07:57 | `trig_01DwqsU3gWRacxDZmhWC9rrD` |

## Registries & Production Identifiers

### Watched Heroku apps

The apps heroku-ops watches. This table is the source of truth: [`factory-heroku.py`](factory-heroku.py) gives each listed app a log drain and a webhook that point at heroku-ops, and removes them from apps that aren't listed. Probe is the path heroku-ops requests every minute. Empty until heroku-ops can receive the logs.

| App | Repo | URL | Probe |
|---|---|---|---|
| json-paste | jamesward/json-paste | https://json-paste.herokuapp.com | / |
| jw-heroku-ops | jamesward/heroku-ops | https://jw-heroku-ops-bd1ee276f8be.herokuapp.com | /health |
| javadocs | jamesward/javadoccentral | https://www.javadocs.dev | / |
| mcp-jamesward | jamesward/mcp | https://mcp.jamesward.com | /health |
| ghskills | jamesward/ghskills | https://ghskills.jamesward.dev | /health |
| rss2mcp | jamesward/rss2mcp | https://rss2mcp.jamesward.dev | /health |
| river-permit-management-system | jamesward/rpms | https://rpms.jamesward.dev | /health |
| hey3d | jamesward/hey3d | https://www.hey3d.dev | /health |
| riverofblood | MindviewLLC/riverofblood | https://riverofblood.happypathprogramming.com | /health |
| partykidsonly | jamesward/partykidsonly | https://partykidsonly-58dd57f6edb4.herokuapp.com | / |
| glacierlilyhoa | jamesward/glacierlilyhoa | https://www.glacierlilyhoa.com | /health |
| cimdapp | jamesward/cimdnow | https://www.cimd.now | / |
| jev-llm-c4 | jamesward/jev-llm-c4 | https://jev-llm-c4.jamesward.dev | / |
| login-jamesward-dev | jamesward/login-jamesward-dev | https://login.jamesward.dev | / |
| mcp-apps-demo | jamesward/mcp-apps-demo | https://mcp-demo.jamesward.com | / |
| mcp-sample | jamesward/hello-spring-mcp-server | https://mcp-test.jamesward.com | / |
| mytoolbook-api | EffectOrientedProgramming/toolbook | https://api.mytoolbook.ai | / |
| mytoolbook-login | EffectOrientedProgramming/toolbook | https://login.mytoolbook.ai | / |
| mytoolbook-mcp | EffectOrientedProgramming/toolbook | https://mcp.mytoolbook.ai | / |
| mytoolbook-www | EffectOrientedProgramming/toolbook | https://www.mytoolbook.ai | / |
| semver-as-a-service | jamesward/semver-as-a-service | https://semver.webjars.org | / |
| skillsjars | skillsjars/skillsjars | https://www.skillsjars.com | / |
| webjars | webjars/webjars | https://www.webjars.org | / |
| webjars-file-service | webjars/webjars-file-service | https://webjars-file-service.herokuapp.com | / |

### Production infrastructure (Heroku)

What each favorited Heroku app runs on (checked 2026-11-02 with `heroku apps:info -a <app> --json` and `heroku domains -a <app>`; all in the personal account, region `us`, stack `heroku-26` unless noted). Agents treat the dyno types and add-on plans as fixed constraints: they fix a problem inside them and never change them (DESIGN.md 10). Refresh the table when you change an app's infrastructure.

| App | Repo | Dynos | Add-ons (service:plan) | Custom domains |
|---|---|---|---|---|
| `cimdapp` | `jamesward/cimdnow` | web Eco ×1 | none | cimd.now, www.cimd.now |
| `ghskills` | `jamesward/ghskills` | web Basic ×1 | none | ghskills.jamesward.dev |
| `javadocs` | `jamesward/javadoccentral` | web Standard-2X ×1 | heroku-inference:claude-opus-4-5, heroku-redis:premium-1, logtail:freelancer | www.javadocs.dev |
| `jev-llm-c4` | `jamesward/jev-llm-c4` | web Eco ×1 | none | jev-llm-c4.jamesward.dev |
| `json-paste` | `jamesward/json-paste` | web Eco ×1 | none | none |
| `jw-heroku-ops` | `jamesward/heroku-ops` | web Standard-1X ×1 | none | none |
| `login-jamesward-dev` | `jamesward/login-jamesward-dev` | web Eco ×1 | none | login.jamesward.dev |
| `mcp-apps-demo` | `jamesward/mcp-apps-demo` | web Eco ×1 | none | mcp-demo.jamesward.com |
| `mcp-jamesward` | `jamesward/mcp` | web Eco ×1 | none | mcp.jamesward.com, skills.jamesward.com |
| `mcp-sample` | `jamesward/hello-spring-mcp-server` | web Eco ×1 | none | mcp-test.jamesward.com |
| `mytoolbook-api` | `EffectOrientedProgramming/toolbook` | web Basic ×1 | heroku-postgresql:essential-0, logtail:free, mailgun:starter | api.mytoolbook.ai |
| `mytoolbook-login` | `EffectOrientedProgramming/toolbook` | web Basic ×1 | logtail:free | login.mytoolbook.ai |
| `mytoolbook-mcp` | `EffectOrientedProgramming/toolbook` | web Basic ×1 | logtail:free | mcp.mytoolbook.ai, mcp.effectorientedprogramming.com, mcp.bootifulspringai.com |
| `mytoolbook-proxy` | `EffectOrientedProgramming/toolbook` | web Eco ×1 | none | proxy.mytoolbook.ai |
| `mytoolbook-www` | `EffectOrientedProgramming/toolbook` | web Basic ×1 | logtail:free | www.mytoolbook.ai |
| `river-permit-management-system` | `jamesward/rpms` | web Eco ×1 (2026-12-27, from its `AGENTS.md`) | heroku-postgresql:essential-0 | rpms.jamesward.dev |
| `hey3d` | `jamesward/hey3d` | web Standard-1X ×1 (2026-12-27) | heroku-postgresql:essential-0 | www.hey3d.dev |
| `riverofblood` | `MindviewLLC/riverofblood` | web Basic ×1 (2026-12-31) | heroku-postgresql:essential-0 | riverofblood.happypathprogramming.com (happypathprogramming.com/record reaches it through the site's CloudFront) |
| `partykidsonly` | `jamesward/partykidsonly` | web Basic ×1 (2027-01-01) | heroku-postgresql:essential-0 | none |
| `glacierlilyhoa` | `jamesward/glacierlilyhoa` | web Eco ×1 (2027-01-02) | heroku-postgresql:essential-0 | www.glacierlilyhoa.com |
| `rss2mcp` | `jamesward/rss2mcp` | web Basic ×1 | none | rss2mcp.jamesward.dev |
| `semver-as-a-service` | `jamesward/semver-as-a-service` | web Eco ×1 | none | semver.webjars.org |
| `skillsjars` | `skillsjars/skillsjars` | web Basic ×1 | heroku-inference:standard | www.skillsjars.com |
| `teamchimbo` | unknown | web Eco ×1 (stack `cedar-14`) | none | www.teamchimbo.com |
| `webjars` | `webjars/webjars` | web Standard-2X ×1 | heroku-redis:premium-1 | www.webjars.org |
| `webjars-file-service` | `webjars/webjars-file-service` | web Standard-2X ×1 | none | none |

### Production service versions (Heroku, run locally)

Container images in tests track the production service they stand in for (zen-of-projects "Container images track production"), so routines never bump them. Check production from this machine, where the Heroku CLI is logged in (`heroku login`), and update the image plus the `AGENTS.md` note only when production changed:

```bash
heroku addons --app <app>              # which add-ons and plans
heroku redis:info --app <app>          # Key-Value Store (Valkey) version
heroku pg:info --app <app>             # Postgres version ("PG Version")
```

| Repo | Test image | Production service (checked 2026-10-01) |
|---|---|---|
| javadoccentral | `valkey/valkey:8.1.9` | Heroku Key-Value Store `redis-angular-97987` on `javadocs`: 8.1.9 |
| webjars | `valkey/valkey:8.1` | Heroku Key-Value Store `redis-deep-72942` on `webjars`: 8.1.9 |
| toolbook | `postgres:17.9-alpine` | Heroku Postgres on `mytoolbook-api`: 17.9 |
| riverofblood | `postgres:17-alpine` | Heroku Postgres on `riverofblood`: 18.6 (checked 2026-12-31) |
| partykidsonly | `postgres:18-alpine` | Heroku Postgres on `partykidsonly`: 18.6 (checked 2027-01-01) |
| glacierlilyhoa | `postgres:18-alpine` | Heroku Postgres on `glacierlilyhoa`: 18.6 (checked 2027-01-02) |

## Maintained Projects

### Agent Integration Demo

Source: https://github.com/jamesward/agent-integration-demo


### ai4jvm.com

Source: https://github.com/jamesward/ai4jvm
AWS Infra: https://github.com/jamesward/domains (`domains.pkl`, `["ai4jvm.com"] { staticSite { githubRepo = "jamesward/ai4jvm" } }`). Deploys on every push to `main`.


### better-cache-action

GitHub Action that caches sbt and Maven dependencies across dependency updates, saved only on the default branch, with Google's Maven Central mirror first. zen-of-projects ("Dependency cache in CI") has every sbt and Maven workflow use it as `jamesward/better-cache-action@v1`, and pklgha's sbt and Maven templates emit it. Releases are manual (tags `vX.Y.Z`, with `v1` moved to the newest), so the digest lists changes to `action.yml` and `better-cache.sh` since the last tag. `factory-sync.py` treats it as an `action` repo: the bootstrap, the `skills` MCP server, and `javadocs` for its test fixtures.

Source: https://github.com/jamesward/better-cache-action


### Blood libraries

James Ward's libraries for the Blood language (`anomalyco/blood`), fetched by each other and by rss2mcp, ghskills and hey3d as `.Git` dependencies (branch `main`, pinned by each user's `package.lock`). Where Blood has a package of its own for the same thing, the library only adds to it (zen-of-projects "Updating Blood"). Managed daily (zen-of-projects "Blood Projects").

- blood-testcontainers: Testcontainers for Blood, over Docker's Engine API. Source: https://github.com/jamesward/blood-testcontainers
- blood-jwt (package `jose`): what Blood's `pkg/jwt` lacks of JWS, JWT and JWK Sets. Source: https://github.com/jamesward/blood-jwt
- blood-fetch: fetching URLs with SSRF checks and limits, and a TLS 1.2 client for hosts without TLS 1.3. Source: https://github.com/jamesward/blood-fetch
- blood-html (package `whatwg`): adds to Blood's `pkg/html` a parser, text that matches jsoup's, cleaning, and templates checked when compiled. Source: https://github.com/jamesward/blood-html
- blood-feed: RSS and Atom parsing, matching Rome. Source: https://github.com/jamesward/blood-feed
- blood-mcp (package `mcpx`): adds to Blood's `pkg/mcp` and `pkg/jsonrpc` MCP over HTTP with sessions and auth, a client, Apps, Skills and Events, conformance-tested. Source: https://github.com/jamesward/blood-mcp
- blood-githttp (package `githttp`): adds to Blood's `pkg/git` a read-only client for git's smart HTTP protocol v2, which reads one directory of a commit and nothing else; its `testing/` package serves repositories with `git upload-pack` for tests. Source: https://github.com/jamesward/blood-githttp
- blood-solid (packages `solid`, `flat`, `stl` and `threemf`): solid modeling for 3D printing, with polygons and the STL and 3MF formats. Source: https://github.com/jamesward/blood-solid
- bloodletter: a slicer, from STL to G-code, also as WebAssembly for the browser. Source: https://github.com/jamesward/bloodletter
- bloodstain: source code as highlighted HTML. Source: https://github.com/jamesward/bloodstain
- blood-s3 (packages `bucket` and `bucket.floci`): adds to Blood's `s3.sigv4` an S3 client (objects, browser POST upload forms, multipart uploads, emulator admin) with memory layers, and a Floci helper for tests. Used by riverofblood and partykidsonly. Source: https://github.com/jamesward/blood-s3
- blood-signin (package `signin`): passwordless email sign-in for Blood servers: the pages, mail with a link and a code through blood-smtp, sessions and limits, over the app's `sql.Db`. Source: https://github.com/jamesward/blood-signin
- blood-web (packages `web`, `web.runtime` and `web.js`): a fork of `anomalyco/blood-web`, the web framework for Blood, with what hey3d needs beside upstream's (browser Web Workers, wheel events, leaving for other apps' schemes); its default branch is `dev`, and its routine merges upstream's. Source: https://github.com/jamesward/blood-web
- blood-tailwind (package `tailwind`): Tailwind CSS 4's compiler ported to Blood, so a deriver checks classes and generates their CSS when a program compiles, byte for byte against Tailwind's own output, also in blood-html templates (it depends on blood-html). Its golden fixtures are regenerated with Node from the `tailwindcss` npm package and Lightning CSS when Tailwind is updated. Source: https://github.com/jamesward/blood-tailwind
- blood-smtp (package `smtp`): sending email over SMTP with TLS from the first byte, HTML from blood-html templates, and an outbox. Used by hey3d and rpms. Source: https://github.com/jamesward/blood-smtp
- blood-open-responses (package `openresponses`): an Open Responses client and server for models of any provider. Source: https://github.com/jamesward/blood-open-responses
- blood-in-blood (package `inblood`): runs untrusted Blood in the compiler's interpreter, as a Blood package and a WebAssembly module. It builds inside a clone of the compiler's repository, whose release tag `build.sh` pins, and `open.sh` changes private parts of the compiler there, so any release can break it. A build needs about 16 GB of memory. hey3d pins a commit of it and builds it into the engine that runs its models. Source: https://github.com/jamesward/blood-in-blood


### Blood programs

rss2mcp, ghskills, rpms, hey3d, riverofblood, partykidsonly and glacierlilyhoa are in production ("Watched Heroku apps").

- hey3d (was blood-cad): a web app for hey3d.dev where an AI agent, over MCP or in the page, makes 3D models for printing. A private repo. Live at https://www.hey3d.dev/ (Heroku app `hey3d`). Its tests need Docker, and its `setup.sh` builds an engine that takes about 10 minutes and 16 GB. Source: https://github.com/jamesward/hey3d
- riverofblood: the Happy Path Programming podcast's recorder: a Windows app for the hosts, a web app for the guests, and the server between them. A private repo. Live at https://happypathprogramming.com/record (Heroku app `riverofblood`, through the site's CloudFront). Its tests need Docker. Source: https://github.com/MindviewLLC/riverofblood (local: `~/projects/riverofblood`)
- partykidsonly (package `pko`): PartyKidsOnly, a private video site for a family and its friends, where kids build games with an AI agent that runs in blood-in-blood. A private repo. Live on the Heroku app `partykidsonly` (no custom domain yet), its bucket and Bedrock access in the `partykidsonly-prod` stack. Its tests need Docker, and its `engine/build.sh` builds an engine that takes about 12 minutes and 16 GB. Source: https://github.com/jamesward/partykidsonly (local: `~/projects/partykidsonly`)
- glacierlilyhoa: the website of Glacier Lily HOA, with public pages and an owners' section (users, the directory, documents) that users sign in to with blood-signin. A private repo. Live at https://www.glacierlilyhoa.com (Heroku app `glacierlilyhoa`), its bucket in the `glacierlilyhoa-prod` stack. Its tests need Docker. Source: https://github.com/jamesward/glacierlilyhoa (local: `~/projects/glacierlilyhoa`)


### cfn-extras-resource

CloudFormation Extras Resource

Source: https://github.com/jamesward/cfn-extras-resource
S3 Bucket: s3://cfn-extras-resource
Replaces (archived): https://github.com/jamesward/cfn-domain-resource (now the Domain resource) and https://github.com/jamesward/cfn-connectionlookup-resource (now the Connection lookup resource)


### cimd.now

Enable CIMD testing

Source: https://github.com/jamesward/cimdnow (local: `~/projects/cimdtest`)
Heroku App: cimdapp


### CloudFormation Pkl Extras

Source: https://github.com/jamesward/cfn-pkl-extras


### EasyRacer

Examples of structured concurrency

Source: https://github.com/jamesward/easyracer
Container: ghcr.io/jamesward/easyracer:latest


### Exquisite Evals

Spring AI evals demo (Kotlin, Gradle): agents with different tool sets work out an unfamiliar Java library's API, graded by code checks, an LLM judge and Jev. Slides on GitHub Pages.

Source: https://github.com/jamesward/exquisite_evals
Slides: https://jamesward.github.io/exquisite_evals/


### evals-demo

Sample A/B agent eval built on zio-evals

Source: https://github.com/jamesward/evals-demo


### ghskills

MCP server, in Blood, that serves the Agent Skills in the `skills/` directory of any public GitHub repository, at `/owner/repo` or `/owner/repo/<branch or tag>`, reading GitHub with blood-githttp (no `git` at run time). Live at https://ghskills.jamesward.dev/. The factory's `blood-skill` server is ghskills serving `anomalyco/blood` at a release tag.

Source: https://github.com/jamesward/ghskills
Heroku App: ghskills


### Happy Path Programming

Source: https://github.com/MindviewLLC/podcast
AWS Infra: https://github.com/jamesward/domains


### hello-spring-ai-agentcore

Source: https://github.com/jamesward/hello-spring-ai-agentcore


### hello-spring-ai-bedrock

Minimal Spring AI Bedrock example

Source: https://github.com/jamesward/hello-spring-ai-bedrock


### hello-zio-http

Small sample of ZIO HTTP

Source: https://github.com/jamesward/hello-zio-http


### Heroku Buildpack Blood

Builds Blood apps on Heroku and ships only the executable; rss2mcp uses it. Managed daily (zen-of-projects "Heroku Buildpack Projects": `bin/` changes need a human, because every app builds with `main`).

Source: https://github.com/jamesward/buildpack-blood


### Heroku Buildpack Scala

Used by every factory Scala server on Heroku. Adds `-XX:+ExitOnOutOfMemoryError` to `JAVA_TOOL_OPTIONS` at dyno start. Its native image mode (apps using sbt-native-image) builds mcp-jamesward. Managed weekly (zen-of-projects "Heroku Buildpack Projects": `bin/` changes need a human, because every app builds with `main`).

Source: https://github.com/jamesward/buildpack-scala


### Heroku Buildpack Scala Native

Used by cimdapp. Managed weekly (zen-of-projects "Heroku Buildpack Projects": `bin/` changes need a human, because every app builds with `main`).

Source: https://github.com/jamesward/buildpack-scala-native


### heroku-ops

The factory's production watcher: it watches the Heroku apps in this file and handles their incidents within risk rules (DESIGN.md 10-12; plan in TODO.md). A Scala/ZIO server on Heroku.

Heroku App: jw-heroku-ops
URL: https://jw-heroku-ops-bd1ee276f8be.herokuapp.com

Source: https://github.com/jamesward/heroku-ops


### James Ward Agent Skills

Source: https://github.com/jamesward/skills
Maven Central: com.jamesward:skills


### James Ward Domains & Websites

Pkl CloudFormation IaC for domains & websites on AWS

Source: https://github.com/jamesward/domains


### Jev demos

Scala 3 / ZIO HTTP servers showing Jev (TypeSafe AI)

#### Jev Word Stream

Source: https://github.com/jamesward/jevlm

#### Jev vs LLM Connect Four

Source: https://github.com/jamesward/jev-llm-c4


### jamesward.com

Source: https://github.com/jamesward/jamesward
AWS Infra: https://github.com/jamesward/domains


### javadocs.dev

Website & MCP for Java/Kotlin/Scala docs

Source: https://github.com/jamesward/javadoccentral
Heroku App: javadocs


### json-paste.herokuapp.com

Source: https://github.com/jamesward/json-paste
Heroku App: json-paste


### Leanpub GitHub Actions

Source: https://github.com/jamesward/leanpub-actions


### presos.jamesward.com

Presentation slides, one git submodule per talk (for example `jamesward/agent_skills`)

Source: https://github.com/jamesward/presos.jamesward.com
Hosting: GitHub Pages (`CNAME` presos.jamesward.com)


### login.jamesward.dev

Demo IDP

Source: https://github.com/jamesward/login-jamesward-dev
Heroku App: login-jamesward-dev


### mcp-demo.jamesward.com

Source: https://github.com/jamesward/mcp-apps-demo
Heroku App: mcp-apps-demo


### mcp-test.jamesward.com

Source: https://github.com/jamesward/hello-spring-mcp-server
Heroku App: mcp-sample


### mcp.jamesward.com

James Ward's MCP server: serves the Skills from `jamesward/skills` `main` (checked every minute) to every managed repo (DESIGN.md 16). A Scala/ZIO server on Heroku, deployed as a GraalVM native binary through buildpack-scala's native image mode.

Source: https://github.com/jamesward/mcp
Heroku App: mcp-jamesward


### mytoolbook.ai

ToolBooks

Source: https://github.com/EffectOrientedProgramming/toolbook
Heroku Apps:
- mytoolbook-api (private via API PSK) api.mytoolbook.ai
- mytoolbook-login login.mytoolbook.ai
- mytoolbook-mcp mcp.mytoolbook.ai
- mytoolbook-proxy proxy.mytoolbook.ai
- mytoolbook-www www.mytoolbook.ai


### Pkl GitHub Actions

Source: https://github.com/jamesward/pklgha


### River permits (rpms)

Web app, in Blood, where people propose river trips, join each other's, and get an email when a launch that fits opens on recreation.gov. A private repo. Live at https://rpms.jamesward.dev/. Postgres for the data, Google Workspace for the mail. Its tests need Docker.

Source: https://github.com/jamesward/rpms
Heroku App: river-permit-management-system


### rss2mcp

MCP server that serves new RSS and Atom feed items as MCP Events (`feed.item.published`, webhook, push and poll delivery), on zio-http-mcp. Live at https://rss2mcp.jamesward.dev/ (ChatGPT: set up watches in Dot). One dyno, by design: webhook subscriptions are in memory, so a second dyno would deliver twice.

Source: https://github.com/jamesward/rss2mcp
Heroku App: rss2mcp


### sbta

sbt launcher with an MCP server (replaces sbt-mcp): every managed sbt repo commits its `sbta`/`sbta.bat` from the latest release, and its MCP server is `sbta` (`./sbta --mcp`). Releases are GitHub releases only (tag `vX.Y.Z`); `factory-sync.py` copies the latest release's scripts into the managed repos.

Source: https://github.com/jamesward/sbta


### sbt-reload

Source: https://github.com/jamesward/sbt-reload
Maven Central: com.jamesward:sbt-reload_sbt2_3


### sbt-sass

Source: https://github.com/jamesward/sbt-sass
Maven Central: com.jamesward:sbt-sass_sbt2_3 (sbt 2), com.jamesward:sbt-sass_2.12_1.0 (sbt 1)


### sbt-tdepver

Pin explicit dependency versions to the version supplied by a transitive dependency

Source: https://github.com/jamesward/sbt-tdepver
Maven Central: com.jamesward:sbt-tdepver_sbt2_3


### sbt-local-deps

Use sibling checkouts listed in a gitignored `.local-deps` instead of released library dependencies (sbt 2)

Source: https://github.com/jamesward/sbt-local-deps
Maven Central: com.jamesward:sbt-local-deps_sbt2_3


### tailwind4s

Type-safe Tailwind CSS 4 for Scala 3: the `tw"…"` macro checks classes against the project's theme when they compile, and an sbt 2 plugin compiles the CSS they use with Tailwind's own compiler in GraalJS

Source: https://github.com/jamesward/tailwind4s
Maven Central: com.jamesward:tailwind4s_3, com.jamesward:sbt-tailwind4s_sbt2_3


### kyo-gpui

Scala Native libraries that render kyo UIs in native GPUI windows: kyo-gpui (a kyo-ui backend) and kyo-gpui-kit (gpui-component widgets), over a Rust shim

Source: https://github.com/jamesward/kyo-gpui


### SkillsJars

Agent Skills in JARs

#### www.skillsjars.com

Source: https://github.com/skillsjars/skillsjars
Heroku App: skillsjars

#### SkillsJars Gradle Plugin

https://github.com/skillsjars/skillsjars-gradle-plugin

#### SkillsJars Maven Plugin

https://github.com/skillsjars/skillsjars-maven-plugin

#### SkillsJars sbt Plugin

https://github.com/skillsjars/skillsjars-sbt-plugin
Maven Central: com.skillsjars:skillsjars-sbt-plugin_sbt2_3 (sbt 2), com.skillsjars:skillsjars-sbt-plugin_2.12_1.0 (sbt 1)

#### SkillsJars Spring Example

https://github.com/skillsjars/skillsjars-example-spring-ai


### soness

System One Harness: an ACP agent (Jev orchestrates the session's MCP tools, a Bedrock LLM writes the arguments and replies), released as a native executable on GitHub releases (tag `vX.Y.Z`). Depends on zio-acp, zio-bedrock, zio-http-mcp, zio-decisions and (tests) zio-evals.

Source: https://github.com/jamesward/soness


### Spring AI MCP Demo

Source: https://github.com/jamesward/spring-ai-mcp-demo


### WebJars

#### webjars.org

Search & Deploy WebJars

Source: https://github.com/webjars/webjars
Heroku App: webjars

#### WebJars CDN

Serves https://www.jsdelivr.com/ WebJar Contents

Source: https://github.com/webjars/webjars-file-service
Heroku App: webjars-file-service

#### Classic WebJars Builds

Old Classic WebJars each had a GitHub repo in: https://github.com/webjars
The new Classic WebJars have metadata in: https://github.com/webjars/webjars-classic

#### Legacy WebJars Locator

https://github.com/webjars/webjars-locator
https://github.com/webjars/webjars-locator-core

#### Lite WebJars Locator

https://github.com/webjars/webjars-locator-lite

#### WebJars sbt Plugin

https://github.com/webjars/sbt-webjars

#### semver.webjars.org

Uses the Node SemVer Library to resolve version range things for WebJars

Source: https://github.com/jamesward/semver-as-a-service
Heroku App: semver-as-a-service (Node.js, no add-ons; GitHub auto-deploys `main`)
URL: https://semver.webjars.org


### zio-acp

ZIO library for the Agent Client Protocol (ACP) v1, for building ACP agents and clients

Source: https://github.com/jamesward/zio-acp
Maven Central: com.jamesward:zio-acp_3


### zio-auth-server

ZIO HTTP OAuth 2.1 authorization server with email sign-in, for MCP servers and web apps

Source: https://github.com/jamesward/zio-auth-server
Maven Central: com.jamesward:zio-auth-server_3, com.jamesward:zio-auth-server-magnum_3


### zio-bedrock

ZIO Bedrock Library (successor to the archived https://github.com/jamesward/zio-bedrock-converse)

Source: https://github.com/jamesward/zio-bedrock
Maven Central: com.jamesward:zio-bedrock_3

#### Hello ZIO Bedrock

Source: https://github.com/jamesward/hello-zio-bedrock


### zio-decisions

ZIO decision-model library (provider-neutral; TypeSafe AI's Jev and OpenAI's Decisions API). Successor to zio-typesafe-ai.

Source: https://github.com/jamesward/zio-decisions
Maven Central: com.jamesward:zio-decisions_3

#### hello-zio-typesafe-ai

Source: https://github.com/jamesward/hello-zio-typesafe-ai


### zio-evals

ZIO Agent Evals Library

Source: https://github.com/jamesward/zio-evals
Maven Central: com.jamesward:zio-evals_3


### zio-git

Minimal ZIO Git Library

Source: https://github.com/jamesward/zio-git
Maven Central: com.jamesward:zio-git_3


### zio-http-guard

Abuse protection middleware for ZIO HTTP

Source: https://github.com/jamesward/zio-http-guard
Maven Central: com.jamesward:zio-http-guard_3


### zio-http-mcp

ZIO HTTP MCP library

Source: https://github.com/jamesward/zio-http-mcp
Maven Central: com.jamesward:zio-http-mcp_3

Requires human review:
- Changes to the end-user/developer facing interfaces/APIs

#### hello-zio-mcp

Small sample of ZIO HTTP MCP

Source: https://github.com/jamesward/hello-zio-mcp


### zio-mavencentral

Read & deploy to Maven Central

Source: https://github.com/jamesward/zio-mavencentral
Maven Central: com.jamesward:zio-mavencentral_3


## No Longer Maintained

Projects that left the factory. They keep their entries for reference, but have no routine and aren't checked by the factory scripts.

### Bootiful Spring AI Book & MCP

In progress book with Josh Long about Spring AI. MCP server for the book with IDP.

Superseded by mytoolbook.ai (EffectOrientedProgramming/toolbook). Repos archived 2026-10-02.

#### mcp.bootifulspringai.com

Source: https://github.com/agentic-spring-ai-book/mcp-server
Heroku App: spring-ai-mcp

#### login.bootifulspringai.com

Source: https://github.com/agentic-spring-ai-book/login-server
Heroku App: spring-ai-login


### Effect Oriented Programming Book & MCP

Book & MCP about Effect Oriented Programming

Superseded by mytoolbook.ai (EffectOrientedProgramming/toolbook). Repos archived 2026-10-02.

#### login.effectorientedprogramming.com

Source: https://github.com/EffectOrientedProgramming/login
Heroku App: eop-login

#### mcp.effectorientedprogramming.com

Source: https://github.com/EffectOrientedProgramming/mcp
Heroku App: eop-mcp


### zio-typesafe-ai

ZIO TypeSafe AI library, replaced by zio-decisions (2026-11-02; its README says so). Not maintained: no routine (its `zio-typesafe-ai maintenance` routine, `trig_01T1YEe5fcQWSVUFDYLhj5R5`, is disabled), and the factory scripts ignore it. Releases up to 0.1.0 stay on Maven Central.

Source: https://github.com/jamesward/zio-typesafe-ai
Maven Central: com.jamesward:zio-typesafe-ai_3


### sbt-mcp

sbt plugin with an MCP server, replaced by sbta (2026-10-17). Not maintained: no routine (its `sbt-mcp maintenance` routine, `trig_01225Q5bDreRDz21kP46AY2n`, is disabled), and the factory scripts ignore it. Releases up to 0.1.8 stay on Maven Central.

Source: https://github.com/jamesward/sbt-mcp
Maven Central: com.jamesward:sbt-mcp_sbt2_3
