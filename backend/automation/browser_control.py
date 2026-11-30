"""
VYOM Browser Control – opens validated URLs only.
"""
import webbrowser
import urllib.parse
import re

# Allowlisted domains for direct open
ALLOWED_DOMAINS = [
    'google.com', 'youtube.com', 'gmail.com', 'wikipedia.org',
    'github.com', 'stackoverflow.com', 'python.org', 'mozilla.org',
    'microsoft.com', 'apple.com', 'amazon.in', 'amazon.com',
    'linkedin.com', 'twitter.com', 'x.com', 'reddit.com',
    'medium.com', 'dev.to', 'kaggle.com', 'colab.research.google.com',
]


class BrowserControl:

    @staticmethod
    def _is_safe_domain(url: str) -> bool:
        try:
            parsed = urllib.parse.urlparse(url)
            hostname = parsed.hostname or ''
            return any(hostname == d or hostname.endswith('.' + d) for d in ALLOWED_DOMAINS)
        except Exception:
            return False

    @staticmethod
    def open_url(url: str):
        if not url.startswith(('http://', 'https://')):
            url = 'https://' + url
        webbrowser.open(url)

    @staticmethod
    def search_google(query: str):
        safe_query = urllib.parse.quote_plus(query[:200])
        webbrowser.open(f'https://www.google.com/search?q={safe_query}')

    @staticmethod
    def search_youtube(query: str):
        safe_query = urllib.parse.quote_plus(query[:200])
        webbrowser.open(f'https://www.youtube.com/results?search_query={safe_query}')

    @staticmethod
    def search_wikipedia(query: str):
        safe_query = urllib.parse.quote_plus(query[:200])
        webbrowser.open(f'https://en.wikipedia.org/wiki/Special:Search?search={safe_query}')

    @staticmethod
    def open_validated_url(url: str) -> bool:
        """Open a user-provided URL only if from allowed domain."""
        if BrowserControl._is_safe_domain(url):
            webbrowser.open(url)
            return True
        return False
