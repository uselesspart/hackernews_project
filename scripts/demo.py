"""Compatibility entry point; application startup lives in the root main.py."""
from main import check_application as check_demo
from main import main

__all__ = ['check_demo', 'main']


if __name__ == '__main__':
    raise SystemExit(main())
