"""Job Hunter. The only file that is started:

python3 -X utf8 main.py           the tracker, keeps running
python3 -X utf8 main.py search    one search, then stops (for cron)
"""
import sys

if __name__ == "__main__":
    if sys.argv[1:] == ["search"]:
        from backend.search import main
    elif not sys.argv[1:]:
        from backend.tracker import main
    else:
        sys.exit(__doc__)
    main()
