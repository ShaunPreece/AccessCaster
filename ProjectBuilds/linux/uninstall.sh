#!/bin/sh
# Uninstall AccessCaster for this user. install.py writes this file into the install folder with
# each placeholder below replaced by the path it installed to, so it removes exactly what was
# installed. The user's settings and profiles are kept.
set -u

root=@ROOT@
launcher=@LAUNCHER@
desktop=@DESKTOP@
icons=@ICONS@
app_id=@APP_ID@
data=@DATA@
lock=@LOCK@
tag=@TAG@

# The app holds this lock while it runs. flock comes with util-linux; without it nothing is checked.
if command -v flock >/dev/null 2>&1 && ! flock -n "$lock" true 2>/dev/null; then
    echo "AccessCaster is running, in this account or another. Quit it, with Control+Q in its"
    echo "window, then run this again. Nothing has been removed."
    exit 1
fi

# The startup entry the app writes when it is set to start at sign-in, removed only when it
# starts this copy.
config=${XDG_CONFIG_HOME:-}
case $config in /*) ;; *) config=$HOME/.config ;; esac
autostart=$config/autostart/AccessCaster.desktop
if [ -f "$autostart" ] && grep -qF -- "$launcher" "$autostart"; then
    rm -f -- "$autostart"
fi

rm -f -- "$desktop"
for icon in "$icons"/*/apps/"$app_id".png; do
    [ -f "$icon" ] && rm -f -- "$icon"
done
if [ -f "$launcher" ] && grep -qF -- "$tag" "$launcher"; then
    rm -f -- "$launcher"
fi
rm -rf -- "$root"

echo "AccessCaster is uninstalled. Your settings and profiles are kept in $data."
echo "Delete that folder too to remove them."
