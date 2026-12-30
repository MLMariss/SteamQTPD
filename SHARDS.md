# Shard health — `playtime_raw/` · QTPD (SteamQHPP)

_Generated 2026-12-30 14:42 UTC by `shard_health.py`._

## Status

- 🟢 OK: every shard and data file is well under 100 MB, and the shards are evenly distributed.

## Summary

| Metric | Value |
|---|---|
| Shards | 64 (non-empty 64) |
| shard_ver | [2] |
| Total games | 106,279 |
| Games/shard | min 1587 · median 1660 · max 1735 (max/mean 1.04) |
| Size/shard | min 20.39 MB · median 23.77 MB · **max 27.35 MB** |
| Headroom on biggest | 72.6 MB under the 100 MB limit |
| Bytes/game | ~16.1 KB |
| Games-to-100MB (per shard) | ~6,343 |
| Addressable universe (≥5 reviews) | 106,178 → ~1,659/shard at full coverage |
| **Projected max shard at full coverage** | **~26 MB** |

## Other data files

Top-level JSON files, and the biggest file in each other data folder, from 10 MB up.

| File | Size | % of 100 MB |
|---|---:|---:|
| `games.json` | 48.11 MB | 48.1% |
| `pics.json` | 46.64 MB | 46.6% |
| `hltb.json` | 39.84 MB | 39.8% |
| `hltb_igdb.json` | 31.34 MB | 31.3% |
| `updates.json` | 26.93 MB | 26.9% |
| `trailers.json` | 25.28 MB | 25.3% |
| `tags.json` | 23.43 MB | 23.4% |
| `prices.json` | 22.09 MB | 22.1% |
| `upcoming.json` | 20.62 MB | 20.6% |
| `pics_upcoming.json` | 19.92 MB | 19.9% |
| `recent.json` | 15.64 MB | 15.6% |

## Rotation (time since each shard's last full pass)

| Metric | Value |
|---|---|
| Freshest shard | 1.2 h |
| **Median shard age** | **541.0 h** |
| p90 | 1151.3 h |
| **Stalest shard** | **1539.4 h** |
| Inside 8 h | 3/64 shards |
| Inside 24 h | 5/64 shards |
| Inside 48 h | 5/64 shards |

_Rotation caps playtime freshness: no game can be refreshed more often than its shard is opened. The ladder's fastest tier promises a 1-day refresh, so a median above ~24 h means that tier is unreachable no matter how much budget the run has. Track this after any change to `RUN_MINUTES`, the cron, or `MAX_SHARDS_PER_RUN`._

## Per-shard

| Bucket | Games | Size | % of 100 MB | Last full pass (UTC) |
|---:|---:|---:|---:|---|
| 00 | 1,696 | 23.19 MB | 23.2% | 2026-12-08 14:19 |
| 01 | 1,665 | 23.94 MB | 23.9% | 2026-12-19 02:17 |
| 02 | 1,696 | 23.60 MB | 23.6% | 2026-11-29 21:19 |
| 03 | 1,629 | 21.52 MB | 21.5% | 2026-12-25 23:51 |
| 04 | 1,648 | 24.28 MB | 24.3% | 2026-12-09 02:51 |
| 05 | 1,644 | 23.33 MB | 23.3% | 2026-12-06 20:43 |
| 06 | 1,727 | 26.15 MB | 26.2% | 2026-11-18 13:17 |
| 07 | 1,660 | 21.66 MB | 21.7% | 2026-11-24 08:55 |
| 08 | 1,646 | 27.35 MB | 27.4% | 2026-12-19 21:39 |
| 09 | 1,661 | 25.78 MB | 25.8% | 2026-11-14 03:11 |
| 10 | 1,735 | 23.24 MB | 23.2% | 2026-10-27 16:41 |
| 11 | 1,613 | 21.08 MB | 21.1% | 2026-12-24 04:23 |
| 12 | 1,684 | 23.77 MB | 23.8% | 2026-12-16 23:39 |
| 13 | 1,732 | 23.15 MB | 23.2% | 2026-12-17 04:51 |
| 14 | 1,639 | 22.01 MB | 22.0% | 2026-12-07 03:06 |
| 15 | 1,648 | 24.19 MB | 24.2% | 2026-12-06 10:45 |
| 16 | 1,687 | 25.62 MB | 25.6% | 2026-12-30 09:56 |
| 17 | 1,655 | 23.06 MB | 23.1% | 2026-12-26 22:58 |
| 18 | 1,721 | 23.24 MB | 23.2% | 2026-12-16 01:47 |
| 19 | 1,643 | 20.39 MB | 20.4% | 2026-12-16 12:39 |
| 20 | 1,677 | 25.99 MB | 26.0% | 2026-12-05 00:43 |
| 21 | 1,661 | 22.11 MB | 22.1% | 2026-11-21 02:54 |
| 22 | 1,648 | 22.24 MB | 22.2% | 2026-12-30 07:21 |
| 23 | 1,635 | 21.94 MB | 21.9% | 2026-11-23 10:24 |
| 24 | 1,634 | 23.32 MB | 23.3% | 2026-12-06 02:24 |
| 25 | 1,709 | 25.14 MB | 25.1% | 2026-11-23 11:49 |
| 26 | 1,686 | 25.04 MB | 25.0% | 2026-12-18 01:13 |
| 27 | 1,685 | 27.30 MB | 27.3% | 2026-12-03 10:34 |
| 28 | 1,687 | 22.17 MB | 22.2% | 2026-12-30 13:28 |
| 29 | 1,655 | 23.23 MB | 23.2% | 2026-12-10 05:58 |
| 30 | 1,587 | 23.91 MB | 23.9% | 2026-12-23 03:39 |
| 31 | 1,609 | 22.65 MB | 22.7% | 2026-11-18 03:03 |
| 32 | 1,690 | 24.48 MB | 24.5% | 2026-11-02 08:56 |
| 33 | 1,619 | 22.70 MB | 22.7% | 2026-10-31 20:57 |
| 34 | 1,672 | 23.86 MB | 23.9% | 2026-12-10 22:07 |
| 35 | 1,610 | 25.62 MB | 25.6% | 2026-12-09 02:15 |
| 36 | 1,634 | 24.51 MB | 24.5% | 2026-12-01 09:45 |
| 37 | 1,634 | 21.57 MB | 21.6% | 2026-11-26 21:06 |
| 38 | 1,654 | 23.74 MB | 23.7% | 2026-12-20 15:23 |
| 39 | 1,618 | 22.75 MB | 22.8% | 2026-12-20 21:51 |
| 40 | 1,691 | 24.91 MB | 24.9% | 2026-12-08 01:45 |
| 41 | 1,666 | 20.42 MB | 20.4% | 2026-11-05 05:01 |
| 42 | 1,728 | 25.13 MB | 25.1% | 2026-11-13 04:50 |
| 43 | 1,675 | 25.84 MB | 25.8% | 2026-12-17 11:21 |
| 44 | 1,633 | 24.13 MB | 24.1% | 2026-11-28 11:41 |
| 45 | 1,636 | 23.43 MB | 23.4% | 2026-11-22 02:21 |
| 46 | 1,695 | 25.61 MB | 25.6% | 2026-12-29 21:52 |
| 47 | 1,647 | 25.96 MB | 26.0% | 2026-12-30 03:46 |
| 48 | 1,593 | 23.46 MB | 23.5% | 2026-12-22 12:46 |
| 49 | 1,667 | 24.23 MB | 24.2% | 2026-12-09 13:49 |
| 50 | 1,595 | 22.83 MB | 22.8% | 2026-12-21 04:02 |
| 51 | 1,660 | 24.48 MB | 24.5% | 2026-12-23 13:42 |
| 52 | 1,639 | 24.08 MB | 24.1% | 2026-11-30 15:59 |
| 53 | 1,639 | 21.77 MB | 21.8% | 2026-12-21 09:26 |
| 54 | 1,672 | 24.51 MB | 24.5% | 2026-11-14 05:11 |
| 55 | 1,667 | 23.44 MB | 23.4% | 2026-11-26 02:33 |
| 56 | 1,673 | 23.98 MB | 24.0% | 2026-10-27 11:20 |
| 57 | 1,696 | 23.28 MB | 23.3% | 2026-12-16 13:06 |
| 58 | 1,676 | 23.44 MB | 23.4% | 2026-12-16 12:46 |
| 59 | 1,644 | 22.33 MB | 22.3% | 2026-11-26 01:41 |
| 60 | 1,688 | 25.11 MB | 25.1% | 2026-11-04 22:41 |
| 61 | 1,657 | 25.17 MB | 25.2% | 2026-11-12 15:23 |
| 62 | 1,651 | 25.02 MB | 25.0% | 2026-10-29 23:07 |
| 63 | 1,658 | 24.38 MB | 24.4% | 2026-12-25 19:48 |

_Buckets rotate; **max shard size** vs the 100 MB limit is what this file exists to protect. But shard age is NOT merely cosmetic — this note used to say a shard being several days old is normal, and that assumption hid a real fault: rotation had drifted to a 46 h median / 81 h worst, which made the ladder's 1-day fast-lane tier unreachable by construction. See Rotation above._

