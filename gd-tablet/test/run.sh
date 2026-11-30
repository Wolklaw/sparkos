#!/usr/bin/env bash
# Compiles the plain-Java part of the app (everything that does not touch Android) with the tests and runs them on the JVM.
#   bash gd-tablet/test/run.sh
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
if ! command -v javac >/dev/null 2>&1; then
    for j in "$HOME/.local/share/gd-tablet-build/jdk17" "$HOME/.local/share/nova-build/jdk17"; do
        [ -x "$j/bin/javac" ] && export PATH="$j/bin:$PATH" && break
    done
fi
out="$(mktemp -d)"
trap 'rm -rf "$out"' EXIT
src=("$here"/src/dev/wolklaw/gdtablet/{Json,HubProto,Config,Session,LoginGuard,Commands,Status,HubLink,HubWorker,LoginScript,HttpTransport}.java)
javac -nowarn -d "$out" "${src[@]}" "$here/test/dev/wolklaw/gdtablet/TestMain.java"
java -cp "$out" dev.wolklaw.gdtablet.TestMain
