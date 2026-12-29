# Git Changelog AI

Turns git history into release notes people can read, without losing a single commit.

Runs on your own computer with a free local model. No API key, no paid service.

## Set up

Install [Ollama](https://ollama.com) and Python 3.11 or newer, then:

```
ollama create local-ai -f Modelfile
pip install -r requirements.txt
```

If your computer is slow, set the environment variable `OLLAMA_TIMEOUT` to the number of seconds to wait
for a reply. Without it, that is 300.

## Use it

```
python changelog.py v1.0 v1.1
python changelog.py v1.1          # up to now
python changelog.py v1.0 v1.1 --save CHANGELOG.md
python changelog.py v1.0 --only app     # only commits that changed the app folder
python changelog.py v1.0 --links  # every entry links to its commit
python changelog.py v1.0 --thanks       # names everyone who took part
python changelog.py v1.0 --users        # leaves out tests, tidying and other internal work
python changelog.py v1.0 --scopes       # "fix(login): stop crash" becomes "login: Stop crash"
python changelog.py latest         # everything since the newest tag
python changelog.py latest --next  # which version number should come next, no model needed
python changelog.py v1.0 --no-ai   # sorts by "feat:" and "fix:" only, no model needed
```

## How it works

1. Commits are read from git between two points.
2. Commits written as `feat:` or `fix:` are sorted by code, with no AI needed.
3. The model sorts and rewrites only the unclear ones.
4. Code checks that every commit is included. If the model skips one, its original text is used.

## Limits

- It knows only what the commit message says. "Fixed stuff" cannot become a useful note.
- Read it before publishing, especially anything under breaking changes.
- The automated tests (`pytest`) use a stand-in for the model. Answer quality with a real model
  has not been measured.
