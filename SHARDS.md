# Shard health — `playtime_raw/` · QTPD (SteamQHPP)

_Generated 2026-12-31 14:54 UTC by `shard_health.py`._

## Status

- 🟢 OK: every shard and data file is well under 100 MB, and the shards are evenly distributed.

## Summary

| Metric | Value |
|---|---|
| Shards | 64 (non-empty 64) |
| shard_ver | [2] |
| Total games | 106,812 |
| Games/shard | min 1594 · median 1667 · max 1740 (max/mean 1.04) |
| Size/shard | min 20.39 MB · median 23.78 MB · **max 27.36 MB** |
| Headroom on biggest | 72.6 MB under the 100 MB limit |
| Bytes/game | ~16.1 KB |
| Games-to-100MB (per shard) | ~6,359 |
| Addressable universe (≥5 reviews) | 106,717 → ~1,667/shard at full coverage |
| **Projected max shard at full coverage** | **~26 MB** |

## Other data files

Top-level JSON files, and the biggest file in each other data folder, from 10 MB up.

| File | Size | % of 100 MB |
|---|---:|---:|
| `games.json` | 48.44 MB | 48.4% |
| `pics.json` | 47.00 MB | 47.0% |
| `hltb.json` | 40.10 MB | 40.1% |
| `updates.json` | 27.10 MB | 27.1% |
| `trailers.json` | 25.46 MB | 25.5% |
| `tags.json` | 23.59 MB | 23.6% |
| `prices.json` | 22.22 MB | 22.2% |
| `upcoming.json` | 20.96 MB | 21.0% |
| `pics_upcoming.json` | 20.24 MB | 20.2% |
| `recent.json` | 15.74 MB | 15.7% |

## Rotation (time since each shard's last full pass)

| Metric | Value |
|---|---|
| Freshest shard | 2.5 h |
| **Median shard age** | **351.2 h** |
| p90 | 894.0 h |
| **Stalest shard** | **1137.7 h** |
| Inside 8 h | 2/64 shards |
| Inside 24 h | 8/64 shards |
| Inside 48 h | 13/64 shards |

_Rotation caps playtime freshness: no game can be refreshed more often than its shard is opened. The ladder's fastest tier promises a 1-day refresh, so a median above ~24 h means that tier is unreachable no matter how much budget the run has. Track this after any change to `RUN_MINUTES`, the cron, or `MAX_SHARDS_PER_RUN`._

## Per-shard

| Bucket | Games | Size | % of 100 MB | Last full pass (UTC) |
|---:|---:|---:|---:|---|
| 00 | 1,704 | 23.20 MB | 23.2% | 2026-12-08 14:20 |
| 01 | 1,672 | 23.94 MB | 23.9% | 2026-12-19 02:17 |
| 02 | 1,704 | 23.62 MB | 23.6% | 2026-11-29 21:19 |
| 03 | 1,634 | 21.53 MB | 21.5% | 2026-12-25 23:51 |
| 04 | 1,656 | 24.29 MB | 24.3% | 2026-12-09 02:52 |
| 05 | 1,653 | 23.35 MB | 23.3% | 2026-12-06 20:43 |
| 06 | 1,739 | 26.18 MB | 26.2% | 2026-11-21 17:44 |
| 07 | 1,667 | 21.67 MB | 21.7% | 2026-11-24 08:56 |
| 08 | 1,654 | 27.36 MB | 27.4% | 2026-12-19 21:39 |
| 09 | 1,668 | 26.32 MB | 26.3% | 2026-12-31 12:22 |
| 10 | 1,740 | 23.70 MB | 23.7% | 2026-12-30 19:04 |
| 11 | 1,621 | 21.15 MB | 21.2% | 2026-12-24 04:23 |
| 12 | 1,691 | 23.78 MB | 23.8% | 2026-12-16 23:40 |
| 13 | 1,740 | 23.16 MB | 23.2% | 2026-12-17 04:51 |
| 14 | 1,644 | 22.02 MB | 22.0% | 2026-12-07 03:07 |
| 15 | 1,658 | 24.21 MB | 24.2% | 2026-12-06 10:46 |
| 16 | 1,704 | 25.65 MB | 25.6% | 2026-12-30 09:56 |
| 17 | 1,669 | 23.08 MB | 23.1% | 2026-12-26 22:58 |
| 18 | 1,732 | 23.25 MB | 23.3% | 2026-12-16 01:48 |
| 19 | 1,647 | 20.39 MB | 20.4% | 2026-12-16 12:39 |
| 20 | 1,686 | 26.00 MB | 26.0% | 2026-12-05 00:43 |
| 21 | 1,671 | 22.14 MB | 22.1% | 2026-11-21 02:54 |
| 22 | 1,652 | 22.30 MB | 22.3% | 2026-12-30 07:21 |
| 23 | 1,637 | 21.94 MB | 21.9% | 2026-11-23 10:24 |
| 24 | 1,638 | 23.34 MB | 23.3% | 2026-12-06 02:24 |
| 25 | 1,716 | 25.15 MB | 25.2% | 2026-11-23 11:49 |
| 26 | 1,692 | 25.06 MB | 25.1% | 2026-12-18 01:13 |
| 27 | 1,700 | 27.34 MB | 27.3% | 2026-12-03 10:35 |
| 28 | 1,695 | 22.19 MB | 22.2% | 2026-12-30 13:28 |
| 29 | 1,665 | 23.25 MB | 23.2% | 2026-12-17 02:44 |
| 30 | 1,594 | 23.93 MB | 23.9% | 2026-12-23 03:42 |
| 31 | 1,616 | 22.66 MB | 22.7% | 2026-11-18 03:03 |
| 32 | 1,700 | 24.76 MB | 24.8% | 2026-12-31 00:22 |
| 33 | 1,631 | 23.44 MB | 23.4% | 2026-12-30 21:26 |
| 34 | 1,679 | 23.87 MB | 23.9% | 2026-12-10 22:07 |
| 35 | 1,619 | 25.64 MB | 25.6% | 2026-12-09 02:15 |
| 36 | 1,645 | 24.54 MB | 24.5% | 2026-12-01 09:45 |
| 37 | 1,640 | 21.58 MB | 21.6% | 2026-11-26 21:06 |
| 38 | 1,665 | 23.76 MB | 23.8% | 2026-12-20 15:24 |
| 39 | 1,624 | 22.76 MB | 22.8% | 2026-12-20 21:51 |
| 40 | 1,699 | 24.97 MB | 25.0% | 2026-12-08 01:45 |
| 41 | 1,677 | 21.27 MB | 21.3% | 2026-12-31 05:19 |
| 42 | 1,738 | 25.46 MB | 25.5% | 2026-12-31 08:00 |
| 43 | 1,690 | 25.87 MB | 25.9% | 2026-12-19 10:20 |
| 44 | 1,644 | 24.16 MB | 24.2% | 2026-11-28 11:42 |
| 45 | 1,648 | 23.46 MB | 23.5% | 2026-11-22 02:21 |
| 46 | 1,697 | 25.61 MB | 25.6% | 2026-12-29 21:52 |
| 47 | 1,657 | 25.98 MB | 26.0% | 2026-12-30 03:46 |
| 48 | 1,604 | 23.48 MB | 23.5% | 2026-12-22 12:47 |
| 49 | 1,670 | 24.23 MB | 24.2% | 2026-12-09 13:49 |
| 50 | 1,599 | 22.84 MB | 22.8% | 2026-12-21 04:02 |
| 51 | 1,667 | 24.49 MB | 24.5% | 2026-12-23 13:42 |
| 52 | 1,646 | 24.10 MB | 24.1% | 2026-11-30 16:00 |
| 53 | 1,651 | 21.78 MB | 21.8% | 2026-12-21 09:27 |
| 54 | 1,686 | 24.93 MB | 24.9% | 2026-11-14 05:14 |
| 55 | 1,672 | 23.45 MB | 23.4% | 2026-11-26 02:33 |
| 56 | 1,682 | 24.38 MB | 24.4% | 2026-12-30 15:33 |
| 57 | 1,705 | 23.30 MB | 23.3% | 2026-12-16 13:07 |
| 58 | 1,685 | 23.46 MB | 23.5% | 2026-12-16 22:12 |
| 59 | 1,651 | 22.34 MB | 22.3% | 2026-11-26 01:41 |
| 60 | 1,692 | 25.22 MB | 25.2% | 2026-12-23 22:24 |
| 61 | 1,663 | 25.35 MB | 25.3% | 2026-12-31 06:27 |
| 62 | 1,661 | 25.16 MB | 25.2% | 2026-12-27 09:35 |
| 63 | 1,666 | 24.39 MB | 24.4% | 2026-12-25 19:51 |

_Buckets rotate; **max shard size** vs the 100 MB limit is what this file exists to protect. But shard age is NOT merely cosmetic — this note used to say a shard being several days old is normal, and that assumption hid a real fault: rotation had drifted to a 46 h median / 81 h worst, which made the ladder's 1-day fast-lane tier unreachable by construction. See Rotation above._

