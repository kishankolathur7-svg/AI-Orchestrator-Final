# Push the consolidated AI Orchestrator source to GitHub

This ZIP contains one complete source tree, not another Git clone. It excludes
private settings, API credentials, working databases, personal model weights,
and Git metadata. Keep the old installation privately backed up.

## Fresh GitHub clone (recommended)

1. Create an empty or README-initialized repository on your GitHub account.
2. Extract this ZIP into Downloads, outside any existing Git repository.
3. In PowerShell, clone the remote into a **separate** sibling directory:

```powershell
cd "$HOME\Downloads"
git clone https://github.com/kishankolathur7-svg/AI-Orchestrator.git AI-Orchestrator-repo
```

4. Copy all files and folders (including hidden files such as .gitignore and
   .github) from the extracted AI-Orchestrator-Final folder into
   AI-Orchestrator-repo. Preserve the clone's hidden .git directory.
   Do not copy your existing .env, data, models, or another clone.
5. In PowerShell:

```powershell
cd "$HOME\Downloads\AI-Orchestrator-repo"
git status
git add .
git status
git diff --cached --name-only
```

   Review the staged filenames and contents for sensitive data before committing.
   In particular, .env.example may be committed; .env must stay private.

```powershell
git commit -m "Consolidated AI Orchestrator release"
git branch -M main
git push -u origin main
```

If push is rejected, do not force-push; inspect the exact error first. A
nonempty repository containing a different project should be reviewed before
replacing any files. Creating and pushing the repository is separate from
running the app. Configure keys only in a private .env file after the commit.

## Run in Windows

Open the project folder in VS Code. Run `python app.py` (Python 3.10+), or
double-click `Start-Nexus.cmd`. The app opens at http://127.0.0.1:8765.
Use Setup-API-Keys.cmd for optional LLM providers. See QUICKSTART.md and
INSTALL-INFERENCE-RELIABILITY.md. The base app requires no pip install.
Keep the server local; it is not designed for public hosting.
