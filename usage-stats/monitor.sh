#!/usr/bin/env bash
# Logs Jetson resource usage to a CSV while the translator runs.
# Stop with Ctrl+C to print a summary.
#
# Usage: sudo ./monitor.sh [interval_seconds] [output.csv]
#   sudo ./monitor.sh                 # every 2 s, monitor_<date>.csv
#   sudo ./monitor.sh 5 big_video.csv

set -u
INTERVAL="${1:-2}"
OUT="${2:-monitor_$(date +%Y%m%d_%H%M%S).csv}"
TEGRASTATS="${TEGRASTATS:-tegrastats}"
INTERVAL_MS=$(awk "BEGIN { print int($INTERVAL * 1000) }")

echo "time,ram_used_mb,ram_total_mb,swap_used_mb,cpu_avg_pct,cpu_max_core_pct,gpu_pct,emc_pct,gpu_temp_c,tj_temp_c,power_mw,app_rss_mb" > "$OUT"

summary() {
    echo
    echo "=== Summary ($OUT) ==="
    awk -F, 'NR > 1 {
        n++
        if ($2 > ram_max) ram_max = $2; ram_total = $3
        if (n == 1) swap_start = $4; if ($4 > swap_max) swap_max = $4
        cpu += $5; core += $6; gpu += $7; emc += $8; power += $11
        if ($7 >= 50) gpu_busy++
        if ($6 >= 90 && $7 < 30) cpu_bound++
        if ($10 > tj_max) tj_max = $10
        if ($12 > rss_max) rss_max = $12
    }
    END {
        if (n == 0) { print "No samples."; exit }
        printf "Samples:            %d\n", n
        printf "RAM peak:           %d / %d MB (headroom %d MB)\n", ram_max, ram_total, ram_total - ram_max
        printf "Swap:               %d MB at start, %d MB peak\n", swap_start, swap_max
        printf "App process peak:   %d MB (CPU side only; GPU memory not included)\n", rss_max
        printf "CPU average:        %.0f%% (busiest core averages %.0f%%)\n", cpu / n, core / n
        printf "GPU average:        %.0f%% (busy >=50%% in %.0f%% of samples)\n", gpu / n, 100 * gpu_busy / n
        printf "Memory bus (EMC):   %.0f%%\n", emc / n
        printf "Max temperature:    %.1f C (tj)\n", tj_max
        printf "Average power:      %.1f W\n", power / n / 1000
        print ""
        print "Hints:"
        if (100 * cpu_bound / n > 30)
            printf "- %.0f%% of the time one CPU core was maxed while the GPU idled: CPU-bound phases\n  (audio extraction, Whisper preprocessing, Piper TTS, ffmpeg).\n", 100 * cpu_bound / n
        if (gpu / n > 70)
            print "- GPU busy most of the time: the GPU is the limit, which is the ideal case."
        if (swap_max - swap_start > 500)
            print "- Swap grew by more than 500 MB: lower CHUNK_MAX_SECONDS or raise MEMORY_RESERVE_MB."
        if (ram_total - ram_max > 4000)
            print "- More than 4 GB RAM never used: memory is not a constraint."
        if (tj_max > 85)
            print "- Temperature above 85 C: possible thermal throttling, check cooling/fan."
    }' "$OUT"
}
trap 'summary; exit 0' INT TERM

re_ram='RAM ([0-9]+)/([0-9]+)MB'
re_swap='SWAP ([0-9]+)/'
re_cpu='CPU \[([^]]*)\]'
re_gpu='GR3D_FREQ ([0-9]+)%'
re_emc='EMC_FREQ ([0-9]+)%'
re_gpu_temp='gpu@([0-9.]+)C'
re_tj='tj@([0-9.]+)C'
re_power='VDD_IN ([0-9]+)mW'

echo "Logging every ${INTERVAL}s to $OUT (Ctrl+C to stop)"
printf "%-8s %11s %7s %5s %5s %5s %6s %7s %8s\n" time ram_mb swap_mb cpu core gpu temp power app_mb

$TEGRASTATS --interval "$INTERVAL_MS" | while read -r line; do
    ram_used=0 ram_total=0 swap=0 cpus="" gpu=0 emc=0 gpu_temp=0 tj=0 power=0
    [[ $line =~ $re_ram ]] && ram_used=${BASH_REMATCH[1]} && ram_total=${BASH_REMATCH[2]}
    [[ $line =~ $re_swap ]] && swap=${BASH_REMATCH[1]}
    [[ $line =~ $re_cpu ]] && cpus=${BASH_REMATCH[1]}
    [[ $line =~ $re_gpu ]] && gpu=${BASH_REMATCH[1]}
    [[ $line =~ $re_emc ]] && emc=${BASH_REMATCH[1]}
    [[ $line =~ $re_gpu_temp ]] && gpu_temp=${BASH_REMATCH[1]}
    [[ $line =~ $re_tj ]] && tj=${BASH_REMATCH[1]}
    [[ $line =~ $re_power ]] && power=${BASH_REMATCH[1]}

    # CPU list looks like "12%@2035,4%@2035,off,..." -> average and busiest core
    read -r cpu_avg cpu_max < <(echo "$cpus" | tr ',' '\n' | awk -F% '/%/ { s += $1; n++; if ($1 > m) m = $1 }
                                                                   END { printf "%.0f %d\n", (n ? s / n : 0), m }')

    # Memory of the translator process (visible from the host)
    rss=0
    pid=$(pgrep -f "app.main" | head -n 1)
    if [[ -n $pid && -r /proc/$pid/status ]]; then
        rss=$(awk '/^VmRSS:/ { print int($2 / 1024) }' "/proc/$pid/status")
    fi

    now=$(date +%H:%M:%S)
    echo "$now,$ram_used,$ram_total,$swap,$cpu_avg,$cpu_max,$gpu,$emc,$gpu_temp,$tj,$power,$rss" >> "$OUT"
    printf "%-8s %5s/%-5s %7s %4s%% %4s%% %4s%% %5sC %6sW %7s\n" \
        "$now" "$ram_used" "$ram_total" "$swap" "$cpu_avg" "$cpu_max" "$gpu" "$tj" \
        "$(awk "BEGIN { printf \"%.1f\", $power / 1000 }")" "$rss"
done
summary