#!/usr/bin/env python3
#
# search_clones.py
# sends a regex to codesearch.debian.net and prints matches.
# you need an api key from https://codesearch.debian.net/apikeys/
#
# usage: python search_clones.py "regex" [--api-key KEY] [--save out.json]

import argparse, json, sys, time
import urllib.request, urllib.parse, urllib.error

CODESEARCH_URL = 'https://codesearch.debian.net/api/v1/search'

# stuff we don't care about (test files, docs, etc)
NOISE = ['/test/', '/tests/', '/doc/', '/docs/', '/examples/',
         'changelog', 'ChangeLog', 'README', '.md', '.txt',
         'Makefile', 'configure']


def query_api(regex, api_key=None):
    """send the regex to codesearch and return the results list"""
    url = CODESEARCH_URL + '?query=' + urllib.parse.quote(regex)
    hdrs = {'User-Agent': 'Mozilla/5.0'}
    if api_key:
        hdrs['x-dcs-apikey'] = api_key

    # try up to 3 times with backoff
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers=hdrs)
            resp = urllib.request.urlopen(req, timeout=60)
            body = resp.read().decode('utf-8')

            # the api sometimes returns a json array, sometimes
            # newline-delimited json, and sometimes {"results": [...]}
            try:
                parsed = json.loads(body)
                if isinstance(parsed, list):
                    return parsed
                if isinstance(parsed, dict):
                    return parsed.get('results', [parsed])
            except json.JSONDecodeError:
                pass

            # fallback: try reading line by line (ndjson)
            out = []
            for line in body.strip().split('\n'):
                try:
                    out.append(json.loads(line))
                except:
                    pass
            return out

        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503):
                wait = 2 ** i
                print(f"got {e.code}, waiting {wait}s...", file=sys.stderr)
                time.sleep(wait)
                continue
            print(f"http {e.code}: {e.reason}", file=sys.stderr)
            return []
        except Exception as e:
            print(f"error: {e}", file=sys.stderr)
            return []

    print("giving up", file=sys.stderr)
    return []


def drop_noise(results):
    """remove matches from test dirs and docs"""
    return [r for r in results
            if not any(n in r.get('path', '') for n in NOISE)]


if __name__ == '__main__':
    p = argparse.ArgumentParser(description='search debian for code clones')
    p.add_argument('regex')
    p.add_argument('--api-key', default=None)
    p.add_argument('--save', default=None, help='write json to file')
    p.add_argument('--raw', action='store_true', help='skip noise filter')
    args = p.parse_args()

    if not args.api_key:
        print("note: no --api-key, requests might be throttled", file=sys.stderr)

    print(f"searching: {args.regex}", file=sys.stderr)
    results = query_api(args.regex, args.api_key)

    if not results:
        print("nothing found")
        sys.exit(0)

    if not args.raw:
        n_before = len(results)
        results = drop_noise(results)
        dropped = n_before - len(results)
        if dropped:
            print(f"(dropped {dropped} noisy matches)", file=sys.stderr)

    # group results by package name
    by_pkg = {}
    for r in results:
        pkg = r.get('package', '???')
        by_pkg.setdefault(pkg, []).append(r)

    # print summary
    print(f"\nfound {len(results)} matches across {len(by_pkg)} packages:\n")
    for pkg in sorted(by_pkg):
        matches = by_pkg[pkg]
        print(f"  [{pkg}] {len(matches)} match(es)")
        for m in matches[:3]:
            p_str = m.get('path', '?')
            l_str = m.get('line', '?')
            print(f"    -> {p_str}:{l_str}")
        if len(matches) > 3:
            print(f"    -> ...{len(matches)-3} more")
    print()

    # save if asked
    if args.save:
        blob = {
            'query': args.regex,
            'total': len(results),
            'results': results,
        }
        with open(args.save, 'w') as f:
            json.dump(blob, f, indent=2)
        print(f"saved {len(results)} results to {args.save}")
