#!/usr/bin/env python3
"""Sync the factory's canonical files into every managed repo, without running any routine.

    ./factory-sync.py                  # report drift only (dry run)
    ./factory-sync.py --apply          # open/update a 'Factory sync:' PR per drifted repo, merge after CI
    ./factory-sync.py --apply --no-merge  # open/update the PRs only (the daily routine): each repo's next
                                          # maintenance run merges its PR once CI passes, or run --apply
    ./factory-sync.py --list           # print the managed repos (for add_repo in a cloud session)
    ./factory-sync.py owner/repo ...   # limit to these repos
    ./factory-sync.py --digest         # only list open items that need the owner (see below); Mondays also last week's numbers
    ./factory-sync.py --digest --weekly  # the last week's numbers any day
    ./factory-sync.py --deploy-blood-skill  # report whether the newest Blood release has its blood SkillsJar
    ./factory-sync.py --deploy-blood-skill --apply  # and publish it if not (permanent, on Maven Central)

Managed repos are the ones in FACTORY.md's schedule tables. For each, the default branch is
compared with the canonical factory files:

  .factory/MAINTENANCE.md    the bootstrap in the zen-of-maintenance Skill at the jamesward/skills commit the
                             `skills` server serves; for CUSTOM_MAINTENANCE only the paragraphs its own file copies
                             from the bootstrap (matched by first line). While the released bootstrap still
                             extracts com.jamesward:skills (LEGACY_MARKER), NO_SKILLS_DEP and Node, buildpack
                             and GitHub Action repos get the variant that clones jamesward/skills instead
  skills MCP server          every repo, sites included: `skills`, https://mcp.jamesward.com/ (jamesward/skills main)
  blood-skill MCP server     Blood repos: SkillsJars' MCP server with the blood SkillsJar at the version of the
                             repo's `toolchain:` pin, if that version is published (else the published version
                             the URL had; a finding says it's missing)
  sbt repos                  sbta: `sbta`/`sbta.bat` from its latest release, no `sbt`/`sbt.bat`, no
                             sbt-mcp plugin/settings/bridge, the `sbta` MCP server, ./sbta in CI and
                             docs (factory_sbta.py; not for SBT_KEEP_LAUNCHER)
  .mcp.json                  the factory-owned server entry (sbta, or javadocs); others kept
  .claude/settings.json      those servers in enabledMcpjsonServers (+ the Skill fetch permission while the
                             legacy bootstrap is released, for the repos that clone; removed after); other
                             settings kept
  .kiro/settings/mcp.json    the factory-owned server entry; others kept
  heroku-ops MCP server      in .mcp.json, .kiro/settings/mcp.json and .claude/settings.json of the repos of the
                             watched Heroku apps (FACTORY.md's table); no credentials in the files
  LICENSE                    Apache 2.0 (this repo's LICENSE) in public repos that have no license file, except forks and
                             repos whose build or README declares another license: their maintenance routine adds
                             that one (zen-of-projects "License"). An existing license is never changed
  .github/dependabot.yml     must not exist
  .factory/skills/<skill>/SKILL.md  removed once jamesward/skills main has had that exact version of that Skill (a stale test copy)
  line endings               files stored as their .gitattributes say (no diff in a fresh clone)
  labels                     needs-human, incident, ci-red and factory-improvement must exist
  red CI on the default branch  an issue in that repo, labeled ci-red (not needs-human): the repo's
                             next maintenance run fixes it; closed once the branch is green
  AGENTS.md describing sbt-mcp  sbt repos: an issue in that repo listing the lines (factory_sbta.LEFTOVER) that
                             the bullet rewrite didn't catch; the repo's next maintenance run rewrites them;
                             closed once none are left

AGENTS.md and everything else are left to each repo's maintenance routine (only the factory-written MCP
bullet is rewritten). --apply commits to the
bot-owned branch claude/factory-sync, opens or updates one PR titled 'Factory sync: ...', and
squash-merges it once its CI checks have run and passed (not with --no-merge: the daily routine
uses it because auto mode denies its merges, so each repo's maintenance run merges the PR after CI,
or the owner runs --apply locally, which also merges sync PRs that are already open). A PR with no checks, or checks that
still fail after one re-run of the failed jobs, gets the needs-human label and a comment. A PR whose checks have passed is merged even when it carries
needs-human (the label is removed): it changes only factory-owned files, and routines add the label
when they can't merge. A PR whose checks are still running is left for the next run.
It never triggers a routine.

A full run (no owner/repo arguments) then checks findings: GitHub settings that differ
(factory-github-settings.py's check, which includes Dependabot alerts being on), repos the sync
failed on, "Factory sync:" PRs open more than 7 days, a skills server that isn't on main, and a blood SkillsJar that isn't published for the
newest Blood release or for a repo's toolchain pin. With --apply it keeps one needs-human issue per finding in
jamesward/projects (opened, updated, and closed once the finding is gone; left open when the run
couldn't check it); without --apply it prints what it would do.

Every run ends with a "Needs you" digest: the open PRs and issues labeled needs-human or
factory-improvement, or titled "Factory improvement:", in the managed repos plus jamesward/projects
and jamesward/skills; PRs that conflict with their base are marked as needing a rebase. The factory
opens them as the owner's own GitHub user, so GitHub never notifies the owner about them; the daily
routine's emailed reply carries this list instead. It reads each repo's issues endpoint (not the
search API), which works for the repos attached to a cloud session. Uses only git and `gh api` (REST), so it also works in cloud sessions.
"""
import concurrent.futures
import datetime as dt
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
FACTORY = HERE / "FACTORY.md"
sys.path.insert(0, str(HERE))
import factory_sbta  # noqa: E402

# sbt repos whose launcher and MCP setup the factory doesn't touch: sbta builds its own
# launchers (`./sbta sbtaInstall`).
SBT_KEEP_LAUNCHER = {"jamesward/sbta"}
BRANCH = "claude/factory-sync"
CHECK_WAIT_SECONDS = int(os.environ.get("FACTORY_SYNC_CHECK_WAIT", "1200"))

# Site repos with their own MAINTENANCE.md (not the Skill's bootstrap); their only MCP server is `skills`.
CUSTOM_MAINTENANCE = {"jamesward/ai4jvm", "MindviewLLC/podcast"}
# Repos that deliberately don't depend on com.jamesward:skills (see their AGENTS.md).
# Libraries released by hand whose dependents adopt changes only from a release: the digest lists
# changes under these paths since the newest tag with this prefix (pklgha's action defaults reach
# cfn-pkl-extras and easyracer only through a pklgha release).
MANUAL_RELEASES = {"jamesward/pklgha": ("pklgha@", ("src/",)),
                   # Workflows use it as @v1, so a change reaches them only once the owner tags it.
                   "jamesward/better-cache-action": ("v", ("action.yml", "better-cache.sh"))}

NO_SKILLS_DEP = {"skillsjars/skillsjars-gradle-plugin", "skillsjars/skillsjars-maven-plugin",
                 "skillsjars/skillsjars-example-spring-ai"}

JAVADOCS = {"type": "http", "url": "https://www.javadocs.dev/mcp"}

# Every repo's agents read the Skills from jamesward/mcp, which serves jamesward/skills main (zen-of-projects "Skills
# and MCP live in the project"). Blood repos also read the blood Skill, at the toolchain's version, from SkillsJars.
SKILLS_SERVER = "skills"
SKILLS_URL = "https://mcp.jamesward.com"
BLOOD_SERVER = "blood-skill"
SKILLSJARS = "https://www.skillsjars.com"
BLOOD_SKILL = "com.skillsjars:anomalyco__blood__blood"
BLOOD_ORG, BLOOD_REPO = "anomalyco", "blood"
BLOOD_DEPLOY_WAIT_SECONDS = 16 * 60  # SkillsJars gives up on a deploy after 15 minutes
BLOOD_DEPLOY_POLL_SECONDS = 15
SKILLS_POLL_GRACE = 150  # the skills server polls every minute

# Until the released bootstrap reads the Skills from the `skills` server, it extracts com.jamesward:skills, and the
# repos without a SkillsJars build get the variant that clones jamesward/skills (no_skills_bootstrap). Remove this
# transition, NO_SKILLS_DEP and FETCH_CMD once a release has the new bootstrap (TODO.md "Skills over MCP").
LEGACY_MARKER = "1. Update the Skills dependency, `com.jamesward:skills`"
# Cloud sessions' proxy refuses start.jamesward.com's redirect to the raw file (HTTP 403), but serves
# git clones of public repos, so routines read the Skill from a clone of jamesward/skills (same content).
FETCH_CMD = ("git clone -q --depth 1 https://github.com/jamesward/skills /tmp/jamesward-skills "
             "|| git -C /tmp/jamesward-skills pull -q")
OLD_FETCH_CMDS = ["mkdir -p /tmp/zen-of-projects && curl -fsSL --retry 5 --retry-delay 10 --retry-all-errors "
                  "https://start.jamesward.com -o /tmp/zen-of-projects/SKILL.md"]
SKILL_FILE = "/tmp/jamesward-skills/skills/zen-of-maintenance/SKILL.md"
PROJECTS_SKILL_FILE = "/tmp/jamesward-skills/skills/zen-of-projects/SKILL.md"
LABELS = [{"name": "needs-human", "color": "B60205",
           "description": "The maintenance routine needs a maintainer decision"},
          {"name": "incident", "color": "D93F0B",
           "description": "A production incident reported by heroku-ops"},
          {"name": "ci-red", "color": "E99695",
           "description": "The default branch's CI is failing; the next maintenance run fixes it first"},
          {"name": "factory-improvement", "color": "0E8A16",
           "description": "Proposed by a maintenance routine run; needs a maintainer to review"}]


def run(*cmd, cwd=None, check=True, input=None):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, input=input)
    if check and r.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd)}: {(r.stderr or r.stdout).strip()}")
    return r


def gh(path, method="GET", fields=None, check=True):
    cmd = ["gh", "api", "-X", method, path]
    data = None
    if fields is not None:
        cmd += ["--input", "-"]
        data = json.dumps(fields)
    for attempt in range(4):
        r = run(*cmd, check=False, input=data)
        if r.returncode == 0:
            return json.loads(r.stdout) if r.stdout.strip() else None
        err = (r.stderr or r.stdout).strip()
        if not re.search(r"HTTP 5\d\d|EOF|timeout|connection", err, re.I) or attempt == 3:
            if check:
                raise RuntimeError(f"gh api {method} {path}: {err}")
            return None
        time.sleep(5 * (attempt + 1))


# ---------- canonical content ----------

def managed_repos():
    md = FACTORY.read_text()
    start = md.index("### Managed repos (updated daily)")
    end = md.index("\n## ", start)
    return sorted(set(re.findall(r"^\| `([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)` \|", md[start:end], re.M)))


SKILLS_REPO = "https://github.com/jamesward/skills"
SKILL_PATH = "skills/zen-of-maintenance/SKILL.md"  # the Skill that holds the bootstrap


_served_commit = None


def served_skills_commit():
    """The jamesward/skills commit the `skills` server serves. Not simply main: the server is up to a minute behind it,
    and keeps the last good commit when main has a Skill it can't serve."""
    global _served_commit
    if _served_commit is None:
        health = json.loads(run("curl", "-fsS", "--retry", "3", "-m", "60", f"{SKILLS_URL}/health").stdout)
        if not re.fullmatch(r"[0-9a-f]{40}", health.get("commit") or ""):
            sys.exit(f"{SKILLS_URL}/health names no commit: {health}")
        _served_commit = health["commit"]
    return _served_commit


def skill_text():
    """The zen-of-maintenance Skill, which holds the bootstrap, at the commit the `skills` server serves, so a repo's
    bootstrap and the Skills its routine reads are from the same commit (FACTORY_SKILL_FILE overrides it, for testing
    a Skill change locally)."""
    if os.environ.get("FACTORY_SKILL_FILE"):
        return Path(os.environ["FACTORY_SKILL_FILE"]).read_text()
    commit = served_skills_commit()
    with tempfile.TemporaryDirectory() as t:
        run("git", "init", "-q", t)
        run("git", "fetch", "-q", "--depth", "1", SKILLS_REPO, commit, cwd=t)
        return run("git", "show", f"FETCH_HEAD:{SKILL_PATH}", cwd=t).stdout


TEST_SKILL_COPIES = ".factory/skills"  # .factory/skills/<skill>/SKILL.md
_skill_blobs = None


def published_skill_blobs():
    """{skill name: git blob ids of every version of skills/<skill>/SKILL.md up to the served commit}.
    A test copy differs from all of them until its change is merged, so it stays until then."""
    global _skill_blobs
    if _skill_blobs is None:
        _skill_blobs = {}
        with tempfile.TemporaryDirectory() as t:
            run("git", "clone", "-q", "--bare", SKILLS_REPO, t)
            out = run("git", "log", "--format=", "--raw", "--no-abbrev", "--no-renames", "-m", served_skills_commit(),
                      "--", "skills", cwd=t).stdout
            for l in out.splitlines():
                m = re.fullmatch(r":\S+ \S+ \S+ ([0-9a-f]{40}) \S+\tskills/([^/]+)/SKILL\.md", l)
                if m:
                    _skill_blobs.setdefault(m.group(2), set()).add(m.group(1))
    return _skill_blobs


def bootstrap():
    skill = skill_text()
    m = re.search(r"^````markdown\n(.*?)^````$", skill, re.S | re.M)
    if not m:
        sys.exit(f"no ````markdown bootstrap block in {SKILL_PATH}")
    return m.group(1)


def shared_paragraphs(boot):
    """The bootstrap's paragraphs that a site's own MAINTENANCE.md copies verbatim (zen-of-websites "Maintenance
    routine"): those between the title and the numbered steps, keyed by their first line."""
    paras = boot.split("\n\n")
    start = next(i for i, p in enumerate(paras) if p.startswith("**Incident.**"))
    end = next(i for i, p in enumerate(paras) if re.match(r"\d+\. ", p))
    return {p.split("\n", 1)[0]: p for p in paras[start:end]}


def sync_site_paragraphs(text, boot):
    """text with each copied bootstrap paragraph replaced by the current one. A paragraph is matched by its first
    line; one whose first line the bootstrap changed is left as it is (the site's run reports that drift)."""
    shared = shared_paragraphs(boot)
    return "\n\n".join(shared.get(p.split("\n", 1)[0], p) for p in text.split("\n\n"))


def no_skills_bootstrap(boot):
    """Bootstrap steps 1-3 replaced by a fetch of the published Skill."""
    a = boot.index("1. Update the Skills dependency")
    b = boot.index("and don't delete it.", boot.index("3. Read `.kiro/skills"))
    b = boot.index("\n", b)
    return boot[:a] + f"""1. Get the Skills. This repo has no `com.jamesward:skills` dependency (see
   `AGENTS.md`), so read the published Skills from their repository:

   ```bash
   {FETCH_CMD}
   ```

   If it fails, quote the exact error and stop.
2. Read `{SKILL_FILE}` and follow its "Maintenance Routine" section, using
   `AGENTS.md` for this project's commands and documented exceptions. Also read
   `{PROJECTS_SKILL_FILE}`: it holds the conventions the routine applies.
   Skip any step about the Skills dependency or extracting Skills. While an unreleased version of a
   Skill is being tested, `.factory/skills/<skill>/SKILL.md` exists (for example
   `.factory/skills/zen-of-maintenance/SKILL.md`). Read that file instead, and don't delete it.""" + boot[b:]


# ---------- per-repo desired state ----------

def load_json(p):
    try:
        return json.loads(p.read_text()) if p.exists() else {}
    except ValueError:
        return None  # unparseable: report, don't touch


def put_server(p, name, entry, changes, drop_prefix=None):
    j = load_json(p)
    if j is None:
        changes.append(f"{p.name}: not valid JSON, left alone")
        return None
    servers = j.setdefault("mcpServers", {})
    for k in [k for k in servers if drop_prefix and k.startswith(drop_prefix) and k != name]:
        del servers[k]
    if servers.get(name) != entry:
        servers[name] = entry
        return j
    return None


def ops_mcp():
    """(MCP URL of heroku-ops, repos of the watched apps), from FACTORY.md. The URL is None until the heroku-ops entry has one."""
    md = FACTORY.read_text()
    entry = md[md.index("### heroku-ops"):] if "### heroku-ops" in md else ""
    entry = entry[:entry.index("\n### ", 4)] if "\n### " in entry[4:] else entry
    m = re.search(r"^URL: (https://\S+?)/?$", entry, re.M)
    repos = set()
    if "### Watched Heroku apps" in md:
        for line in md[md.index("### Watched Heroku apps"):].splitlines()[1:]:
            if line.startswith("#"):
                break
            cells = [c.strip().strip("`") for c in line.strip().strip("|").split("|")]
            if line.startswith("|") and len(cells) == 4 and "/" in cells[1]:
                repos.add(cells[1])
    return (m.group(1) + "/mcp" if m else None), repos


OPS_SERVER = "heroku-ops"


def ensure_mcp_server(d, name, entry, changes, what):
    """The server `name` in both MCP configs and approved in .claude/settings.json; other servers and settings kept."""
    for rel in (".mcp.json", ".kiro/settings/mcp.json"):
        j = put_server(d / rel, name, entry, changes)
        if j is not None:
            (d / rel).parent.mkdir(parents=True, exist_ok=True)
            (d / rel).write_text(json.dumps(j, indent=2) + "\n")
            changes.append(f"{rel}: {what}")
    st = load_json(d / ".claude/settings.json")
    if st is None:
        changes.append(".claude/settings.json: not valid JSON, left alone")
    elif name not in st.setdefault("enabledMcpjsonServers", []):
        st["enabledMcpjsonServers"].append(name)
        (d / ".claude").mkdir(exist_ok=True)
        (d / ".claude/settings.json").write_text(json.dumps(st, indent=2) + "\n")
        changes.append(f".claude/settings.json: approve {name}")


def ensure_ops_mcp(d, url, changes):
    """The heroku-ops server in the MCP configs and approved in .claude/settings.json. No credentials in the files: a
    cloud session gets the bearer token from a network secret on its environment, and a local session adds its own with
    `claude mcp add --scope local` (FACTORY.md "heroku-ops MCP server")."""
    ensure_mcp_server(d, OPS_SERVER, {"type": "http", "url": url}, changes, "heroku-ops MCP server")


def toolchain_pin(d):
    """The `toolchain: "X.Y.Z"` pin of a Blood repo: the root workspace.blood, else package.blood (the file Blood and its
    setup-blood action read). Manifests are flat records, so the first match outside `//` comments is it, as in
    buildpack-blood's blood_manifest_pin."""
    for f in ("workspace.blood", "package.blood"):
        if (d / f).exists():
            for line in (d / f).read_text().splitlines():
                m = re.search(r'(?:^|[^A-Za-z0-9_])toolchain\s*:\s*"([^"]*)"', line.split("//", 1)[0])
                if m:
                    return m.group(1)
            return None
    return None


_blood_versions = []  # [versions] once looked up; [None] if the lookup failed


def blood_skill_versions():
    """The published versions of the blood SkillsJar, or None if SkillsJars couldn't be asked."""
    if not _blood_versions:
        try:
            # `q` matches a SkillsJar's name and description, not its artifactId; the coordinates are checked below.
            out = run("curl", "-fsS", "--retry", "3", "-H", "Accept: application/json", f"{SKILLSJARS}/?q=blood").stdout
            jars = json.loads(out).get("skillsJars", [])
            _blood_versions.append({v for j in jars if f"{j['groupId']}:{j['artifactId']}" == BLOOD_SKILL
                                    for v in j.get("versions", [])})
        except (RuntimeError, ValueError, KeyError):
            _blood_versions.append(None)
    return _blood_versions[0]


# Blood repos whose toolchain pin has no published blood SkillsJar: {repo: version}, for the findings.
BLOOD_SKILL_MISSING = {}


def newest_blood_release():
    """The newest Blood release (X.Y.Z, from the vX.Y.Z tags), or None if the tags couldn't be read."""
    r = run("git", "ls-remote", "--tags", "--refs", f"https://github.com/{BLOOD_ORG}/{BLOOD_REPO}", "v*", check=False)
    versions = re.findall(r"refs/tags/v(\d+\.\d+\.\d+)$", r.stdout, re.M) if r.returncode == 0 else []
    return max(versions, key=lambda v: tuple(map(int, v.split("."))), default=None)


def deploy_page_state(page, version):
    """(state, text) of a SkillsJars deploy page: "published", "running", "unknown" (SkillsJars has no such job, for
    example after a restart) or "failed". The site has no JSON for this, so it goes by the page's text; text it
    doesn't know counts as failed, never as published."""
    text = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", page)).split())
    if re.search(re.escape(f"{BLOOD_SKILL}:{version}") + r"(?![\w.-])", text):  # published now, or "Already published"
        return "published", text
    if "Deploy job not found" in text:
        return "unknown", text
    if re.search(r"Deploy failed|No skills could be published|Security blocked|Skipped:", text):
        return "failed", text
    if re.search(r"in progress|Deploying", text, re.I):
        return "running", text
    return "failed", text


def blood_deploy_state(version):
    """deploy_page_state of the deploy of this version, which SkillsJars remembers for a day."""
    r = run("curl", "-fsS", "--retry", "3", "-m", "60", f"{SKILLSJARS}/deploy/{BLOOD_ORG}/{BLOOD_REPO}/{version}", check=False)
    return deploy_page_state(r.stdout, version) if r.returncode == 0 else ("unknown", r.stderr.strip())


def deploy_blood_skill(apply):
    """Publish the blood SkillsJar of the newest Blood release if it's missing, so the Blood repos' maintenance runs can
    move to that release. Only that one tag of that one repo, and SkillsJars scans it before publishing. Returns whether
    all is well; a failure also stays visible as the `blood-skill` finding of the next full run."""
    version, published = newest_blood_release(), blood_skill_versions()
    if version is None or published is None:
        print(f"!! blood Skill: couldn't read {'the Blood tags' if version is None else 'the published versions'}")
        return False
    if version in published:
        print(f"=  blood Skill: {version}, the newest Blood release, is published")
        return True
    if not apply:
        print(f"~  blood Skill: would publish {BLOOD_SKILL}:{version} from tag v{version}")
        return True
    state, text = blood_deploy_state(version)
    if state not in ("published", "running"):  # else an earlier deploy is running, or not in the search yet
        r = run("curl", "-fsSL", "-m", "600", "--data-urlencode", f"org={BLOOD_ORG}", "--data-urlencode",
                f"repo={BLOOD_REPO}", "--data-urlencode", f"tag=v{version}", f"{SKILLSJARS}/deploy", check=False)
        if r.returncode != 0:
            print(f"!! blood Skill: the deploy of {version} was refused: {r.stderr.strip()}")
            return False
        state, text = deploy_page_state(r.stdout, version)
    deadline = time.time() + BLOOD_DEPLOY_WAIT_SECONDS
    while state == "running" and time.time() < deadline:
        time.sleep(BLOOD_DEPLOY_POLL_SECONDS)
        state, text = blood_deploy_state(version)
    if state == "published":
        print(f"+  blood Skill: published {BLOOD_SKILL}:{version} (Maven Central can take a while to list it)")
        return True
    print(f"!! blood Skill: the deploy of {version} ended as {state}: {text[:1000]}")
    return False


def blood_skill_url(repo, d):
    """The `blood-skill` server's URL for this Blood repo (zen-of-projects "Blood Projects"), or None to leave it alone.
    A `skill` parameter that names an unpublished version makes the server answer every request with HTTP 400, so the
    pin is used only once its SkillsJar is published; until then the URL keeps the published version it had."""
    pin, published = toolchain_pin(d), blood_skill_versions()
    if published is None:  # SkillsJars didn't answer
        return None
    servers = (load_json(d / ".mcp.json") or {}).get("mcpServers", {})
    current = None
    for name in (BLOOD_SERVER, SKILLS_SERVER):  # until 2026-12 it was a parameter of the `skills` server
        m = re.search(r"[?&]skill=" + re.escape(BLOOD_SKILL) + r":([^&]+)", servers.get(name, {}).get("url", ""))
        current = current or (m and m.group(1))
    if pin and pin in published:
        version = f":{pin}"
    else:
        BLOOD_SKILL_MISSING[repo] = pin or "(no toolchain pin)"
        if not published:
            return None
        version = f":{current}" if current in published else ""  # else the latest published version
    return f"{SKILLSJARS}/mcp?skill={BLOOD_SKILL}{version}"


LICENSE_FILE = re.compile(r"(un)?licen[sc]e|copying", re.I)  # the start of a file name
LICENSE_METADATA = ("README*", "pom.xml", "build.sbt", "build.gradle", "build.gradle.kts", "package.json",
                    "package.blood", "PklProject")
OTHER_LICENSE = re.compile(r"\b(MIT|BSD|ISC|MPL|EPL|[AL]?GPL|CC0|CC[- ]BY|Mozilla Public|Eclipse Public|Creative Commons"
                           r"|Unlicense|UNLICENSED|[Pp]roprietary|[Aa]ll rights reserved)")


def declared_license(d):
    """A license other than Apache that the build metadata or a README names near the word "license", or None. It may
    be a dependency's or a test fixture's: that only leaves the choice to the repo's maintenance routine."""
    files = run("git", "ls-files", "--", *(p for m in LICENSE_METADATA for p in (m, f"**/{m}")), cwd=d).stdout.split("\n")
    for f in filter(None, files):
        lines = (d / f).read_text(errors="replace").splitlines() if (d / f).is_file() else []
        for i, l in enumerate(lines):
            m = re.search(r"licen[sc]e", l, re.I) and OTHER_LICENSE.search("\n".join(lines[i:i + 3]))
            if m:
                return f"{m.group(1)} in {f}"
    return None


def ensure_license(repo, d, info, changes):
    if info["private"] or info["fork"] or any(LICENSE_FILE.match(p.name) for p in d.iterdir()):
        return
    other = declared_license(d)
    if other:
        print(f"?  {repo}: no LICENSE file, and it names another license ({other}); left to its maintenance routine")
        return
    (d / "LICENSE").write_text((HERE / "LICENSE").read_text())
    changes.append("LICENSE: Apache 2.0, the default for public repos (zen-of-projects \"License\")")


def desired(repo, d, boot):
    kind, changes = desired_files(repo, d, boot)
    blood_url = blood_skill_url(repo, Path(d)) if kind == "blood" else None  # reads the `skills` entry, so before it
    ensure_mcp_server(Path(d), SKILLS_SERVER, {"type": "http", "url": f"{SKILLS_URL}/"}, changes, "skills MCP server")
    if blood_url:
        ensure_mcp_server(Path(d), BLOOD_SERVER, {"type": "http", "url": blood_url}, changes, "blood Skill MCP server")
    url, watched = ops_mcp()
    if url and repo in watched and kind != "site" and repo not in CUSTOM_MAINTENANCE:
        ensure_ops_mcp(Path(d), url, changes)
    return kind, changes


def desired_files(repo, d, boot):
    """Edit the checkout at d toward the canonical files; return a list of change descriptions."""
    d = Path(d)
    changes = []
    kind = "sbt" if (d / "build.sbt").exists() else (
        "jvm" if any((d / f).exists() for f in ("pom.xml", "build.gradle.kts", "build.gradle")) else (
        "blood" if any((d / f).exists() for f in ("package.blood", "workspace.blood")) else (
        "node" if (d / "package.json").exists() else (
        "buildpack" if (d / "bin/compile").exists() and (d / "bin/detect").exists() else (
        # A GitHub Action repo (better-cache-action): no build of its own, sbt and Maven test fixtures.
        "action" if any((d / f).exists() for f in ("action.yml", "action.yaml")) else "site")))))

    def write(rel, text, why):
        p = d / rel
        if not p.exists() or p.read_text() != text:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
            changes.append(why)

    def write_json(rel, obj, why):
        if obj is not None:
            write(rel, json.dumps(obj, indent=2) + "\n", why)

    # Files committed against their .gitattributes line-ending rules (e.g. gradlew.bat with
    # `*.bat text eol=crlf`) show as modified in every fresh clone, which trips the cloud
    # sessions' "uncommitted changes" Stop hook. Store them normalized.
    staged = set(run("git", "diff", "--cached", "--name-only", cwd=d).stdout.split())
    run("git", "add", "--renormalize", ".", cwd=d)
    renorm = [f for f in run("git", "diff", "--cached", "--name-only", cwd=d).stdout.split() if f not in staged]
    if renorm:
        changes.append(f"renormalize line endings per .gitattributes: {', '.join(renorm)}")

    for f in (".github/dependabot.yml", ".github/dependabot.yaml"):
        if (d / f).exists():
            (d / f).unlink()
            changes.append(f"remove {f} (the routine keeps dependencies current)")

    # A test copy of an unmerged Skill change (FACTORY.md "Testing an unmerged Skill change") is stale once jamesward/skills main
    # has had exactly that content: from then on it only holds the routine back from newer Skill versions.
    for copy in sorted((d / TEST_SKILL_COPIES).glob("*/SKILL.md")):
        blob = run("git", "hash-object", str(copy), cwd=d).stdout.strip()
        if blob in published_skill_blobs().get(copy.parent.name, set()):
            copy.unlink()
            for parent in (copy.parent, copy.parent.parent):
                if parent.exists() and not any(parent.iterdir()):
                    parent.rmdir()
            rel = copy.relative_to(d)
            changes.append(f"remove {rel} (a version jamesward/skills main already had; the routine reads the served Skill)")

    if repo in CUSTOM_MAINTENANCE and (d / ".factory/MAINTENANCE.md").exists():
        site = (d / ".factory/MAINTENANCE.md").read_text()
        write(".factory/MAINTENANCE.md", sync_site_paragraphs(site, boot),
              ".factory/MAINTENANCE.md: current text of the paragraphs copied from the bootstrap")
    if repo in CUSTOM_MAINTENANCE or kind == "site":
        return kind, changes

    legacy = LEGACY_MARKER in boot
    # The legacy bootstrap extracts com.jamesward:skills, which only JVM builds can; the others clone the Skills.
    no_skills = legacy and (repo in NO_SKILLS_DEP or kind in ("node", "buildpack", "action", "blood"))
    text = no_skills_bootstrap(boot) if no_skills else boot
    write(".factory/MAINTENANCE.md", text, ".factory/MAINTENANCE.md: current bootstrap from the zen-of-maintenance Skill")
    if (d / ".factory/DAILY.md").exists():
        (d / ".factory/DAILY.md").unlink()
        changes.append("remove .factory/DAILY.md (renamed to MAINTENANCE.md)")

    if kind in ("buildpack", "action"):
        # Buildpacks and actions have sbt (or Maven) test fixtures: the javadocs server gives them get_latest_version
        # (Maven Central metadata is rate-limited in cloud sessions).
        write_json(".mcp.json", put_server(d / ".mcp.json", "javadocs", JAVADOCS, changes),
                   ".mcp.json: javadocs MCP server")
        write_json(".kiro/settings/mcp.json", put_server(d / ".kiro/settings/mcp.json", "javadocs", JAVADOCS, changes),
                   ".kiro/settings/mcp.json: javadocs MCP server")
    if kind in ("node", "buildpack", "action", "blood"):
        # Only the Skill fetch (and, for buildpacks and actions, javadocs) needs approving.
        st = load_json(d / ".claude/settings.json")
        if st is None:
            changes.append(".claude/settings.json: not valid JSON, left alone")
            return kind, changes
        before = json.dumps(st, sort_keys=True)
        allow = st.setdefault("permissions", {}).setdefault("allow", [])
        fetch = [f"Bash({c})" for c in [FETCH_CMD] + OLD_FETCH_CMDS]
        allow[:] = [a for a in allow if a not in fetch[1:]]
        if legacy and fetch[0] not in allow:
            allow.append(fetch[0])
        if not legacy and fetch[0] in allow:
            allow.remove(fetch[0])
        if not allow:
            del st["permissions"]["allow"]
            if not st["permissions"]:
                del st["permissions"]
        if kind in ("buildpack", "action"):
            en = st.setdefault("enabledMcpjsonServers", [])
            if "javadocs" not in en:
                en.append("javadocs")
        if json.dumps(st, sort_keys=True) != before:
            write_json(".claude/settings.json", st, ".claude/settings.json: "
                       + ("approve the Skill fetch" if legacy else "remove the Skill fetch (the skills server replaced it)")
                       + (" and approve javadocs" if kind in ("buildpack", "action") else ""))
        return kind, changes

    if kind == "sbt":
        # sbta (https://github.com/jamesward/sbta) is the launcher and MCP server: latest release
        # scripts, no ./sbt / sbt.bat / sbt-mcp plugin, settings or bridge, the `sbta` server in the
        # MCP configs, ./sbta in CI and docs. sbta's own repo builds its launchers itself.
        if repo in SBT_KEEP_LAUNCHER:
            return kind, changes
        changes += factory_sbta.migrate(d)
        return kind, changes
    else:
        write_json(".mcp.json", put_server(d / ".mcp.json", "javadocs", JAVADOCS, changes),
                   ".mcp.json: javadocs MCP server")
        write_json(".kiro/settings/mcp.json", put_server(d / ".kiro/settings/mcp.json", "javadocs", JAVADOCS, changes),
                   ".kiro/settings/mcp.json: javadocs MCP server")
        server = "javadocs"

    st = load_json(d / ".claude/settings.json")
    if st is None:
        changes.append(".claude/settings.json: not valid JSON, left alone")
    else:
        before = json.dumps(st, sort_keys=True)
        en = st.setdefault("enabledMcpjsonServers", [])
        if server not in en:
            en.append(server)
        fetch = [f"Bash({c})" for c in [FETCH_CMD] + OLD_FETCH_CMDS]
        allow = st.get("permissions", {}).get("allow", [])
        allow[:] = [a for a in allow if a not in fetch[1:] and (a != fetch[0] or (legacy and repo in NO_SKILLS_DEP))]
        if legacy and repo in NO_SKILLS_DEP and fetch[0] not in allow:
            st.setdefault("permissions", {})["allow"] = allow + [fetch[0]]
        if "permissions" in st and st["permissions"].get("allow") == []:
            del st["permissions"]["allow"]
            if not st["permissions"]:
                del st["permissions"]
        if json.dumps(st, sort_keys=True) != before:
            had, has = (fetch[0] in json.loads(before).get("permissions", {}).get("allow", []),
                        fetch[0] in st.get("permissions", {}).get("allow", []))
            what = [f"approve {server}"] if server not in json.loads(before).get("enabledMcpjsonServers", []) else []
            what += ["approve the Skill fetch"] if has and not had else ["remove the Skill fetch"] if had and not has else []
            write_json(".claude/settings.json", st, ".claude/settings.json: " + ("; ".join(what) or "settings"))
    return kind, changes


# ---------- GitHub ----------

def ensure_label(repo, apply):
    names = {l["name"] for l in gh(f"repos/{repo}/labels?per_page=100")}
    missing = [l for l in LABELS if l["name"] not in names]
    if apply:
        for l in missing:
            gh(f"repos/{repo}/labels", "POST", l)
    return [f"create the {l['name']} label" for l in missing]


def push(d):
    """Force-push the bot-owned branch, retrying the remote's transient failures (HTTP 5xx, "fatal error in commit_refs")."""
    for attempt in range(4):
        r = run("git", "push", "-q", "--force", "origin", f"HEAD:refs/heads/{BRANCH}", cwd=d, check=False)
        if r.returncode == 0:
            return
        err = (r.stderr or r.stdout).strip()
        if attempt == 3 or not re.search(r"Internal Server Error|commit_refs|HTTP 5\d\d|\(failure\)|timed out", err):
            raise RuntimeError(f"git push -q --force origin HEAD:refs/heads/{BRANCH}: {err}")
        time.sleep(15 * (attempt + 1))


def open_pr(repo):
    owner = repo.split("/")[0]
    prs = gh(f"repos/{repo}/pulls?state=open&head={owner}:{BRANCH}")
    return prs[0] if prs else None


def checks_state(repo, sha):
    runs = gh(f"repos/{repo}/commits/{sha}/check-runs?per_page=100").get("check_runs", [])
    statuses = gh(f"repos/{repo}/commits/{sha}/status").get("statuses", [])
    if not runs and not statuses:
        return "none"
    if any(r["status"] != "completed" for r in runs) or any(s["state"] == "pending" for s in statuses):
        return "pending"
    bad = [r["name"] for r in runs if r["conclusion"] not in ("success", "skipped", "neutral")]
    bad += [s["context"] for s in statuses if s["state"] != "success"]
    return "failure: " + ", ".join(bad) if bad else "success"


def needs_human(repo, number, why):
    gh(f"repos/{repo}/issues/{number}/labels", "POST", {"labels": ["needs-human"]})
    gh(f"repos/{repo}/issues/{number}/comments", "POST", {"body": f"Factory sync can't merge this PR: {why}"})


def clone(repo, branch, d, attempts=3):
    for i in range(attempts):
        # core.autocrlf=false: only .gitattributes decides line endings, as in the cloud routine. An owner's
        # global autocrlf=input made local runs "renormalize" sbta.bat (CRLF from its release) to LF, and the
        # next sbta update wrote CRLF again: two sync PRs per sbt repo for every sbta release.
        r = run("git", "clone", "-q", "-c", "core.autocrlf=false", "--depth", "1", "--branch", branch,
                f"https://github.com/{repo}", str(d), check=False)
        if r.returncode == 0:
            return
        run("rm", "-rf", str(d), check=False)
        if i == attempts - 1:
            raise RuntimeError(f"git clone failed: {(r.stderr or r.stdout).strip().splitlines()[-1]}")
        time.sleep(10 * (i + 1))


DIGEST_LABELS = ("needs-human", "factory-improvement")
FACTORY_REPOS = ["jamesward/projects", "jamesward/skills"]


FACTORY_IMPROVEMENT_TITLE = "Factory improvement:"


def pr_conflicts(repo, number):
    """True if the PR can't merge into its base as is (GitHub computes this lazily: retry once)."""
    for attempt in range(3):
        pr = gh(f"repos/{repo}/pulls/{number}", check=False) or {}
        if pr.get("mergeable") is not None:
            return pr["mergeable"] is False
        time.sleep(3)
    return False  # unknown: don't claim a conflict


def unreleased(repo, prefix, paths):
    """A digest item when the default branch has commits touching `paths` since the newest
    `prefix` tag, or None."""
    def key(name):
        return [int(x) if x.isdigit() else x for x in re.split(r"[.-]", name[len(prefix):])]
    tags = [t["name"] for t in gh(f"repos/{repo}/tags?per_page=100") if t["name"].startswith(prefix)]
    if not tags:
        return None
    tag = max(tags, key=key)
    default = gh(f"repos/{repo}")["default_branch"]
    cmp = gh(f"repos/{repo}/compare/{tag}...{default}")
    files = [f["filename"] for f in cmp.get("files", []) if f["filename"].startswith(paths)]
    if not files:
        return None
    first = cmp["commits"][0]  # oldest commit since the tag
    created = time.mktime(time.strptime(first["commit"]["committer"]["date"], "%Y-%m-%dT%H:%M:%SZ")) - time.timezone
    i = {"number": "", "html_url": f"https://github.com/{repo}/compare/{tag}...{default}",
         "title": f"{len(files)} file(s) under {', '.join(paths)} changed since {tag}; release by hand so dependents can adopt them"}
    return (created, repo, i, ["unreleased"], [])


def weekly(repos, now=None):
    """The factory's last week from GitHub alone (routine sessions can't read run logs, and a run that changes nothing leaves no
    trace on GitHub): maintenance PRs, sync PRs, Factory improvement items and findings issues."""
    now = now or dt.datetime.now(dt.timezone.utc)
    since = now - dt.timedelta(days=7)
    iso = since.strftime("%Y-%m-%dT%H:%M:%SZ")
    when = lambda t: dt.datetime.fromisoformat(t.replace("Z", "+00:00")) if t else None
    recent = lambda t: bool(t) and when(t) >= since

    def items(repo):
        try:
            return repo, gh(f"repos/{repo}/issues?state=all&since={iso}&per_page=100"), None
        except Exception as e:
            return repo, [], str(e).splitlines()[-1][:100]

    maint = {"merged": 0, "closed": 0, "open": 0}
    held, sync = [], {"merged": 0, "closed": 0, "open": 0}
    improved = {"opened": 0, "done": 0, "open": 0}
    found = {"opened": 0, "closed": 0}
    unreadable = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(items, sorted(set(repos) | set(FACTORY_REPOS))))
    for repo, page, error in results:
        if error:
            unreadable.append(repo)
        for i in page:
            title = i["title"]
            is_pr = "pull_request" in i
            labels = [l["name"] for l in i.get("labels", [])]
            merged = recent((i.get("pull_request") or {}).get("merged_at"))
            closed = recent(i.get("closed_at"))
            if is_pr and title.startswith("Maintenance:"):
                if merged:
                    maint["merged"] += 1
                elif closed:
                    maint["closed"] += 1
                if i["state"] == "open":
                    maint["open"] += 1
                    if "needs-human" in labels:
                        held.append((when(i["created_at"]), repo, i["number"], title))
            elif is_pr and title.startswith("Factory sync:"):
                if merged:
                    sync["merged"] += 1
                elif closed:
                    sync["closed"] += 1
                elif i["state"] == "open":
                    sync["open"] += 1
            elif title.startswith(FACTORY_IMPROVEMENT_TITLE):
                improved["opened"] += int(recent(i["created_at"]))
                improved["done"] += int(closed)
                improved["open"] += int(i["state"] == "open")
            elif repo == FINDINGS_REPO and not is_pr and "factory-finding:" in (i.get("body") or ""):
                found["opened"] += int(recent(i["created_at"]))
                found["closed"] += int(closed)
    local = ZoneInfo("America/Denver")
    print(f"\n## Last week ({since.astimezone(local):%Y-%m-%d} to {now.astimezone(local):%Y-%m-%d}, from GitHub)")
    print(f"- Maintenance PRs: {maint['merged']} merged, {maint['closed']} closed unmerged, {maint['open']} open"
          f" ({len(held)} waiting for you).")
    for created, repo, number, title in sorted(held)[:8]:
        print(f"  - [{repo}#{number}](https://github.com/{repo}/pull/{number}), {(now - created).days}d: {title[:80]}")
    print(f"- Factory sync PRs: {sync['merged']} merged, {sync['closed']} closed, {sync['open']} open.")
    print(f"- Factory improvements: {improved['opened']} opened, {improved['done']} closed or merged, {improved['open']} open now.")
    print(f"- Findings issues: {found['opened']} opened, {found['closed']} closed.")
    if unreadable:
        print(f"- (couldn't read {', '.join(unreadable[:5])}{' ...' if len(unreadable) > 5 else ''})")
    print("- Runs that change nothing leave no trace on GitHub, so they aren't counted.")


def is_monday():
    return dt.datetime.now(ZoneInfo("America/Denver")).weekday() == 0


def digest(repos):
    """Open PRs and issues that need the owner, oldest first: labeled with a DIGEST_LABELS label,
    or titled "Factory improvement:" (routines don't always manage to add the label). PRs that
    conflict with their base branch are marked, since they need a rebase before they can merge."""
    items, failed, sync_prs = [], [], []
    now = time.time()
    for repo in sorted(set(repos) | set(FACTORY_REPOS)):
        try:
            page = gh(f"repos/{repo}/issues?state=open&per_page=100")
        except Exception as e:
            failed.append(f"{repo}: {str(e).splitlines()[-1][:120]}")
            continue
        for i in page:
            if "pull_request" in i and i["title"].startswith("Factory sync:"):
                sync_prs.append((repo, i))
            labels = [l["name"] for l in i.get("labels", [])]
            hit = [l for l in labels if l in DIGEST_LABELS]
            if i["title"].startswith(FACTORY_IMPROVEMENT_TITLE) and "factory-improvement" not in hit:
                hit.append("factory-improvement (unlabeled)")
            if not hit:
                continue
            notes = []
            if "pull_request" in i and pr_conflicts(repo, i["number"]):
                notes.append("conflicts with the base branch: needs a rebase")
            created = time.mktime(time.strptime(i["created_at"], "%Y-%m-%dT%H:%M:%SZ")) - time.timezone
            items.append((created, repo, i, hit, notes))
    for repo, (prefix, paths) in MANUAL_RELEASES.items():
        try:
            item = unreleased(repo, prefix, paths)
        except Exception as e:
            failed.append(f"{repo} releases: {str(e).splitlines()[-1][:120]}")
            continue
        if item:
            items.append(item)
    items.sort(key=lambda t: t[0])
    print(f"\n## Needs you ({len(items)} open)")
    if not items:
        print("Nothing open is labeled needs-human or factory-improvement, or titled \"Factory improvement:\".")
    for created, repo, i, hit, notes in items:
        kind = "PR" if "pull_request" in i else ("release" if hit == ["unreleased"] else "issue")
        days = int((now - created) // 86400)
        extra = "".join(f"; **{n}**" for n in notes)
        ref = f"{repo}#{i['number']}" if i["number"] != "" else f"{repo} release"
        print(f"- [{ref}]({i['html_url']}) {kind}, {', '.join(hit)}, {days}d{extra}: {i['title']}")
    for f in failed:
        print(f"- (couldn't read {f})")
    if sync_prs:
        oldest = min(i["created_at"] for _, i in sync_prs)[:10]
        print(f"\n{len(sync_prs)} open \"Factory sync:\" PR(s), oldest from {oldest}. Each merges in its repo's next "
              "maintenance run once CI passes; to merge them now, run `./factory-sync.py --apply` locally.")


# ---------- findings: needs-human issues in the factory repo ----------

# Things that failed or aren't as the factory expects, found by a run. Each finding is one open
# issue in FINDINGS_REPO labeled needs-human (so the digest and the routine's email list it),
# identified by a hidden marker in its body. A run opens or updates the issue while the finding
# holds and closes it once the run could check and the finding is gone. Nothing is closed for a
# check the run couldn't make (cloud sessions can't read some settings).
FINDINGS_REPO = "jamesward/projects"
MARKER = "<!-- factory-finding: %s -->"
STALE_SYNC_DAYS = 7
RETRY_PASS_DELAY = 180


def load_settings():
    import importlib.util
    spec = importlib.util.spec_from_file_location("factory_github_settings", HERE / "factory-github-settings.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def settings_finding():
    """(finding or None, complete): GitHub settings that differ, from factory-github-settings.py."""
    gs = load_settings()
    lines, unknown = [], []
    for repo in gs.repos():
        try:
            c = gs.check(repo, force_wiki=False)
        except Exception as e:
            unknown.append(f"{repo}: {str(e).splitlines()[-1][:120]}")
            continue
        items = [d for _, d in c["todo"]] + c["problems"]
        if c["skipped"] and c["skipped"] != "archived":
            unknown.append(f"{repo}: {c['skipped']}")
        if c["unknown"]:
            unknown.append(f"{c['repo']}: couldn't read {', '.join(c['unknown'])}")
        if items:
            lines.append(f"- `{c['repo']}`: " + "; ".join(items))
    for u in unknown:
        print(f"?  settings: {u}")
    if not lines:
        return None, not unknown
    body = ("GitHub settings on these repos differ from the factory's (see `factory-github-settings.py`):\n\n"
            + "\n".join(lines) + "\n\nFix: run `./factory-github-settings.py --apply` locally. Cloud sessions "
            "reach GitHub through the Claude GitHub App, which can't change repository settings.")
    return ("settings", f"Factory: GitHub settings differ on {len(lines)} repo(s)", body), not unknown


def skills_server_finding():
    """(finding or None, complete): the `skills` server doesn't serve jamesward/skills main."""
    def look():
        health = json.loads(run("curl", "-fsS", "--retry", "3", "-m", "60", f"{SKILLS_URL}/health").stdout)
        main = run("git", "ls-remote", SKILLS_REPO, "refs/heads/main").stdout.split()[0]
        return health, main
    try:
        health, main = look()
        if health["commit"] != main:  # it polls every minute
            time.sleep(SKILLS_POLL_GRACE)
            health, main = look()
    except (RuntimeError, ValueError, KeyError, IndexError) as e:
        print(f"?  skills server: {e}")
        return None, False
    if health["commit"] == main:
        return None, True
    why = ("It can't serve main: a Skill there has invalid frontmatter or is over the size limits. Its log names the Skill."
           if health.get("rejected") == main else "It isn't picking up new commits. Its log says why.")
    return ("skills-server", "Factory: the skills server is behind jamesward/skills main",
            f"{SKILLS_URL} serves jamesward/skills at `{health['commit'][:10]}`, but main is at `{main[:10]}`, so the "
            f"routines don't get the newer Skills. {why}"), True


BAD_CONCLUSIONS = ("failure", "timed_out", "startup_failure")


def ci_finding(repo):
    """((key, title, body) or None, complete) for the latest commit on the repo's default branch: red CI is a finding. Checks still
    running, no checks at all, or a repo that can't be read leave an open finding as it is (complete False)."""
    key = f"ci-red:{repo}"
    try:
        info = gh(f"repos/{repo}")
        if info.get("archived"):
            return None, True
        branch = info["default_branch"]
        sha = gh(f"repos/{repo}/branches/{branch}")["commit"]["sha"]
        runs = gh(f"repos/{repo}/commits/{sha}/check-runs?per_page=100").get("check_runs", [])
        statuses = gh(f"repos/{repo}/commits/{sha}/status").get("statuses", [])
    except Exception:
        return None, False
    if any(r["status"] != "completed" for r in runs) or any(s["state"] == "pending" for s in statuses) or not (runs or statuses):
        return None, False
    bad = [r for r in runs if r["conclusion"] in BAD_CONCLUSIONS]
    bad_status = [s for s in statuses if s["state"] in ("failure", "error")]
    if not bad and not bad_status:
        return None, True
    names = ", ".join([f"`{r['name']}`" for r in bad] + [f"`{s['context']}`" for s in bad_status])
    return (key, f"CI is failing on {branch}",
            f"The latest commit on `{branch}` ([{sha[:7]}](https://github.com/{repo}/commit/{sha})) has failing checks: {names}. "
            f"See [the runs](https://github.com/{repo}/actions?query=branch%3A{branch}).\n\n"
            "The maintenance routine fixes this first (zen-of-maintenance step 9, `ci-red` issues): read the failed job's log. "
            "A transient failure (a download, network or runner error, with the commit's PR checks green) only needs the failed "
            "jobs re-run. Anything else gets a fix on its own branch, under step 9's merge rules."), True


def findings(repos, failures, sync_prs):
    """(found {key: (title, body)}, checked {keys whose absence this run confirmed})."""
    found, checked = {}, set()

    def add(f, complete, key):
        if f:
            found[f[0]] = f[1:]
        if complete or f:
            checked.add(key)

    # One issue for every repo the sync failed on (after its retry), not one per repo: a GitHub outage fails many at once.
    checked.update(f"sync-failed:{repo}" for repo in repos)  # the per-repo issues of earlier versions get closed
    checked.add("sync-failed")
    failed = [r for r in repos if r in failures]
    if failed:
        found["sync-failed"] = (
            f"Factory sync failed on {len(failed)} repo(s)",
            "`factory-sync.py` failed on these repos twice in one run (each failure is retried once, a few minutes "
            "later):\n\n" + "\n\n".join(f"**{r}**\n```\n{failures[r][:1500]}\n```" for r in failed) +
            "\n\nThe next run tries again. Reproduce locally with `./factory-sync.py <owner/repo>`.")
    now = time.time()
    stale = []
    for repo, (number, created) in sorted(sync_prs.items()):
        days = int((now - time.mktime(time.strptime(created, "%Y-%m-%dT%H:%M:%SZ")) + time.timezone) // 86400)
        if days > STALE_SYNC_DAYS:
            stale.append(f"- [{repo}#{number}](https://github.com/{repo}/pull/{number}), {days}d")
    checked.add("stale-sync-prs")
    if stale:
        found["stale-sync-prs"] = (
            f"Factory: {len(stale)} \"Factory sync:\" PR(s) open more than {STALE_SYNC_DAYS} days",
            "Each repo's maintenance run should merge its open `Factory sync:` PR once CI passes "
            "(`.factory/MAINTENANCE.md`), but these are still open:\n\n" + "\n".join(stale) +
            "\n\nOpen the repo's latest maintenance PR for the link to its run, or merge the sync PR by hand.")
    newest, published = newest_blood_release(), blood_skill_versions()
    unpublished = bool(newest and published is not None and newest not in published)
    # A deploy that is running or done, but that the search doesn't list yet, isn't a finding (nor its absence).
    deploying = unpublished and blood_deploy_state(newest)[0] in ("published", "running")
    if newest and published is not None and not deploying:
        checked.add("blood-skill")
    if unpublished and not deploying:
        found["blood-skill"] = (
            f"Factory: Blood {newest} has no published blood SkillsJar",
            f"`{BLOOD_SKILL}:{newest}` isn't on SkillsJars, so the Blood repos can't move to Blood {newest} "
            "(zen-of-projects \"Blood Projects\"). The daily factory sync publishes it with "
            "`./factory-sync.py --deploy-blood-skill --apply`; that didn't run or failed, and the run's reply says why.\n\n"
            f"Run the command locally, or deploy `{BLOOD_ORG}/{BLOOD_REPO}` at the tag `v{newest}` on {SKILLSJARS}.")
    elif BLOOD_SKILL_MISSING and not deploying:
        found["blood-skill"] = (
            "Factory: a Blood toolchain pin has no published blood SkillsJar",
            "These Blood repos pin a toolchain whose `" + BLOOD_SKILL + "` SkillsJar isn't on SkillsJars, so their "
            "`blood-skill` MCP URL stays on the published version it had (a URL naming an unpublished one would make the "
            "server refuse every request):\n\n" + "\n".join(f"- {r}: `{v}`" for r, v in sorted(BLOOD_SKILL_MISSING.items())) +
            "\n\nDeploy `anomalyco/blood` at the tag `v<version>` on " + SKILLSJARS + " (the deploy form's tag "
            "field); the next sync then moves the URL to it (zen-of-projects \"Blood Projects\").")
    f, complete = skills_server_finding()
    add(f, complete, "skills-server")
    f, complete = settings_finding()
    add(f, complete, "settings")
    checked.update(f"ci-red:{repo}" for repo in repos)  # moved to the repos themselves (sync_ci_issues)
    return found, checked


def sync_repo_issue(repo, key, f, complete, apply, until, closing, label=None):
    """Keep one issue in the repo itself for a finding that repo's own maintenance run fixes: opened or updated while f
    ((title, body)) holds, closed with the comment `closing` once the run could check (complete) and f is None.
    Returns a report line, or None when there is nothing to say."""
    verb = (lambda v: v) if apply else (lambda v: f"would {v}")
    try:
        open_ = [i for i in gh(f"repos/{repo}/issues?state=open&per_page=100" + (f"&labels={label}" if label else "")) or []
                 if "pull_request" not in i and MARKER % key in (i.get("body") or "")]
    except Exception as e:
        return f"!! {repo}: couldn't read its issues: {e}"
    if f:
        title, body = f
        body = (f"{body}\n\nOpened and kept current by the daily factory sync (`factory-sync.py` in jamesward/projects), "
                f"which closes it once {until}.\n\n{MARKER % key}")
        if not open_:
            if apply:
                if label:
                    ensure_label(repo, True)
                i = gh(f"repos/{repo}/issues", "POST",
                       {"title": title, "body": body, **({"labels": [label]} if label else {})})
                return f"+  {repo}#{i['number']}: {title}"
            return f"+  {verb('open')} {repo}: {title}"
        i = open_[0]
        if i["title"] != title or (i.get("body") or "").replace("\r\n", "\n") != body:
            if apply:
                gh(f"repos/{repo}/issues/{i['number']}", "PATCH", {"title": title, "body": body})
            return f"*  {verb('update')} {repo}#{i['number']}: {title}"
        return f"=  {repo}#{i['number']}: {title}"
    if open_ and complete:
        if apply:
            for i in open_:
                gh(f"repos/{repo}/issues/{i['number']}/comments", "POST", {"body": closing})
                gh(f"repos/{repo}/issues/{i['number']}", "PATCH", {"state": "closed", "state_reason": "completed"})
        return f"-  {verb('close')} {repo}#{open_[0]['number']}: {closing}"
    if open_:
        return f"?  {repo}#{open_[0]['number']}: couldn't check this run, left open"
    return None


def sync_ci_issues(repos, apply):
    """Red CI on a repo's default branch is that repo's problem, for its own maintenance run to fix: one open issue in the repo,
    labeled ci-red (not needs-human, which step 9 skips), opened or updated while the branch is red and closed once it's green."""
    print("\n## Red CI (issues in the repos, labeled ci-red)")

    def one(repo):
        f, complete = ci_finding(repo)
        until = f"`{f[1].split()[-1]}` is green" if f else ""
        return sync_repo_issue(repo, f"ci-red:{repo}", f[1:] if f else None, complete, apply, until,
                               "The default branch's CI is green again; closing.", label="ci-red")

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        lines = [l for l in pool.map(one, repos) if l]
    print("\n".join(lines) if lines else "none")


def agents_finding(lines):
    """(title, body) or None: AGENTS.md lines that still describe sbt-mcp after the sync's own rewrite of the factory bullet."""
    if not lines:
        return None
    quoted = "\n".join(f"{n}: {l.strip()[:200]}" for n, l in lines)
    return ("AGENTS.md still describes sbt-mcp",
            "`AGENTS.md` still describes sbt-mcp, the MCP server that sbta replaced (a port or loopback HTTP endpoint, "
            "an HTTP entry for Kiro, the `.claude/sbt-mcp-stdio.sh` bridge, `/tmp/sbt-mcp-*.log`). The MCP configs "
            "already run `./sbta --mcp` (stdio), so agents that follow this text look for a server that isn't there. "
            f"Lines that match:\n\n```\n{quoted}\n```\n\n"
            "Rewrite the section around them with the sbta facts (zen-of-maintenance step 5, Align, and zen-of-projects' \"sbta\" "
            "section), keeping any project-specific advice. Make the change in the rolling PR with `Fixes #<n>` in its "
            "description: it's an `AGENTS.md` update, which merges with the version bumps.")


def sync_agents_issues(stale, apply):
    """One issue in each sbt repo whose AGENTS.md still describes sbt-mcp (stale: repo -> leftover lines, for the repos
    this run checked)."""
    print("\n## AGENTS.md describing sbt-mcp (issues in the repos)")

    def one(repo):
        return sync_repo_issue(repo, f"agents-sbt-mcp:{repo}", agents_finding(stale[repo]), True, apply,
                               "`AGENTS.md` no longer describes sbt-mcp",
                               "`AGENTS.md` no longer describes sbt-mcp; closing.")

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        lines = [l for l in pool.map(one, sorted(stale)) if l]
    print("\n".join(lines) if lines else "none")


def sync_issues(found, checked, apply):
    """Open, update or close the needs-human finding issues in FINDINGS_REPO."""
    if apply:
        ensure_label(FINDINGS_REPO, True)
    existing = {}
    for i in gh(f"repos/{FINDINGS_REPO}/issues?state=open&labels=needs-human&per_page=100"):
        m = re.search(r"<!-- factory-finding: (\S+) -->", i.get("body") or "")
        if m and "pull_request" not in i:
            existing[m.group(1)] = i
    verb = (lambda v: v) if apply else (lambda v: f"would {v}")
    print(f"\n## Findings ({len(found)}; issues in {FINDINGS_REPO}, labeled needs-human)")
    for key, (title, body) in sorted(found.items()):
        body = f"{body}\n\nOpened and kept current by the daily factory sync (`factory-sync.py`), which closes " \
               f"it once the finding is gone.\n\n{MARKER % key}"
        i = existing.get(key)
        if i is None:
            if apply:
                i = gh(f"repos/{FINDINGS_REPO}/issues", "POST", {"title": title, "body": body, "labels": ["needs-human"]})
            print(f"+  {verb('open')}: {title}" + (f" ({i['html_url']})" if i else ""))
        elif i["title"] != title or (i.get("body") or "").replace("\r\n", "\n") != body:
            if apply:
                gh(f"repos/{FINDINGS_REPO}/issues/{i['number']}", "PATCH", {"title": title, "body": body})
            print(f"*  {verb('update')} #{i['number']}: {title} ({i['html_url']})")
        else:
            print(f"=  #{i['number']}: {title} ({i['html_url']})")
    for key, i in sorted(existing.items()):
        if key in found:
            continue
        if key not in checked:
            print(f"?  #{i['number']}: couldn't check this run, left open: {i['title']}")
            continue
        if apply:
            gh(f"repos/{FINDINGS_REPO}/issues/{i['number']}/comments", "POST",
               {"body": "The factory sync no longer finds this; closing."})
            gh(f"repos/{FINDINGS_REPO}/issues/{i['number']}", "PATCH", {"state": "closed", "state_reason": "completed"})
        print(f"-  {verb('close')} #{i['number']}: {i['title']}")


# ---------- main ----------

def digest_and_weekly(repos):
    digest(repos)
    if is_monday() or "--weekly" in sys.argv:
        weekly(repos)


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    apply = "--apply" in sys.argv
    merge = apply and "--no-merge" not in sys.argv
    repos = managed_repos()
    if "--list" in sys.argv:
        print("\n".join(repos + [r for r in FACTORY_REPOS if r not in repos]))
        return
    if "--digest" in sys.argv:
        digest_and_weekly(repos)
        return
    if "--deploy-blood-skill" in sys.argv:
        sys.exit(0 if deploy_blood_skill(apply) else 1)
    if args:
        unknown = set(args) - set(repos)
        if unknown:
            sys.exit(f"not managed (not in FACTORY.md's schedule tables): {', '.join(sorted(unknown))}")
        repos = args
    boot = bootstrap()
    pending_prs = []
    failures, sync_prs = {}, {}  # repo -> error; repo -> (open sync PR number, created_at)
    agents_stale = {}  # sbt repo -> AGENTS.md lines that still describe sbt-mcp (repos this run checked)
    drifted = set()
    work = Path(tempfile.mkdtemp(prefix="factory-sync-"))
    # GitHub's git and API endpoints fail in bursts (2026-11-04: 16 repos got "Internal Server Error" on push within
    # 7 minutes). A repo that fails goes to the end of the queue for one more try, a few minutes later; only what
    # fails twice is a finding.
    queue, retried, waited = list(repos), set(), False
    for repo in queue:
        if repo in retried and not waited:
            print(f"\nRetrying {len(retried)} repo(s) that failed, after {RETRY_PASS_DELAY}s: {', '.join(sorted(retried))}")
            time.sleep(RETRY_PASS_DELAY)
            waited = True
        if repo in retried:
            failures.pop(repo, None)
            shutil.rmtree(work / repo.replace("/", "__"), ignore_errors=True)
        try:
            info = gh(f"repos/{repo}")
            if info.get("archived"):
                print(f".  {repo}: archived, skipped")
                continue
            default = info["default_branch"]
            d = work / repo.replace("/", "__")
            pr = open_pr(repo)
            if pr:
                sync_prs[repo] = (pr["number"], pr["created_at"])
            clone(repo, default, d)
            kind, changes = desired(repo, d, boot)
            ensure_license(repo, d, info, changes)
            if kind == "sbt" and repo not in SBT_KEEP_LAUNCHER:
                agents_stale[repo] = factory_sbta.agents_leftovers(d)
            label = ensure_label(repo, apply)
            if not changes:
                print(f"=  {repo} ({kind}): in sync{'; ' + '; '.join(label) if label else ''}"
                      + (f"; open PR #{pr['number']} left for merge check" if pr else ""))
                if pr and merge:
                    pending_prs.append((repo, pr["number"]))
                continue
            drifted.add(repo)
            print(f"~  {repo} ({kind}):" + "".join(f"\n     - {c}" for c in changes + label))
            if not apply:
                continue
            run("git", "checkout", "-q", "-B", BRANCH, cwd=d)
            run("git", "add", "-A", cwd=d)
            msg = "Factory sync: " + "; ".join(c.split(":")[0] for c in changes)
            body_lines = "\n".join(f"- {c}" for c in changes)
            run("git", "commit", "-q", "-m", msg[:72], "-m", body_lines, cwd=d)  # the environment's git identity
            # The branch is owned by this script and always rebuilt from the default branch.
            push(d)
            body = (f"Synced from the factory ([jamesward/projects](https://github.com/jamesward/projects)) by "
                    f"`factory-sync.py`. Changes:\n\n{body_lines}\n\n"
                    "Only factory-owned files and entries change; it doesn't run the maintenance routine. It merges "
                    "once CI passes: in the repo's next maintenance run (see `.factory/MAINTENANCE.md`), or when "
                    "the owner runs `./factory-sync.py --apply`.")
            if pr:
                gh(f"repos/{repo}/pulls/{pr['number']}", "PATCH", {"title": msg[:72], "body": body})
                number = pr["number"]
            else:
                try:
                    number = gh(f"repos/{repo}/pulls", "POST",
                                {"title": msg[:72], "head": BRANCH, "base": default, "body": body})["number"]
                except RuntimeError:
                    # gh() retries a 5xx, and a POST that did succeed the first time then answers 422
                    # ("A pull request already exists"): use the PR that is there.
                    again = open_pr(repo)
                    if not again:
                        raise
                    number = again["number"]
            print(f"   PR #{number}: https://github.com/{repo}/pull/{number}")
            pending_prs.append((repo, number))
        except Exception as e:  # report and continue with the other repos
            print(f"!! {repo}: {e}")
            failures[repo] = str(e)
            if repo not in retried:
                retried.add(repo)
                queue.append(repo)

    if apply and not merge and pending_prs:
        print(f"\n{len(pending_prs)} PR(s) opened or updated, not merged (--no-merge).")
    if merge and pending_prs:
        print(f"\nWaiting up to {CHECK_WAIT_SECONDS}s for CI on {len(pending_prs)} PR(s)...")
        started = time.time()
        deadline = started + CHECK_WAIT_SECONDS
        waiting = list(pending_prs)
        rerun = {}  # PR -> when this run re-ran its failed jobs
        time.sleep(30)
        while waiting:
            still = []
            for repo, number in waiting:
                try:
                    pr = gh(f"repos/{repo}/pulls/{number}")
                    if pr["state"] != "open":
                        print(f"   {repo}#{number}: {pr['state']}")
                        sync_prs.pop(repo, None)
                        continue
                    state = checks_state(repo, pr["head"]["sha"])
                    if state == "success":
                        # A green sync PR changes only factory-owned files, so a needs-human label doesn't hold
                        # it: maintenance runs added it when they couldn't merge (no merge tool, a denied merge).
                        if "needs-human" in [l["name"] for l in pr["labels"]]:
                            gh(f"repos/{repo}/issues/{number}/labels/needs-human", "DELETE", check=False)
                            print(f"   {repo}#{number}: CI passed, removed needs-human")
                        gh(f"repos/{repo}/pulls/{number}/merge", "PUT",
                           {"merge_method": "squash", "sha": pr["head"]["sha"]})
                        gh(f"repos/{repo}/git/refs/heads/{BRANCH}", "DELETE", check=False)
                        print(f"   {repo}#{number}: CI passed, merged")
                        sync_prs.pop(repo, None)
                    elif state == "none":
                        if time.time() > started + 300:  # give checks 5 minutes to appear
                            needs_human(repo, number, "no CI checks ran on this PR.")
                            print(f"   {repo}#{number}: no CI checks, labeled needs-human")
                        else:
                            still.append((repo, number))
                    elif state == "pending":
                        still.append((repo, number))
                    elif (repo, number) not in rerun:
                        # A sync PR changes only factory-owned files, so a failure is usually the build's
                        # network (2026-11-30: Maven Central 429s with 51 PRs building at once). Re-run the
                        # failed jobs once before asking the owner.
                        rerun[(repo, number)] = time.time()
                        sha = pr["head"]["sha"]
                        for wr in gh(f"repos/{repo}/actions/runs?head_sha={sha}&per_page=20").get("workflow_runs", []):
                            if wr.get("conclusion") not in (None, "success", "skipped", "neutral"):
                                gh(f"repos/{repo}/actions/runs/{wr['id']}/rerun-failed-jobs", "POST", check=False)
                        print(f"   {repo}#{number}: CI {state}, re-running the failed jobs once")
                        still.append((repo, number))
                    elif time.time() < rerun[(repo, number)] + 120:  # the re-run's checks may not have started yet
                        still.append((repo, number))
                    else:
                        needs_human(repo, number, f"CI {state} (also after re-running the failed jobs).")
                        print(f"   {repo}#{number}: CI {state}, labeled needs-human")
                except Exception as e:
                    print(f"!! {repo}#{number}: {e}")
                    failures[repo] = f"merge check of #{number}: {e}"
            waiting = still
            if waiting and time.time() > deadline:
                for repo, number in waiting:
                    print(f"   {repo}#{number}: CI still running, left for the next run")
                break
            if waiting:
                time.sleep(30)

    print(f"\n{len(drifted)} of {len(repos)} repo(s) drifted." + ("" if apply or not drifted else " Run with --apply to fix."))
    if args:
        print("\n(Findings issues are only synced when every managed repo is checked.)")
    else:
        try:
            sync_issues(*findings(repos, failures, sync_prs), apply)
        except Exception as e:
            print(f"!! findings: {e}")
        try:
            sync_ci_issues(repos, apply)
        except Exception as e:
            print(f"!! red CI issues: {e}")
    try:
        sync_agents_issues(agents_stale, apply)
    except Exception as e:
        print(f"!! AGENTS.md issues: {e}")
    digest_and_weekly(repos)
    run("rm", "-rf", str(work), check=False)


if __name__ == "__main__":
    main()
