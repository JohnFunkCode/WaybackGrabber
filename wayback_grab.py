#!/usr/bin/env python3
import argparse
import os
import re
import shutil
import subprocess
import sys
from textwrap import indent

import requests

CDX_BASE = "https://web.archive.org/cdx/search/cdx"
WAYBACK_PREFIX_FMT = "https://web.archive.org/web/{ts}id_/"

SESSION = requests.Session()
SESSION.headers.update({
    # Avoid gzip to make debugging easier; also helps on some proxies
    "Accept-Encoding": "identity",
    "User-Agent": "WaybackGrab/1.0 (+debuggable)"
})

def cdx_query(url_pattern: str, match_type: str, fields="original",
              collapse="original", extra_filters=None, note=""):
    """
    Return a set of originals from CDX.
    """
    params = {
        "url": url_pattern,
        "matchType": match_type,
        "fl": fields,
        "collapse": collapse,
        "output": "txt",
        "gzip": "false",
    }
    if extra_filters:
        for f in extra_filters:
            params.setdefault("filter", []).append(f)

    try:
        r = SESSION.get(CDX_BASE, params=params, timeout=30)
        r.raise_for_status()
    except Exception as e:
        print(f"[CDX ERROR] {url_pattern} ({note}): {e}", file=sys.stderr)
        return set()

    lines = [ln.strip() for ln in r.text.splitlines() if ln.strip()]
    # Keep only http(s) originals (skip data:, mailto:, etc)
    out = {ln for ln in lines if ln.startswith("http://") or ln.startswith("https://")}
    return out


def build_originals(domain: str):
    """
    Run several CDX passes to gather originals broadly.
    """
    originals = set()
    passes = [
        (f"http://{domain}", "prefix", "Pass A: http"),
        (f"https://{domain}", "prefix", "Pass A: https"),
        (f"http://www.{domain}", "prefix", "Pass A: http www"),
        (f"https://www.{domain}", "prefix", "Pass A: https www"),
        (f"*.{domain}/*", "domain", "Pass A: subdomains"),
    ]
    for urlpat, mtype, note in passes:
        found = cdx_query(urlpat, mtype, note=note)
        print(f"[{note}] {urlpat} -> {len(found)}")
        originals |= found

    # If very few, try a stricter “HTML 200” pass collapsed by digest (unique pages)
    if len(originals) < 3:
        print("[Info] Few originals; trying HTML 200, collapse=digest …")
        html_passes = [
            (f"{domain}/*", "prefix"),
            (f"www.{domain}/*", "prefix"),
            (f"*.{domain}/*", "domain"),
        ]
        for urlpat, mtype in html_passes:
            found = cdx_query(
                urlpat,
                mtype,
                fields="original",
                collapse="digest",
                extra_filters=["mimetype:text/html", "statuscode:200"],
                note="Pass B: HTML200"
            )
            print(f"[Pass B: HTML200] {urlpat} -> {len(found)}")
            originals |= found

    return originals


def filter_page_like(urls):
    """
    Keep things that look like HTML pages (or directory pages).
    """
    pat = re.compile(r"\.s?html?$|/$|\.asp$|\.php$|\.cgi$", re.IGNORECASE)
    return {u for u in urls if pat.search(u)}


def write_lines(path, lines):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for ln in sorted(lines):
            f.write(ln + "\n")


def preview(path, n=20, title="Sample"):
    print(f"[{title}] {path}")
    if not os.path.exists(path):
        print("  (file missing)")
        return
    with open(path, "r", encoding="utf-8") as f:
        lines = [ln.rstrip("\n") for ln in f]
    print(indent("\n".join(lines[:n]), "    "))
    if len(lines) > n:
        print(f"    ... ({len(lines)-n} more)")


def has_wget():
    return shutil.which("wget") is not None


# python
def run_wget(input_file, outdir, parallel, user_agent):
    base_opts = [
        "wget",
        f"--directory-prefix={outdir}",
        "--page-requisites",
        "--convert-links",
        "--adjust-extension",
        "--no-parent",
        "-e", "robots=off",
        "--domains=web.archive.org,staticweb.archive.org",
        # be polite and resilient
        "--wait=1",
        "--random-wait",
        "--tries=8",
        "--timeout=30",
        "--waitretry=5",
        "--retry-connrefused",
        "-U", user_agent,
    ]

    if parallel > 1:
        # One URL per invocation, N-way parallel via xargs; pass URL as arg (no stdin).
        cmd = ["xargs", "-n", "1", "-P", str(parallel)] + base_opts
        print(f"[wget] parallel x{parallel}: {' '.join(cmd)}")
        with open(input_file, "rb") as f:
            p = subprocess.run(cmd, stdin=f)
            return p.returncode
    else:
        # Single wget reading all URLs from file (allows connection reuse)
        cmd = base_opts + [f"--input-file={input_file}"]
        print(f"[wget] serial: {' '.join(cmd)}")
        return subprocess.call(cmd)


def main():
    ap = argparse.ArgumentParser(
        description="Enumerate and fetch archived pages from Wayback for a domain (debuggable).")
    ap.add_argument("--domain", required=True, help="e.g., 384thbg.iwarp.com")
    ap.add_argument("--timestamp", default="20100407082623",
                    help="YYYYMMDDhhmmss to bias 'closest capture' (default: 20071010125923)")
    ap.add_argument("--out", default=None, help="Output folder (default: mirror_<domain>_<timestamp>)")
    ap.add_argument("--include-all", action="store_true",
                    help="Do NOT filter to page-like URLs; include every original.")
    ap.add_argument("--no-wget", action="store_true", help="Do not call wget; only build URL lists.")
    ap.add_argument("--parallel", type=int, default=1, help="Parallel wget processes (default 6; 1=serial)")
    ap.add_argument("--user-agent", default="Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                                            "AppleWebKit/537.36 (KHTML, like Gecko) "
                                            "Chrome/100.0.4896.88 Safari/537.36")
    args = ap.parse_args()

    outdir = args.out or f"mirror_{args.domain}_{args.timestamp}"
    os.makedirs(outdir, exist_ok=True)

    urls_raw_path = os.path.join(outdir, "_urls_raw.txt")
    urls_html_path = os.path.join(outdir, "_urls_html.txt")
    urls_pinned_path = os.path.join(outdir, "urls_pinned.txt")

    print(f"[*] Domain: {args.domain}")
    print(f"[*] Target timestamp (look): {args.timestamp}")
    print(f"[*] Output dir: {outdir}")

    # 1) Enumerate originals
    originals = build_originals(args.domain)
    print(f"[Summary] Originals found (all passes): {len(originals)}")
    write_lines(urls_raw_path, originals)
    preview(urls_raw_path, title="First originals (raw)")

    # 2) Filter to page-like unless --include-all
    if args.include_all:
        page_like = originals
        print("[Info] --include-all set: using ALL originals (no page-like filter).")
    else:
        page_like = filter_page_like(originals)
        print(f"[Summary] Page-like subset: {len(page_like)}")
        if len(page_like) < 3:
            print("[Warn] Very few page-like URLs found. "
                  "Consider rerunning with --include-all or try a different domain variant.")
    write_lines(urls_html_path, page_like)
    preview(urls_html_path, title="First page-like originals")

    # 3) Pin each original to closest capture to timestamp using id_
    pinned = [WAYBACK_PREFIX_FMT.format(ts=args.timestamp) + u for u in sorted(page_like)]
    write_lines(urls_pinned_path, pinned)
    print(f"[Summary] Pinned URLs: {len(pinned)}")
    preview(urls_pinned_path, title="First pinned URLs")

    # 4) Optional fetch via wget
    if args.no_wget:
        print("[Info] Skipping wget (per --no-wget). Inspect URL lists above.")
        return

    if not has_wget():
        print("[Error] wget not found. Install wget or run with --no-wget to skip fetching.", file=sys.stderr)
        sys.exit(3)

    if len(pinned) == 0:
        print("[Error] No URLs to fetch. The CDX index returned nothing for this domain.",
              file=sys.stderr)
        sys.exit(4)

    rc = run_wget(urls_pinned_path, outdir, args.parallel, args.user_agent)
    if rc != 0:
        print(f"[wget] exited with code {rc}", file=sys.stderr)
    else:
        print("[*] Done. Check the output directory. "
              "If you still see just one HTML, it means CDX only found one page for this domain.\n"
              "Try: --include-all, a different --timestamp, or a different domain variant.")

if __name__ == "__main__":
    print("run with the following parameters to make a copy of the 384thbg.iwarp.com site as it existed around 2010-04-07")
    print("--domain 384thbg.iwarp.com --timestamp 20100407082623 --out mirror_384th_20071010 --include-all")
    main()