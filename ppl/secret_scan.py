"""The secret scan, `ppl secret-scan`: looks for secrets in what a push of the run publishes.

A push publishes every commit, so a key one commit adds and a later one removes is out all the
same. Key formats are looked for in each commit of the run: its message, the names of its files
and the lines it adds. The words password, secret and token are looked for in the lines the
change adds as a whole. No value found is ever printed, since a gate keeps this output in a log.
"""
import re

from . import gitfacts
from .trail import TOKEN_PATTERNS

_FORMATS = tuple(re.compile(pattern) for pattern in TOKEN_PATTERNS)
_WORDS = re.compile(r"password|secret|token", re.IGNORECASE)


def _formats(text):
    # without its NUL bytes a UTF-16 text reads as plain characters
    text = text.replace("\0", "")
    return ["matches %s" % pattern.pattern for pattern in _FORMATS if pattern.search(text)]


def scan(repo, base, head):
    """(number of commits, problems) for the commits `head` has and `base` does not, both commit
    ids. Whatever git cannot answer raises, so an empty list always means a finished scan
    [R-SECRET-SCAN-EVERY-COMMIT]."""
    commits = gitfacts.commits_between(repo, base, head)
    problems = []
    for commit in commits:
        where = "commit %s" % commit[:12]
        problems += ["%s, message: %s" % (where, found)
                     for found in _formats(gitfacts.commit_text(repo, commit))]
        for path, number, text in gitfacts.lines_added_by(repo, commit):
            problems += ["%s, %s:%d: %s" % (where, path, number, found)
                         for found in _formats(text) + _formats(path)]
    for path, number, text in gitfacts.lines_added_by(repo, base, head):
        word = _WORDS.search(text.replace("\0", ""))
        if word:
            problems.append("%s:%d: the word %s" % (path, number, word.group().lower()))
    # a merge is compared with each of its parents, so it can name a line twice
    return len(commits), list(dict.fromkeys(problems))
