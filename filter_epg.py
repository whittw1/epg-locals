"""Download the epgshare01 US locals guide and keep only the stations in channels.txt.

Writes locals.xml and locals.xml.gz next to this script. Uses only the Python
standard library and streams the big file, so it stays light on memory.
"""

import gzip
import shutil
import sys
import tempfile
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import quoteattr

SOURCE_URL = "https://epgshare01.online/epgshare01/epg_ripper_US_LOCALS1.xml.gz"
HERE = Path(__file__).resolve().parent
CHANNELS_FILE = HERE / "channels.txt"
OUT_XML = HERE / "locals.xml"
OUT_GZ = HERE / "locals.xml.gz"


def load_wanted_ids(path):
    ids = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            ids.add(line)
    if not ids:
        sys.exit("channels.txt has no station IDs in it.")
    return ids


def download(url, dest):
    req = urllib.request.Request(url, headers={"User-Agent": "epg-locals-filter/1.0"})
    with urllib.request.urlopen(req, timeout=300) as resp, open(dest, "wb") as out:
        shutil.copyfileobj(resp, out)


def filter_guide(src_gz, wanted, out_path):
    channel_count = 0
    programme_counts = {cid: 0 for cid in wanted}
    root = None

    with gzip.open(src_gz, "rb") as src, open(out_path, "w", encoding="utf-8") as out:
        for event, elem in ET.iterparse(src, events=("start", "end")):
            if event == "start":
                if root is None:
                    root = elem
                    attrs = "".join(
                        f" {k}={quoteattr(v)}" for k, v in elem.attrib.items()
                    )
                    out.write('<?xml version="1.0" encoding="UTF-8"?>\n')
                    out.write(f"<tv{attrs}>\n")
                continue

            if elem.tag == "channel":
                if elem.get("id") in wanted:
                    out.write(ET.tostring(elem, encoding="unicode"))
                    channel_count += 1
                root.clear()
            elif elem.tag == "programme":
                cid = elem.get("channel")
                if cid in wanted:
                    out.write(ET.tostring(elem, encoding="unicode"))
                    programme_counts[cid] += 1
                root.clear()

        out.write("</tv>\n")

    return channel_count, programme_counts


def main():
    wanted = load_wanted_ids(CHANNELS_FILE)
    print(f"Keeping {len(wanted)} stations.")

    with tempfile.TemporaryDirectory() as tmp:
        src_gz = Path(tmp) / "source.xml.gz"
        print(f"Downloading {SOURCE_URL} ...")
        download(SOURCE_URL, src_gz)
        print(f"Downloaded {src_gz.stat().st_size / 1_000_000:.1f} MB.")

        tmp_xml = Path(tmp) / "locals.xml"
        channel_count, programme_counts = filter_guide(src_gz, wanted, tmp_xml)

        for cid in sorted(programme_counts):
            print(f"  {cid:<24} {programme_counts[cid]:>5} programmes")

        missing = [cid for cid, n in programme_counts.items() if n == 0]
        if missing:
            print(f"WARNING: no listings found for: {', '.join(sorted(missing))}")

        # Never replace a good guide with an empty one.
        if sum(programme_counts.values()) == 0:
            sys.exit("No listings found for any station; keeping the previous guide.")

        shutil.copyfile(tmp_xml, OUT_XML)
        with open(tmp_xml, "rb") as f_in, open(OUT_GZ, "wb") as raw, gzip.GzipFile(
            filename="", mode="wb", fileobj=raw, mtime=0
        ) as f_out:
            shutil.copyfileobj(f_in, f_out)

    print(
        f"Wrote {OUT_XML.name} ({OUT_XML.stat().st_size / 1000:.0f} KB) and "
        f"{OUT_GZ.name} ({OUT_GZ.stat().st_size / 1000:.0f} KB), "
        f"{channel_count} channels."
    )


if __name__ == "__main__":
    main()
