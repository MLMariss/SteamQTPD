# Shard health — `playtime_raw/` · QTPD (SteamQHPP)

_Generated 2027-01-02 14:04 UTC by `shard_health.py`._

## Status

- 🟢 OK: every shard and data file is well under 100 MB, and the shards are evenly distributed.

## Summary

| Metric | Value |
|---|---|
| Shards | 64 (non-empty 64) |
| shard_ver | [2] |
| Total games | 106,953 |
| Games/shard | min 1596 · median 1670 · max 1746 (max/mean 1.04) |
| Size/shard | min 20.49 MB · median 23.86 MB · **max 27.62 MB** |
| Headroom on biggest | 72.4 MB under the 100 MB limit |
| Bytes/game | ~16.2 KB |
| Games-to-100MB (per shard) | ~6,320 |
| Addressable universe (≥5 reviews) | 106,853 → ~1,669/shard at full coverage |
| **Projected max shard at full coverage** | **~26 MB** |

## Other data files

Top-level JSON files, and the biggest file in each other data folder, from 10 MB up.

| File | Size | % of 100 MB |
|---|---:|---:|
| `games.json` | 48.54 MB | 48.5% |
| `pics.json` | 47.15 MB | 47.2% |
| `hltb.json` | 40.19 MB | 40.2% |
| `updates.json` | 27.15 MB | 27.2% |
| `trailers.json` | 25.52 MB | 25.5% |
| `tags.json` | 23.65 MB | 23.6% |
| `prices.json` | 22.31 MB | 22.3% |
| `upcoming.json` | 21.04 MB | 21.0% |
| `pics_upcoming.json` | 20.32 MB | 20.3% |
| `recent.json` | 15.78 MB | 15.8% |
| `companies.json` | 10.01 MB | 10.0% |

## Rotation (time since each shard's last full pass)

| Metric | Value |
|---|---|
| Freshest shard | 0.2 h |
| **Median shard age** | **45.0 h** |
| p90 | 292.6 h |
| **Stalest shard** | **372.9 h** |
| Inside 8 h | 13/64 shards |
| Inside 24 h | 23/64 shards |
| Inside 48 h | 33/64 shards |

_Rotation caps playtime freshness: no game can be refreshed more often than its shard is opened. The ladder's fastest tier promises a 1-day refresh, so a median above ~24 h means that tier is unreachable no matter how much budget the run has. Track this after any change to `RUN_MINUTES`, the cron, or `MAX_SHARDS_PER_RUN`._

## Per-shard

| Bucket | Games | Size | % of 100 MB | Last full pass (UTC) |
|---:|---:|---:|---:|---|
| 00 | 1,705 | 23.33 MB | 23.3% | 2027-01-02 08:15 |
| 01 | 1,673 | 23.94 MB | 23.9% | 2026-12-19 02:17 |
| 02 | 1,704 | 23.86 MB | 23.9% | 2027-01-01 18:02 |
| 03 | 1,637 | 21.53 MB | 21.5% | 2026-12-25 23:51 |
| 04 | 1,657 | 24.33 MB | 24.3% | 2027-01-02 08:34 |
| 05 | 1,655 | 23.40 MB | 23.4% | 2027-01-02 05:40 |
| 06 | 1,740 | 26.73 MB | 26.7% | 2027-01-01 01:29 |
| 07 | 1,669 | 21.85 MB | 21.9% | 2027-01-01 14:55 |
| 08 | 1,657 | 27.36 MB | 27.4% | 2026-12-19 21:39 |
| 09 | 1,668 | 26.32 MB | 26.3% | 2026-12-31 12:22 |
| 10 | 1,742 | 23.70 MB | 23.7% | 2026-12-30 19:04 |
| 11 | 1,622 | 21.15 MB | 21.2% | 2026-12-24 04:23 |
| 12 | 1,692 | 23.79 MB | 23.8% | 2027-01-02 12:29 |
| 13 | 1,746 | 23.28 MB | 23.3% | 2027-01-02 13:38 |
| 14 | 1,646 | 22.08 MB | 22.1% | 2027-01-02 06:22 |
| 15 | 1,661 | 24.26 MB | 24.3% | 2027-01-02 05:24 |
| 16 | 1,710 | 25.65 MB | 25.7% | 2026-12-30 09:56 |
| 17 | 1,673 | 23.08 MB | 23.1% | 2026-12-26 22:59 |
| 18 | 1,734 | 23.37 MB | 23.4% | 2027-01-02 11:01 |
| 19 | 1,649 | 20.49 MB | 20.5% | 2027-01-02 12:02 |
| 20 | 1,689 | 26.17 MB | 26.2% | 2027-01-02 04:03 |
| 21 | 1,673 | 22.54 MB | 22.5% | 2026-12-31 22:31 |
| 22 | 1,658 | 22.30 MB | 22.3% | 2026-12-30 07:21 |
| 23 | 1,640 | 22.09 MB | 22.1% | 2027-01-01 04:19 |
| 24 | 1,639 | 23.47 MB | 23.5% | 2027-01-02 04:59 |
| 25 | 1,718 | 25.27 MB | 25.3% | 2027-01-01 06:48 |
| 26 | 1,695 | 25.06 MB | 25.1% | 2026-12-18 01:13 |
| 27 | 1,704 | 27.62 MB | 27.6% | 2027-01-02 02:26 |
| 28 | 1,696 | 22.19 MB | 22.2% | 2026-12-30 13:28 |
| 29 | 1,670 | 23.37 MB | 23.4% | 2027-01-02 13:52 |
| 30 | 1,596 | 23.94 MB | 23.9% | 2026-12-23 03:42 |
| 31 | 1,618 | 22.91 MB | 22.9% | 2026-12-31 17:04 |
| 32 | 1,701 | 24.76 MB | 24.8% | 2026-12-31 00:22 |
| 33 | 1,631 | 23.44 MB | 23.4% | 2026-12-30 21:26 |
| 34 | 1,682 | 23.98 MB | 24.0% | 2027-01-02 10:22 |
| 35 | 1,621 | 25.69 MB | 25.7% | 2027-01-02 08:27 |
| 36 | 1,648 | 24.74 MB | 24.7% | 2027-01-01 23:47 |
| 37 | 1,642 | 21.80 MB | 21.8% | 2027-01-01 12:53 |
| 38 | 1,667 | 23.76 MB | 23.8% | 2026-12-20 15:24 |
| 39 | 1,629 | 22.76 MB | 22.8% | 2026-12-20 21:51 |
| 40 | 1,702 | 25.26 MB | 25.3% | 2027-01-02 07:51 |
| 41 | 1,677 | 21.27 MB | 21.3% | 2026-12-31 05:19 |
| 42 | 1,741 | 25.46 MB | 25.5% | 2026-12-31 08:00 |
| 43 | 1,693 | 25.88 MB | 25.9% | 2026-12-19 10:20 |
| 44 | 1,645 | 24.32 MB | 24.3% | 2027-01-01 16:13 |
| 45 | 1,650 | 23.61 MB | 23.6% | 2027-01-01 03:51 |
| 46 | 1,697 | 25.61 MB | 25.6% | 2026-12-29 21:52 |
| 47 | 1,657 | 25.98 MB | 26.0% | 2026-12-30 03:46 |
| 48 | 1,607 | 23.48 MB | 23.5% | 2026-12-22 12:47 |
| 49 | 1,673 | 24.55 MB | 24.5% | 2027-01-02 10:42 |
| 50 | 1,602 | 22.84 MB | 22.8% | 2026-12-21 04:02 |
| 51 | 1,673 | 24.49 MB | 24.5% | 2026-12-23 13:42 |
| 52 | 1,648 | 24.64 MB | 24.6% | 2027-01-01 21:22 |
| 53 | 1,653 | 21.78 MB | 21.8% | 2026-12-21 09:27 |
| 54 | 1,686 | 25.07 MB | 25.1% | 2026-12-31 19:07 |
| 55 | 1,672 | 23.57 MB | 23.6% | 2027-01-01 12:05 |
| 56 | 1,685 | 24.38 MB | 24.4% | 2026-12-30 15:34 |
| 57 | 1,708 | 23.37 MB | 23.4% | 2027-01-02 12:05 |
| 58 | 1,685 | 23.61 MB | 23.6% | 2026-12-24 13:46 |
| 59 | 1,654 | 22.73 MB | 22.7% | 2027-01-01 09:34 |
| 60 | 1,694 | 25.23 MB | 25.2% | 2026-12-23 22:24 |
| 61 | 1,664 | 25.35 MB | 25.3% | 2026-12-31 06:27 |
| 62 | 1,663 | 25.17 MB | 25.2% | 2026-12-27 09:35 |
| 63 | 1,667 | 24.39 MB | 24.4% | 2026-12-25 19:51 |

_Buckets rotate; **max shard size** vs the 100 MB limit is what this file exists to protect. But shard age is NOT merely cosmetic — this note used to say a shard being several days old is normal, and that assumption hid a real fault: rotation had drifted to a 46 h median / 81 h worst, which made the ladder's 1-day fast-lane tier unreachable by construction. See Rotation above._

