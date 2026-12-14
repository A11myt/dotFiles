#!/usr/bin/env bash
# shellcheck source=/dev/null  # log.sh liegt nach stow in ~/.config/scripts/
source "$HOME/.config/scripts/log.sh"

LAT="49.66"
LON="9.00"

# fester Pfad: lock/LockContent.qml liest ihn (QS_WEATHER_CACHE nur für Tests)
CACHE="${QS_WEATHER_CACHE:-/tmp/qs-weather.json}"
# Stand für `quellen`/dotdoctor (scripts/quelle.py); $1 = Stand, Rest = Meldung
stand() { python3 -I "$(dirname "$0")/quelle.py" setze wetter "$@" 2>/dev/null || true; }
URL="https://api.open-meteo.com/v1/forecast?latitude=${LAT}&longitude=${LON}&current_weather=true"

# Cache jünger als 9 min → kein Netzabruf (Intervall im Widget: 10 min); --refresh (quellen pruefe) ruft immer ab
if [[ ${1:-} != --refresh && -f "$CACHE" && -n "$(find "$CACHE" -mmin -9 2>/dev/null)" ]]; then
  cat "$CACHE"
  exit 0
fi

JSON="$(curl -fsS --connect-timeout 2 --max-time 3 "$URL" 2>/dev/null)"
RC=$?

if [[ $RC -ne 0 || -z "$JSON" ]]; then
  log_error "curl failed (exit $RC) — using cache or placeholder"
  if [[ -f "$CACHE" ]]; then stand fehler "Open-Meteo nicht erreichbar (curl $RC)" --aus-cache
  else stand fehler "Open-Meteo nicht erreichbar (curl $RC)"; fi
  [[ -f "$CACHE" ]] && cat "$CACHE" || echo '{"text":"?","tooltip":"weather unavailable"}'
  exit 0
fi

temp="$(echo "$JSON" | jq -r '.current_weather.temperature // empty')"
code="$(echo "$JSON" | jq -r '.current_weather.weathercode // empty')"
is_day="$(echo "$JSON" | jq -r '.current_weather.is_day // 1')"

if [[ -z "$temp" || -z "$code" ]]; then
  log_error "jq parse failed — temp='$temp' code='$code'"
  stand fehler "Antwort von Open-Meteo unverständlich"
  [[ -f "$CACHE" ]] && cat "$CACHE" || echo '{"text":"?","tooltip":"parse error"}'
  exit 0
fi

# WMO code -> condition key
cond="cloudy"
case "$code" in
  0) cond="sunny" ;;
  1|2|3) cond="cloudy" ;;
  45|48) cond="foggy" ;;
  51|53|55|56|57|61|63|65|66|67|80|81|82) cond="rainy" ;;
  71|73|75|77|85|86) cond="snowy" ;;
  95|96|99) cond="thunder" ;;
  *) cond="cloudy" ;;
esac

# Nerd Font icon in plain text (no special punctuation)
icon="󰖐"
case "$cond" in
  sunny)   icon="󰖙 " ;;
  cloudy)  icon="󰖐 " ;;
  rainy)   icon="󰖗 " ;;
  snowy)   icon="󰖘 " ;;
  foggy)   icon="󰖑 " ;;
  thunder) icon="󰙾 " ;;
esac

t_int="$(printf "%.0f" "$temp" 2>/dev/null || echo "?")"
daytxt="day"; [[ "$is_day" == "0" ]] && daytxt="night"

OUT="$(jq -nc \
  --arg text "${icon} ${t_int}C" \
  --arg tooltip "Open-Meteo code ${code} ${daytxt}" \
  '{text:$text, tooltip:$tooltip}')"

echo "$OUT" > "$CACHE"
stand ok
cat "$CACHE"
