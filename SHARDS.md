# Shard health — `playtime_raw/` · QTPD (SteamQHPP)

_Generated 2027-01-01 15:23 UTC by `shard_health.py`._

## Status

- 🟢 OK: every shard and data file is well under 100 MB, and the shards are evenly distributed.

## Summary

| Metric | Value |
|---|---|
| Shards | 64 (non-empty 64) |
| shard_ver | [2] |
| Total games | 106,899 |
| Games/shard | min 1594 · median 1668 · max 1743 (max/mean 1.04) |
| Size/shard | min 20.39 MB · median 23.78 MB · **max 27.36 MB** |
| Headroom on biggest | 72.6 MB under the 100 MB limit |
| Bytes/game | ~16.1 KB |
| Games-to-100MB (per shard) | ~6,369 |
| Addressable universe (≥5 reviews) | 106,795 → ~1,668/shard at full coverage |
| **Projected max shard at full coverage** | **~26 MB** |

## Other data files

Top-level JSON files, and the biggest file in each other data folder, from 10 MB up.

| File | Size | % of 100 MB |
|---|---:|---:|
| `games.json` | 48.51 MB | 48.5% |
| `pics.json` | 47.08 MB | 47.1% |
| `hltb.json` | 40.14 MB | 40.1% |
| `updates.json` | 27.13 MB | 27.1% |
| `trailers.json` | 25.50 MB | 25.5% |
| `tags.json` | 23.62 MB | 23.6% |
| `prices.json` | 22.30 MB | 22.3% |
| `upcoming.json` | 21.01 MB | 21.0% |
| `pics_upcoming.json` | 20.30 MB | 20.3% |
| `recent.json` | 15.77 MB | 15.8% |
| `companies.json` | 10.00 MB | 10.0% |

## Rotation (time since each shard's last full pass)

| Metric | Value |
|---|---|
| Freshest shard | 0.5 h |
| **Median shard age** | **242.6 h** |
| p90 | 628.6 h |
| **Stalest shard** | **819.7 h** |
| Inside 8 h | 4/64 shards |
| Inside 24 h | 11/64 shards |
| Inside 48 h | 19/64 shards |

_Rotation caps playtime freshness: no game can be refreshed more often than its shard is opened. The ladder's fastest tier promises a 1-day refresh, so a median above ~24 h means that tier is unreachable no matter how much budget the run has. Track this after any change to `RUN_MINUTES`, the cron, or `MAX_SHARDS_PER_RUN`._

## Per-shard

| Bucket | Games | Size | % of 100 MB | Last full pass (UTC) |
|---:|---:|---:|---:|---|
| 00 | 1,705 | 23.20 MB | 23.2% | 2026-12-08 14:20 |
| 01 | 1,672 | 23.94 MB | 23.9% | 2026-12-19 02:17 |
| 02 | 1,704 | 23.62 MB | 23.6% | 2026-11-29 21:19 |
| 03 | 1,634 | 21.53 MB | 21.5% | 2026-12-25 23:51 |
| 04 | 1,657 | 24.29 MB | 24.3% | 2026-12-09 02:52 |
| 05 | 1,655 | 23.35 MB | 23.4% | 2026-12-06 20:43 |
| 06 | 1,740 | 26.73 MB | 26.7% | 2027-01-01 01:29 |
| 07 | 1,668 | 21.85 MB | 21.9% | 2027-01-01 14:55 |
| 08 | 1,657 | 27.36 MB | 27.4% | 2026-12-19 21:39 |
| 09 | 1,668 | 26.32 MB | 26.3% | 2026-12-31 12:22 |
| 10 | 1,742 | 23.70 MB | 23.7% | 2026-12-30 19:04 |
| 11 | 1,622 | 21.15 MB | 21.2% | 2026-12-24 04:23 |
| 12 | 1,692 | 23.78 MB | 23.8% | 2026-12-16 23:40 |
| 13 | 1,743 | 23.16 MB | 23.2% | 2026-12-17 04:51 |
| 14 | 1,645 | 22.02 MB | 22.0% | 2026-12-07 03:07 |
| 15 | 1,659 | 24.21 MB | 24.2% | 2026-12-06 10:46 |
| 16 | 1,707 | 25.65 MB | 25.6% | 2026-12-30 09:56 |
| 17 | 1,671 | 23.08 MB | 23.1% | 2026-12-26 22:59 |
| 18 | 1,733 | 23.25 MB | 23.3% | 2026-12-16 01:48 |
| 19 | 1,649 | 20.39 MB | 20.4% | 2026-12-16 12:39 |
| 20 | 1,688 | 26.00 MB | 26.0% | 2026-12-05 00:43 |
| 21 | 1,672 | 22.54 MB | 22.5% | 2026-12-31 22:31 |
| 22 | 1,657 | 22.30 MB | 22.3% | 2026-12-30 07:21 |
| 23 | 1,639 | 22.09 MB | 22.1% | 2027-01-01 04:19 |
| 24 | 1,639 | 23.34 MB | 23.3% | 2026-12-06 02:24 |
| 25 | 1,716 | 25.27 MB | 25.3% | 2027-01-01 06:48 |
| 26 | 1,694 | 25.06 MB | 25.1% | 2026-12-18 01:13 |
| 27 | 1,704 | 27.34 MB | 27.3% | 2026-12-03 10:35 |
| 28 | 1,695 | 22.19 MB | 22.2% | 2026-12-30 13:28 |
| 29 | 1,667 | 23.25 MB | 23.2% | 2026-12-17 02:44 |
| 30 | 1,594 | 23.93 MB | 23.9% | 2026-12-23 03:42 |
| 31 | 1,618 | 22.91 MB | 22.9% | 2026-12-31 17:04 |
| 32 | 1,701 | 24.76 MB | 24.8% | 2026-12-31 00:22 |
| 33 | 1,631 | 23.44 MB | 23.4% | 2026-12-30 21:26 |
| 34 | 1,681 | 23.88 MB | 23.9% | 2026-12-10 22:07 |
| 35 | 1,620 | 25.64 MB | 25.6% | 2026-12-09 02:15 |
| 36 | 1,647 | 24.54 MB | 24.5% | 2026-12-01 09:45 |
| 37 | 1,641 | 21.80 MB | 21.8% | 2027-01-01 12:53 |
| 38 | 1,665 | 23.76 MB | 23.8% | 2026-12-20 15:24 |
| 39 | 1,627 | 22.76 MB | 22.8% | 2026-12-20 21:51 |
| 40 | 1,701 | 24.97 MB | 25.0% | 2026-12-08 01:46 |
| 41 | 1,677 | 21.27 MB | 21.3% | 2026-12-31 05:19 |
| 42 | 1,740 | 25.46 MB | 25.5% | 2026-12-31 08:00 |
| 43 | 1,690 | 25.87 MB | 25.9% | 2026-12-19 10:20 |
| 44 | 1,645 | 24.16 MB | 24.2% | 2026-11-28 11:42 |
| 45 | 1,648 | 23.61 MB | 23.6% | 2027-01-01 03:51 |
| 46 | 1,697 | 25.61 MB | 25.6% | 2026-12-29 21:52 |
| 47 | 1,657 | 25.98 MB | 26.0% | 2026-12-30 03:46 |
| 48 | 1,607 | 23.48 MB | 23.5% | 2026-12-22 12:47 |
| 49 | 1,673 | 24.23 MB | 24.2% | 2026-12-09 13:49 |
| 50 | 1,601 | 22.84 MB | 22.8% | 2026-12-21 04:02 |
| 51 | 1,670 | 24.49 MB | 24.5% | 2026-12-23 13:42 |
| 52 | 1,648 | 24.10 MB | 24.1% | 2026-11-30 16:00 |
| 53 | 1,652 | 21.78 MB | 21.8% | 2026-12-21 09:27 |
| 54 | 1,686 | 25.07 MB | 25.1% | 2026-12-31 19:07 |
| 55 | 1,672 | 23.57 MB | 23.6% | 2027-01-01 12:05 |
| 56 | 1,684 | 24.38 MB | 24.4% | 2026-12-30 15:34 |
| 57 | 1,706 | 23.30 MB | 23.3% | 2026-12-16 13:07 |
| 58 | 1,685 | 23.46 MB | 23.5% | 2026-12-16 22:12 |
| 59 | 1,654 | 22.73 MB | 22.7% | 2027-01-01 09:34 |
| 60 | 1,694 | 25.23 MB | 25.2% | 2026-12-23 22:24 |
| 61 | 1,664 | 25.35 MB | 25.3% | 2026-12-31 06:27 |
| 62 | 1,663 | 25.17 MB | 25.2% | 2026-12-27 09:35 |
| 63 | 1,666 | 24.39 MB | 24.4% | 2026-12-25 19:51 |

_Buckets rotate; **max shard size** vs the 100 MB limit is what this file exists to protect. But shard age is NOT merely cosmetic — this note used to say a shard being several days old is normal, and that assumption hid a real fault: rotation had drifted to a 46 h median / 81 h worst, which made the ladder's 1-day fast-lane tier unreachable by construction. See Rotation above._

