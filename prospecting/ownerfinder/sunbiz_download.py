#!/usr/bin/env python3
"""
Stage 1a — download the FREE Florida Division of Corporations quarterly bulk files.

Public SFTP published at https://dos.fl.gov/sunbiz/other-services/data-downloads/
  host sftp.floridados.gov  user "Public"  password "PubAccess1845!"  (published credentials)

Files (resumable; skips if already complete):
  doc/quarterly/Cor/cordata_*.zip  (~1.8 GB, all active corps/LLCs/LPs with up to 6 officers)
  doc/quarterly/Fic/ficdata.zip    (~78 MB, fictitious names / DBAs with owner names)

Usage: python3 sunbiz_download.py [--fic-only]
"""
import os, sys, time
import paramiko

HOST, USER, PW = "sftp.floridados.gov", "Public", "PubAccess1845!"
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data", "sunbiz")
CHUNK = 1 << 20


def connect():
    t = paramiko.Transport((HOST, 22))
    t.connect(username=USER, password=PW)
    t.set_keepalive(30)
    return t, paramiko.SFTPClient.from_transport(t)


def newest(sftp, folder, prefix):
    files = [a for a in sftp.listdir_attr(folder) if a.filename.lower().startswith(prefix) and a.filename.endswith(".zip")]
    return max(files, key=lambda a: a.st_mtime) if files else None


def fetch(remote_dir, prefix):
    """Download newest <prefix>*.zip from remote_dir, resuming partial downloads. Returns local path."""
    for attempt in range(20):
        try:
            t, s = connect()
            a = newest(s, remote_dir, prefix)
            if not a:
                raise RuntimeError("no %s* in %s" % (prefix, remote_dir))
            local = os.path.join(OUT, a.filename)
            have = os.path.getsize(local) if os.path.exists(local) else 0
            if have == a.st_size:
                print("[sunbiz] %s already complete (%d MB)" % (a.filename, have >> 20)); t.close(); return local
            print("[sunbiz] %s: %d / %d MB" % (a.filename, have >> 20, a.st_size >> 20), flush=True)
            with s.open(remote_dir + "/" + a.filename, "rb") as rf, open(local, "ab") as lf:
                rf.seek(have); rf.prefetch(a.st_size, max_concurrent_requests=64)
                t0, last = time.time(), time.time()
                while True:
                    b = rf.read(CHUNK)
                    if not b: break
                    lf.write(b); have += len(b)
                    if time.time() - last > 15:
                        last = time.time()
                        print("[sunbiz]   %d MB  (%.1f MB/s)" % (have >> 20, (have >> 20) / max(1, time.time() - t0)), flush=True)
            t.close()
            if have == a.st_size:
                print("[sunbiz] done %s" % a.filename); return local
        except Exception as e:
            print("[sunbiz] error (%s), retry %d" % (e, attempt), flush=True); time.sleep(10)
    raise RuntimeError("download failed: " + prefix)


def main():
    os.makedirs(OUT, exist_ok=True)
    fetch("doc/quarterly/Fic", "ficdata")
    if "--fic-only" not in sys.argv:
        fetch("doc/quarterly/Cor", "cordata")


if __name__ == "__main__":
    main()
