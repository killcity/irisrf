"""Reading app_rpt's archive directory: which transmissions the node received and has finished recording.

With ``archivedir`` set, app_rpt writes one WAV per keyup (named by its start time, ``archivedatefmt``) and a daily
.txt event log with lines like ``20260101120000123,RXKEY,...`` / ``RXUNKEY`` / ``TXKEY`` / ``TXUNKEY`` / ``TELEMETRY``.
Only RXKEY..RXUNKEY recordings are used: never the node's own transmissions.

Use ``archivedatefmt = %Y%m%d%H%M%S%2q`` (16-digit keys with hundredths): with whole seconds, two receptions in the
same second overwrite each other's files.
"""

from __future__ import annotations

import calendar
import glob
import os
import time


def key_time(key: str) -> float:
    """A recording key (UTC ``YYYYmmddHHMMSS`` plus optional hundredths) -> epoch seconds."""
    t = calendar.timegm(time.strptime(key[:14], "%Y%m%d%H%M%S"))
    frac = key[14:16]
    return t + (int(frac) / 100.0 if frac.isdigit() and len(frac) == 2 else 0.0)


def wav_for(archive_dir: str, key: str, slack: float = 0.1) -> str | None:
    """The recording of a logged keyup. app_rpt names the file and logs the key from two clock readings, so they can
    differ by a hundredth or two (12-14 20:53: logged ...532565, saved ...532564): the nearest file within ``slack``."""
    p = os.path.join(archive_dir, key + ".wav")
    if os.path.exists(p):
        return p
    t = key_time(key)
    best = None
    for q in glob.glob(os.path.join(archive_dir, key[:10] + "*.wav")):
        k = os.path.basename(q)[:-4]
        try:
            d = abs(key_time(k) - t)
        except ValueError:
            continue
        if d <= slack and (best is None or d < best[0]):
            best = (d, q)
    return best[1] if best else None


def received(archive_dir: str, done: set[str], merge_gap: float = 0.8,
             now: float | None = None) -> list[tuple[str, list[str], list[str]]]:
    """Finished, not yet handled transmissions: ``[(first key, [keys], [wav paths])]``.

    Receptions less than ``merge_gap`` s apart are joined into one transmission (a fluttering signal or a doubling
    splits one question into several keyups). A group is finished when nothing new came for ``merge_gap`` s.
    """
    now = time.time() if now is None else now
    segs: list[tuple[str, str]] = []
    open_key = None
    for logf in sorted(glob.glob(os.path.join(archive_dir, "*.txt")))[-2:]:   # today's and yesterday's log
        with open(logf, errors="replace") as f:
            for line in f:
                fields = line.strip().split(",")
                if len(fields) < 2:
                    continue
                if fields[1] == "RXKEY":
                    open_key = fields[0]
                elif fields[1] == "RXUNKEY" and open_key:
                    segs.append((open_key, fields[0]))
                    open_key = None
    groups: list[list[tuple[str, str]]] = []
    for k, end in segs:
        if groups and key_time(k) - key_time(groups[-1][-1][1]) <= merge_gap:
            groups[-1].append((k, end))
        else:
            groups.append([(k, end)])
    out = []
    for i, g in enumerate(groups):
        last = i == len(groups) - 1
        if last and open_key is not None and key_time(open_key) - key_time(g[-1][1]) <= merge_gap:
            continue          # still going: a reception is open right after it
        lastp = wav_for(archive_dir, g[-1][0]) or os.path.join(archive_dir, g[-1][0] + ".wav")
        # may still be continued: judged by the key log's own unkey time, not only the file's (the file's last
        # write can come a second before the unkey: 12-14 19:38 was cut there and its next keyup came 0.12 s later)
        if last and (not os.path.exists(lastp) or now - os.path.getmtime(lastp) < merge_gap
                     or now - key_time(g[-1][1]) < merge_gap):
            continue
        keys = [k for k, _ in g]
        if keys[0] in done:
            keys = [k for k in keys if k not in done]   # it went on after it was handled: the rest on its own
            if not keys:
                continue
        paths = [wav_for(archive_dir, k) for k in keys]
        if all(paths):
            out.append((keys[0], keys, paths))
    return out


def cleanup(archive_dir: str, max_age_s: float, log=None) -> None:
    """Recordings are short-lived: delete every WAV older than ``max_age_s`` (the node's own ones too)."""
    now = time.time()
    for p in glob.glob(os.path.join(archive_dir, "*.wav")):
        try:
            if now - os.path.getmtime(p) > max_age_s:
                os.remove(p)
        except OSError as e:
            if log:
                log("cannot delete", os.path.basename(p), e)


def tx_events(archive_dir: str, key: str, before_s: float = 600, after_s: float = 30) -> list[tuple[str, float]]:
    """This node's own TXKEY / TXUNKEY events around a recording: [(event, epoch seconds)], oldest first."""
    t = key_time(key)
    out: list[tuple[str, float]] = []
    for day in sorted({key[:8], time.strftime("%Y%m%d", time.gmtime(t - 86400))}):
        try:
            with open(os.path.join(archive_dir, day + ".txt"), errors="replace") as f:
                for line in f:
                    k, _, ev = line.partition(",")
                    if ev.startswith(("TXKEY", "TXUNKEY")) and k[:8].isdigit():
                        u = key_time(k)
                        if t - before_s <= u <= t + after_s:
                            out.append((ev.split(",")[0].strip(), u))
        except (FileNotFoundError, ValueError):
            continue
    return sorted(out, key=lambda e: e[1])


def last_tx_unkey(archive_dir: str, key: str) -> float:
    """When this node last stopped transmitting before a recording (the node's TXUNKEY events), or 0."""
    t = key_time(key)
    best = 0.0
    for day in sorted({key[:8], time.strftime("%Y%m%d", time.gmtime(t - 86400))}):
        try:
            with open(os.path.join(archive_dir, day + ".txt"), errors="replace") as f:
                for line in f:
                    k, _, ev = line.partition(",")
                    if ev.startswith("TXUNKEY") and k[:8].isdigit():
                        u = key_time(k)
                        if best < u <= t + 0.2:
                            best = u
        except (FileNotFoundError, ValueError):
            continue
    return best
