"""FileTriage: go through a messy folder, see every file, decide, clear the clutter.

    python3 -m filetriage [FOLDER]            open in its own app window
    python3 -m filetriage --browser [FOLDER]  open in your web browser instead
"""
import argparse, os, sys

from filetriage import __version__, server


def main(argv=None):
    ap = argparse.ArgumentParser(prog="filetriage", description="Go through a messy folder: see every file, decide, clear the clutter.")
    ap.add_argument("folder", nargs="?", help="folder to open (default: Desktop, or your home folder)")
    ap.add_argument("--browser", action="store_true", help="open in your web browser instead of an app window")
    ap.add_argument("--version", action="version", version=f"FileTriage {__version__}")
    args = ap.parse_args(argv)
    if args.folder and not os.path.isdir(os.path.expanduser(args.folder)):
        ap.error(f"not a folder: {args.folder}")

    if os.environ.get("NO_BROWSER"):  # tests / headless use: serve only, print the link
        return server.run_in_browser(args.folder, open_browser=False)
    if args.browser:
        return server.run_in_browser(args.folder)
    try:
        from filetriage import window
        window.run(args.folder)
    except ImportError as e:
        print(f"App window not available ({e}); opening in your web browser instead.", file=sys.stderr)
        server.run_in_browser(args.folder)


if __name__ == "__main__":
    main()
