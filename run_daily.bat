@echo off
REM Scheduled daily by Windows Task Scheduler (see README).
cd /d "%~dp0"
python src\run_daily.py %*
