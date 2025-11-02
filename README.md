

# WaybackGrabber

A small, debuggable tool to **enumerate and fetch archived pages** for a domain from the Internet Archive’s Wayback Machine using the **CDX Server API**, and (optionally) mirror the pinned captures with `wget`.

> Based on:
> 1. Wayback Machine CDX Server API docs (GitHub): https://github.com/internetarchive/wayback/tree/master/wayback-cdx-server#filtering  
> 2. Aeripret article on extracting/filtering Wayback URLs: https://www.aeripret.com/extract-urls-wayback-archive-org/#:~:text=other%20bullet%20points.-,Extract%20and%20filter%20the%20raw%20data%20from%20the%20API,minderest.com*&output=txt

---

## What it does

`wayback_grab.py` performs four steps:
1. **Enumerate originals** via multiple CDX queries (prefix/domain passes across `http`, `https`, and `www`).  
2. **Filter** to page‑like URLs by default (e.g., `.html`, `.htm`, `/`, `.php`, `.asp`, `.cgi`). Use `--include-all` to keep everything.
3. **Pin** each original to the specified timestamp using `id_` URLs (so resources are resolved relative to that capture moment).
4. **Mirror (optional)** the pinned URLs with `wget`, including page requisites and link conversion for offline browsing.

The script writes three files into the output folder:
- `_urls_raw.txt` – all discovered originals from CDX
- `_urls_html.txt` – page‑like subset (unless `--include-all`)
- `urls_pinned.txt` – timestamp‑pinned `id_` URLs ready for `wget`

---

## Requirements
- Python 3.9+
- `requests` (installed automatically via `pip install -r requirements.txt` if you add one)
- `wget` available on your PATH (only required when _not_ using `--no-wget`)
- `xargs` for parallel download mode (POSIX environments)

---

## Usage

```bash
python3 wayback_grab.py --domain <domain> [--timestamp YYYYMMDDhhmmss] [--out <folder>] [--include-all] [--no-wget] [--parallel N] [--user-agent <ua>]
```

**Arguments**
- `--domain` (required): Target domain, e.g. `384thbg.iwarp.com`.
- `--timestamp` (optional): Capture bias in `YYYYMMDDhhmmss` used to build `id_` URLs (example: `20100407082623`).
- `--out` (optional): Output directory (default: `mirror_<domain>_<timestamp>`).
- `--include-all` (flag): Do **not** filter to page‑like URLs; keep every original.
- `--no-wget` (flag): Skip fetching; only build URL lists.
- `--parallel N` (optional): When `N>1`, download with parallel `wget` invocations via `xargs`.
- `--user-agent` (optional): User‑Agent string passed to `wget`.

**Example**
```bash
python3 wayback_grab.py \
  --domain 384thbg.iwarp.com \
  --timestamp 20100407082623 \
  --out mirror_384th_20071010 \
  --include-all
```
> Note: If you see "wget not found", install `wget` or re‑run with `--no-wget` to generate lists only.

---

## How it works (CDX quick notes)
- Queries the CDX endpoint at `https://web.archive.org/cdx/search/cdx` with `fl=original`, `collapse=original` by default for breadth.  
- When very few pages are found the script tries an HTML‑only pass collapsed by `digest` with filters like `mimetype:text/html` and `statuscode:200` to dedupe near‑identical pages.
- Pinned URLs use `https://web.archive.org/web/{timestamp}id_/…` so that requisites (CSS/JS/images) resolve against that capture.

See the linked docs/articles above for advanced filters like `statuscode:`, `mimetype:`, `filter=`, `matchType=prefix|domain`, etc.

---

## Tips & Caveats
- Wayback sometimes rewrites or redirects certain tracker/CGI resources (you may see many tiny `sitestats.gif` saves). That’s expected; you can post‑filter if desired.
- Extremely long archive‑generated filenames can hit OS limits; `wget` truncates as needed (you may see "The destination name is too long" messages in logs).
- If the page‑like filter yields too few results, re‑run with `--include-all` or try additional subdomain variants.

---

## License
MIT