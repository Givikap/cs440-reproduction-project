"""Save a browser's YouTube cookies to cookies.txt for yt-dlp."""

import argparse
import os
from http.cookiejar import MozillaCookieJar

from yt_dlp.cookies import SUPPORTED_BROWSERS, extract_cookies_from_browser

from scripts.util.media import COOKIES


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--browser", default="safari", choices=sorted(SUPPORTED_BROWSERS)
    )

    browser = parser.parse_args().browser
    jar = MozillaCookieJar(COOKIES)

    for cookie in extract_cookies_from_browser(browser):
        if cookie.domain.endswith("youtube.com"):
            jar.set_cookie(cookie)

    # Keep session cookies, which save() drops by default
    jar.save(ignore_discard=True, ignore_expires=True)

    print(f"Saved {len(jar)} YouTube cookies to {os.path.relpath(COOKIES)}")


if __name__ == "__main__":
    main()
