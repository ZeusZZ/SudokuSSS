#!/bin/bash
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
cd "$1"
mkdir -p .build
case "$PWD" in
    */FoldNest) files=(App/{Inventory,Artwork,Components}.swift) ;;
    */DaySprout) files=(Shared/{CalendarModel,Countdown,Illustration}.swift) ;;
    *) exit 2 ;;
esac
swiftc -D SHOWCASE -module-cache-path .build/modules "${files[@]}" website/Showcase.swift "$here/Render.swift" -o .build/render
shift
if [[ ${1:-} == --demo ]]; then
    PREVIEW_LANGUAGE=en .build/render --demo
    exit
fi
if [ "$#" -eq 0 ]; then set -- website/content/*.json; fi
for file in "$@"; do
    locale=$(basename "$file" .json)
    lang=${locale%%-*}
    case "$locale" in zh-*) lang="$locale" ;; esac
    test -f "Localization/$lang.lproj/Localizable.strings"
    PREVIEW_LANGUAGE="$lang" .build/render "$locale"
done
