"""Download epgshare01 guides and keep only the stations listed in channels.txt.

Writes locals.xml and locals.xml.gz next to this script. Uses only the Python
standard library and streams the big files, so it stays light on memory.
"""

import gzip
import shutil
import sys
import tempfile
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import quoteattr

# Every guide file to pull stations from. IDs ending in .us_locals1 live in the
# first file, IDs ending in .us2 in the second.
SOURCE_URLS = [
    "https://epgshare01.online/epgshare01/epg_ripper_US_LOCALS1.xml.gz",
    "https://epgshare01.online/epgshare01/epg_ripper_US2.xml.gz",
]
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


def filter_guide(src_gz, wanted, channels_out, programmes_out, seen_channels,
                 programme_counts):
    """Copy wanted <channel> and <programme> elements from one guide file.

    Returns the root element's attributes so the output can reuse them.
    """
    root = None
    root_attrs = {}

    with gzip.open(src_gz, "rb") as src:
        for event, elem in ET.iterparse(src, events=("start", "end")):
            if event == "start":
                if root is None:
                    root = elem
                    root_attrs = dict(elem.attrib)
                continue

            if elem.tag == "channel":
                cid = elem.get("id")
                if cid in wanted and cid not in seen_channels:
                    channels_out.write(ET.tostring(elem, encoding="unicode"))
                    seen_channels.add(cid)
                root.clear()
            elif elem.tag == "programme":
                cid = elem.get("channel")
                if cid in wanted:
                    programmes_out.write(ET.tostring(elem, encoding="unicode"))
                    programme_counts[cid] += 1
                root.clear()

    return root_attrs


def main():
    wanted = load_wanted_ids(CHANNELS_FILE)
    print(f"Keeping {len(wanted)} stations.")

    seen_channels = set()
    programme_counts = {cid: 0 for cid in wanted}
    root_attrs = {}

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        channels_part = tmp / "channels.part"
        programmes_part = tmp / "programmes.part"

        with open(channels_part, "w", encoding="utf-8") as ch_out, open(
            programmes_part, "w", encoding="utf-8"
        ) as pr_out:
            for i, url in enumerate(SOURCE_URLS):
                src_gz = tmp / f"source{i}.xml.gz"
                print(f"Downloading {url} ...", flush=True)
                download(url, src_gz)
                print(f"Downloaded {src_gz.stat().st_size / 1_000_000:.1f} MB.", flush=True)
                attrs = filter_guide(
                    src_gz, wanted, ch_out, pr_out, seen_channels, programme_counts
                )
                root_attrs = root_attrs or attrs
                src_gz.unlink()

        for cid in sorted(programme_counts):
            print(f"  {cid:<32} {programme_counts[cid]:>5} programmes")

        missing = [cid for cid, n in programme_counts.items() if n == 0]
        if missing:
            print(f"WARNING: no listings found for: {', '.join(sorted(missing))}")

        # Never replace a good guide with an empty one.
        if sum(programme_counts.values()) == 0:
            sys.exit("No listings found for any station; keeping the previous guide.")

        # All channels first, then all programmes, as XMLTV readers expect.
        tmp_xml = tmp / "locals.xml"
        attrs = "".join(f" {k}={quoteattr(v)}" for k, v in root_attrs.items())
        with open(tmp_xml, "w", encoding="utf-8") as out:
            out.write('<?xml version="1.0" encoding="UTF-8"?>\n')
            out.write(f"<tv{attrs}>\n")
            for part in (channels_part, programmes_part):
                with open(part, encoding="utf-8") as f:
                    shutil.copyfileobj(f, out)
            out.write("</tv>\n")

        shutil.copyfile(tmp_xml, OUT_XML)
        with open(tmp_xml, "rb") as f_in, open(OUT_GZ, "wb") as raw, gzip.GzipFile(
            filename="", mode="wb", fileobj=raw, mtime=0
        ) as f_out:
            shutil.copyfileobj(f_in, f_out)

    print(
        f"Wrote {OUT_XML.name} ({OUT_XML.stat().st_size / 1000:.0f} KB) and "
        f"{OUT_GZ.name} ({OUT_GZ.stat().st_size / 1000:.0f} KB), "
        f"{len(seen_channels)} channels."
    )


if __name__ == "__main__":
    main()
