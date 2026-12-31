#!/bin/bash
# Every command is on one line (no backslash continuations) so pasting can't merge lines.

# --- Java 25 (the base image only has OpenJDK 21) ---
# Exiting here fails the whole run before Claude starts. apt is retried (a transient mirror failure, mcp-apps-demo 2026-11-10) and time-boxed: on 2026-12-01 the apt mirror stalled for minutes per attempt and the 4 untimed attempts failed every run after 13-20 minutes.
JDK=/usr/lib/jvm/java-25-openjdk-amd64
APT_OK=0; for i in 1 2; do timeout 150 apt-get update -qq -o Acquire::http::Timeout=20 && APT_OK=1 && timeout 300 apt-get install -y -qq -o Acquire::http::Timeout=20 openjdk-25-jdk-headless && break; echo "apt attempt $i failed"; sleep 10; done
# Fallback: Temurin 25 from GitHub releases, at the apt package's path so the environment's JAVA_HOME stays valid ---
[ -x "$JDK/bin/java" ] || { echo "apt JDK install failed; installing Temurin 25 from GitHub"; rm -rf "$JDK" && mkdir -p "$JDK" && curl -fsSL --retry 3 --connect-timeout 20 "https://api.adoptium.net/v3/binary/latest/25/ga/linux/x64/jdk/hotspot/normal/eclipse" | tar -xz --strip-components=1 -C "$JDK" && update-alternatives --install /usr/bin/java java "$JDK/bin/java" 2500 && update-alternatives --install /usr/bin/javac javac "$JDK/bin/javac" 2500; }
[ -x "$JDK/bin/java" ] || { echo "ERROR: no Java 25 from apt or Temurin"; exit 1; }
update-alternatives --set java "$JDK/bin/java" || true
java -version

# --- shellcheck: the Heroku buildpack routines validate with it ---
if [ "$APT_OK" = 1 ]; then timeout 180 apt-get install -y -qq -o Acquire::http::Timeout=20 shellcheck || echo "shellcheck install failed (non-fatal)"; else echo "apt unavailable; skipping shellcheck (non-fatal)"; fi

# --- Scala Native toolchain: the packages buildpack-scala-native installs on Heroku, so Scala Native projects (json-paste) can run nativeLink; liburing-dev makes kyo-net's io_uring shim real (projects#103) ---
if [ "$APT_OK" = 1 ]; then timeout 240 apt-get install -y -qq -o Acquire::http::Timeout=20 clang libssl-dev liburing-dev zlib1g-dev || echo "Scala Native toolchain install failed (non-fatal)"; else echo "apt unavailable; skipping the Scala Native toolchain (non-fatal)"; fi

# --- Blood: Blood repos build with `blood`, which compiles through Clang (installed above) and links with lld. The installer puts the latest release in ~/.blood. `blood` on PATH is a wrapper that runs whatever version the project pins (`toolchain:` in the nearest workspace.blood, else package.blood), installing it first when it's missing (only some commands download it themselves; `--version` doesn't, #134): on its own, a newer `blood` refuses pins below its minimum (0.0.23 refuses anything older; jamesward/skills#107) and doesn't download when run by an agent. A BLOOD_TOOLCHAIN that is already set wins ---
if [ "$APT_OK" = 1 ]; then timeout 120 apt-get install -y -qq -o Acquire::http::Timeout=20 lld || echo "lld install failed (non-fatal)"; fi
BLOOD_WRAPPER="$(cat <<'EOF'
#!/bin/sh
pin() { [ ! -f "$1" ] || sed -n -e 's,//.*,,' -e 's/^\(.*[^A-Za-z0-9_]\)\{0,1\}toolchain[[:space:]]*:[[:space:]]*"\([0-9][0-9.]*\)".*/\2/p' "$1" | head -n 1; }
if [ -z "${BLOOD_TOOLCHAIN:-}" ]; then
  dir="$PWD"; ws=""; pkg=""
  while :; do
    [ -n "$ws" ] || ws="$(pin "$dir/workspace.blood")"
    [ -n "$pkg" ] || pkg="$(pin "$dir/package.blood")"
    [ -n "$dir" ] || break
    dir="${dir%/*}"
  done
  version="${ws:-$pkg}"
  [ -z "$version" ] || export BLOOD_TOOLCHAIN="$version"
fi
export BLOOD_TOOLCHAIN_AUTO="${BLOOD_TOOLCHAIN_AUTO:-1}"
case "${BLOOD_TOOLCHAIN:-}" in
  [0-9]*) [ "$BLOOD_TOOLCHAIN_AUTO" != 1 ] || [ -d "$HOME/.blood/toolchains/v$BLOOD_TOOLCHAIN" ] ||
    BLOOD_TOOLCHAIN=local "$HOME/.blood/bin/blood" toolchain install "$BLOOD_TOOLCHAIN" >&2 ;;
esac
exec "$HOME/.blood/bin/blood" "$@"
EOF
)"
BLOOD_INSTALL="$(mktemp)" && curl -fsSL --retry 3 --connect-timeout 20 -o "$BLOOD_INSTALL" https://github.com/anomalyco/blood/raw/HEAD/tools/install/install.sh && timeout 300 sh "$BLOOD_INSTALL" && rm -f /usr/local/bin/blood && printf '%s\n' "$BLOOD_WRAPPER" > /usr/local/bin/blood && chmod +x /usr/local/bin/blood && blood --version || echo "Blood install failed (non-fatal)"; rm -f "$BLOOD_INSTALL"

# --- Pkl CLI: repos with workflows written in Pkl regenerate their YAML with it (Java build, from the mirror). The wrapper gives Pkl the cloud proxy's CA (pklgha#12), which package:// fetches need ---
PKL_VERSION=0.32.2
PKL_PATH="org/pkl-lang/pkl-cli/$PKL_VERSION/pkl-cli-$PKL_VERSION-all.jar"
mkdir -p /opt/pkl && { curl -fsSL -o /opt/pkl/pkl.jar "https://maven-central.storage-download.googleapis.com/maven2/$PKL_PATH" || curl -fsSL -o /opt/pkl/pkl.jar "https://repo1.maven.org/maven2/$PKL_PATH"; } && printf '%s\n' '#!/bin/sh' '[ -s /root/.ccr/ca-bundle.crt ] && [ ! -e "$HOME/.pkl/cacerts/ca-bundle.crt" ] && mkdir -p "$HOME/.pkl/cacerts" && cp /root/.ccr/ca-bundle.crt "$HOME/.pkl/cacerts/"' 'exec java --enable-native-access=ALL-UNNAMED -jar /opt/pkl/pkl.jar "$@"' > /usr/local/bin/pkl && chmod +x /usr/local/bin/pkl && pkl --version || echo "Pkl CLI install failed (non-fatal)"

# --- Chromium on PATH: browser tests (e.g. kyo-browser in json-paste) use a system Chrome when one is on PATH; the image's Playwright Chromium is in a versioned dir ---
PW_CHROME="$(find /opt/pw-browsers -path '*chromium-*' -type f -name chrome -perm -u+x 2>/dev/null | sort -V | tail -1)"
if [ -n "$PW_CHROME" ]; then ln -sf "$PW_CHROME" /usr/local/bin/chromium && echo "chromium -> $PW_CHROME"; else echo "WARNING: no Playwright Chromium under /opt/pw-browsers; browser tests will try to download Chrome"; fi

# --- sbt: prefer the Google Maven Central mirror, fall back to Maven Central ---
mkdir -p "$HOME/.sbt" "$HOME/.config/sbt"
REPOS="$HOME/.sbt/repositories"
echo '[repositories]' > "$REPOS"
echo '  local' >> "$REPOS"
echo '  google-maven-central: https://maven-central.storage-download.googleapis.com/maven2/' >> "$REPOS"
echo '  maven-central' >> "$REPOS"
echo '-Dsbt.override.build.repos=true' > "$HOME/.config/sbt/sbtopts"
echo "--- $REPOS:"; cat "$REPOS"
[ "$(wc -l < "$REPOS")" -eq 4 ] || { echo "ERROR: unexpected $REPOS"; exit 1; }

# --- Gradle: prefer the Google Maven Central mirror (init script); the build's repositories stay as fallbacks ---
mkdir -p "$HOME/.gradle/init.d"
printf '%s\n' '// Cloud environment only: prefer the Google Maven Central mirror; the build'"'"'s own repositories stay as fallbacks.' 'val googleMirror = "https://maven-central.storage-download.googleapis.com/maven2/"' 'fun RepositoryHandler.preferGoogleMirror() {' '    if (any { it.name == "GoogleMavenCentralMirror" }) return' '    val repo = maven { name = "GoogleMavenCentralMirror"; url = uri(googleMirror) }' '    remove(repo)' '    addFirst(repo)' '}' 'beforeSettings {' '    pluginManagement.repositories.preferGoogleMirror()' '    pluginManagement.repositories.gradlePluginPortal()' '}' 'settingsEvaluated {' '    if (dependencyResolutionManagement.repositories.isNotEmpty()) dependencyResolutionManagement.repositories.preferGoogleMirror()' '}' 'allprojects {' '    afterEvaluate {' '        if (repositories.isNotEmpty()) repositories.preferGoogleMirror()' '        if (buildscript.repositories.isNotEmpty()) buildscript.repositories.preferGoogleMirror()' '    }' '}' > "$HOME/.gradle/init.d/google-maven-central.init.gradle.kts"
grep -q GoogleMavenCentralMirror "$HOME/.gradle/init.d/google-maven-central.init.gradle.kts" || { echo "ERROR: Gradle init script"; exit 1; }

# --- Maven: prefer the Google Maven Central mirror (active profile); Maven Central stays the fallback ---
mkdir -p "$HOME/.m2"
printf '%s\n' '<settings>' '  <!-- Cloud environment only: prefer the Google Maven Central mirror; Maven Central stays the fallback. -->' '  <profiles>' '    <profile>' '      <id>google-maven-central</id>' '      <repositories>' '        <repository><id>google-maven-central</id><url>https://maven-central.storage-download.googleapis.com/maven2/</url><snapshots><enabled>false</enabled></snapshots></repository>' '      </repositories>' '      <pluginRepositories>' '        <pluginRepository><id>google-maven-central</id><url>https://maven-central.storage-download.googleapis.com/maven2/</url><snapshots><enabled>false</enabled></snapshots></pluginRepository>' '      </pluginRepositories>' '    </profile>' '  </profiles>' '  <activeProfiles><activeProfile>google-maven-central</activeProfile></activeProfiles>' '</settings>' > "$HOME/.m2/settings.xml"
grep -q google-maven-central "$HOME/.m2/settings.xml" || { echo "ERROR: Maven settings"; exit 1; }

# --- sbt-native-image (jamesward/mcp): its bundled Coursier launcher downloads its own jars from repo1.maven.org, ignoring the resolver setup, and got HTTP 429 (projects#74). Put them in Coursier's cache from the mirror, at the repo1 paths the launcher looks up. 2.0.3 is the launcher sbt-native-image 0.7.0 bundles ---
CS_LAUNCHER_VERSION=2.0.3
CS_CACHE="${COURSIER_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/coursier/v1}/https/repo1.maven.org/maven2"
CS_URLS="$(curl -fsSL "https://github.com/coursier/coursier/releases/download/v$CS_LAUNCHER_VERSION/coursier" | python3 -c 'import io, sys, zipfile; sys.stdout.write(zipfile.ZipFile(io.BytesIO(sys.stdin.buffer.read())).read("coursier/bootstrap/launcher/bootstrap-jar-urls").decode())')" || CS_URLS=""
CS_OK=0; CS_FAILED=0; for u in $CS_URLS; do case "$u" in https://repo1.maven.org/maven2/*) p="${u#https://repo1.maven.org/maven2/}"; if [ -s "$CS_CACHE/$p" ] || { mkdir -p "$(dirname "$CS_CACHE/$p")" && curl -fsSL -o "$CS_CACHE/$p.part" "https://maven-central.storage-download.googleapis.com/maven2/$p" && mv "$CS_CACHE/$p.part" "$CS_CACHE/$p"; }; then CS_OK=$((CS_OK + 1)); else rm -f "$CS_CACHE/$p.part"; CS_FAILED=$((CS_FAILED + 1)); fi ;; esac; done
echo "Coursier $CS_LAUNCHER_VERSION launcher jars in $CS_CACHE: $CS_OK cached, $CS_FAILED failed (non-fatal)"

# --- Pre-download sbt itself so sessions don't fetch it (cached with the environment) ---
SBT_VERSION=2.0.10
WARM="$(mktemp -d)"
mkdir -p "$WARM/project"
echo "sbt.version=$SBT_VERSION" > "$WARM/project/build.properties"
LAUNCH_PATH="org/scala-sbt/sbt-launch/$SBT_VERSION/sbt-launch-$SBT_VERSION.jar"
curl -fsSL -o "$WARM/sbt-launch.jar" "https://maven-central.storage-download.googleapis.com/maven2/$LAUNCH_PATH" || curl -fsSL -o "$WARM/sbt-launch.jar" "https://repo1.maven.org/maven2/$LAUNCH_PATH"
(cd "$WARM" && test -s sbt-launch.jar && timeout 240 java -Duser.home="$HOME" -Dsbt.repository.config="$REPOS" -Dsbt.override.build.repos=true -jar sbt-launch.jar about < /dev/null) || echo "sbt pre-download failed (non-fatal)"
rm -rf "$WARM"
ls "$HOME/.sbt/boot" || echo "WARNING: sbt was not pre-downloaded"

exit 0
