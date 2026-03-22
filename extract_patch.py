#!/usr/bin/env python3
#
# extract_patch.py
# parses a patch file (unified diff) and spits out re2 regex
# signatures for the removed (vulnerable) code.
#
# usage: python extract_patch.py <file_or_url> [--loose] [--json]

import argparse, json, os, re, sys
import urllib.request, urllib.error


def get_patch(src):
    """read patch from file or download from url"""
    if src.startswith('http'):
        try:
            r = urllib.request.urlopen(
                urllib.request.Request(src, headers={'User-Agent': 'Mozilla/5.0'}),
                timeout=30
            )
            return r.read().decode('utf-8', errors='replace')
        except Exception as e:
            print(f"couldn't download: {e}", file=sys.stderr)
            return None
    else:
        if not os.path.exists(src):
            print(f"file not found: {src}", file=sys.stderr)
            return None
        return open(src, encoding='utf-8', errors='replace').read()


def extract_hunks(patch_text):
    """
    go through the diff and pull out each hunk.
    we care about the removed lines (- prefix) since those
    are the vulnerable code we want to search for.
    """
    hunks = []
    affected_files = []
    current_file = None
    hunk = None

    for line in patch_text.splitlines():
        # file header
        if line.startswith('+++ b/'):
            current_file = line[6:]
            if current_file not in affected_files:
                affected_files.append(current_file)
        elif line.startswith('+++ ') and not line.startswith('+++\t'):
            f = line[4:].strip()
            if f and f != '/dev/null':
                current_file = f
                if current_file not in affected_files:
                    affected_files.append(current_file)

        # new hunk starts
        elif line.startswith('@@ '):
            if hunk and hunk['removed']:
                hunks.append(hunk)
            hunk = {'file': current_file, 'removed': [], 'added': []}

        # actual diff content
        elif hunk is not None:
            if line.startswith('-') and not line.startswith('---'):
                hunk['removed'].append(line[1:])
            elif line.startswith('+') and not line.startswith('+++'):
                hunk['added'].append(line[1:])

    # last hunk
    if hunk and hunk['removed']:
        hunks.append(hunk)

    return affected_files, hunks


def to_regex(code_lines, loose=False):
    """
    take lines of C code and make a re2 regex out of them.
    
    basic idea:
    - escape special chars so we match literally
    - replace whitespace runs with \\s+ so indentation doesn't matter
    - if loose mode: also replace numbers with \\d+
    """
    # throw away blank lines
    lines = [l for l in code_lines if l.strip()]
    if not lines:
        return ''

    text = '\n'.join(lines)

    # escape regex metacharacters
    text = re.escape(text)

    # normalize any whitespace (including escaped spaces from re.escape)
    text = re.sub(r'(?:\\[ \t]|\s)+', r'\\s+', text)

    # in loose mode, swap out hardcoded numbers
    if loose:
        text = re.sub(r'(?<!\\)\d+', r'\\d+', text)

    return text


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='extract patch + generate regex')
    parser.add_argument('source', help='patch file path or URL')
    parser.add_argument('--loose', action='store_true',
                        help='generalize numbers in the regex')
    parser.add_argument('--json', action='store_true',
                        help='output as json')
    args = parser.parse_args()

    patch = get_patch(args.source)
    if patch is None:
        sys.exit(1)

    files, hunks = extract_hunks(patch)

    results = []
    for i, h in enumerate(hunks):
        sig = to_regex(h['removed'], loose=args.loose)
        if sig:
            results.append({
                'hunk': i + 1,
                'file': h['file'],
                'removed_count': len(h['removed']),
                'added_count': len(h['added']),
                'regex': sig,
            })

    if args.json:
        print(json.dumps({
            'source': args.source,
            'files': files,
            'signatures': results,
        }, indent=2))
    else:
        print(f"patch: {args.source}")
        print(f"files: {', '.join(files)}")
        print(f"hunks: {len(hunks)}")
        print(f"loose: {args.loose}")
        print()
        for r in results:
            print(f"  hunk {r['hunk']} [{r['file']}]")
            print(f"    -{r['removed_count']}/+{r['added_count']} lines")
            print(f"    regex: {r['regex']}")
            print()
        print(f"total: {len(results)} signature(s)")
