@echo off
REM Scheduled daily by Windows Task Scheduler (see README).
REM Runs the pipeline, then commits and pushes that day's evidence/ folder to GitHub.
cd /d "%~dp0"
python src\run_daily.py %*

REM ---- publish evidence ----
if not exist data mkdir data
for /f %%d in ('powershell -NoProfile -Command "Get-Date -Format yyyy-MM-dd"') do set RUN_DATE=%%d
REM use the personal GitHub account's token regardless of which gh account is active
for /f %%t in ('gh auth token --user mouryarishabh-17') do set GH_TOKEN=%%t
(
  echo ==== %RUN_DATE% %TIME% ====
  git add evidence
  git diff --cached --quiet && echo nothing new to commit || git commit -m "Daily run evidence %RUN_DATE%"
  git push origin main
) >> data\publish.log 2>&1
set GH_TOKEN=
