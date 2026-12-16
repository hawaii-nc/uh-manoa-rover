#!/bin/bash
# Pose every avatar in people/ with a set of Rocketbox animations -> people/posed/<avatar>__<pose>.blend
cd "$(dirname "$0")/.."
A=${ROCKETBOX:-/home/user/microsoft/microsoft-rocketbox}/Assets/Animations
POSES="walk_a:walk_neutral_01:25 walk_b:walk_neutral_02:70 walk_fast:walk_fast_01:40 walk_cool:walk_cool_01:55 stand:idle_neutral_01:50 wait:idle_waiting_01:50 phone:cell_phone_textmessage:50 talk:gestic_talk_neutral_01:40"
for d in people/*_Adult_*; do
  av=$(basename $d); s=m; [[ $av == Female* ]] && s=f
  for p in $POSES; do IFS=: read tag stem pct <<<"$p"
    f=$(find $A -name "${s}_${stem}.max.fbx" | head -1)
    out=people/posed/${av}__${tag}.blend
    [ -f "$out" ] || echo "python3 scripts/pose_person.py -- $d $f $pct $out >/dev/null 2>&1"
  done
done | xargs -P4 -I{} bash -c "{}"
ls people/posed | wc -l
