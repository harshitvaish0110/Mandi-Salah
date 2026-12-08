@echo off
rem Daily price pull, run by Windows Task Scheduler at 18:30 IST. Output is appended to backend\data\collector.log.
rem data.gov.in sometimes rate-limits (HTTP 429), so a failed pull is retried twice, 10 minutes apart.
rem After a good pull the price snapshot is rebuilt and pushed to main, and Render redeploys with it.
rem The push goes through a separate worktree (detached at origin/main, outside OneDrive), so the branch checked out
rem here and any uncommitted work are never touched, and only backend/data/snapshot.db.gz is committed.
rem The task runs it windowless (conhost.exe --headless cmd.exe /c ...): on 4 Dec its console window was closed mid-run
rem (exit 0xC000013A) and the day's prices never reached Render.
rem   collect_daily.cmd             pull, then publish
rem   collect_daily.cmd --publish   publish only (after a run that pulled but was cut off)
rem   collect_daily.cmd --dry-run   publish only, and push with --dry-run (a test that changes nothing remote)
setlocal EnableDelayedExpansion
cd /d "%~dp0..\backend"
set "PY=C:\Users\harsh\.venvs\mandi-salah\Scripts\python.exe"
set "LOG=data\collector.log"
set "WT=C:\Users\harsh\.mandi-salah-publish"
set "DRY="
if /i "%~1"=="--publish" goto publish
if /i "%~1"=="--dry-run" (set "DRY=--dry-run" & goto publish)
rem The rule watcher checks data\rules\msp.yaml against PIB (app\rule_watch.py): it reads the releases the file cites
rem again and scans the month's releases for MSP news. It only reports (data\rule_watch.json and this log, CHECK lines
rem first) and never stops the price pull.
echo [!date! !time!] rule watch>> "%LOG%"
"%PY%" -m app.rule_watch >> "%LOG%" 2>&1
for /l %%i in (1,1,3) do (
  echo [!date! !time!] datagov pull, try %%i>> "%LOG%"
  "%PY%" -m app.collectors.run datagov >> "%LOG%" 2>&1 && goto arrivals
  if %%i lss 3 ping -n 601 127.0.0.1 > nul
)
exit /b 1

:arrivals
"%PY%" -m app.collectors.run arrivals >> "%LOG%" 2>&1
if errorlevel 1 echo [!date! !time!] arrival pull unavailable, continuing with price snapshot>> "%LOG%"

:publish
git fetch -q origin main >> "%LOG%" 2>&1
if not exist "%WT%\.git" git worktree add -q --detach "%WT%" origin/main >> "%LOG%" 2>&1
rem two tries: if main moved while we committed, start again from the new main
for /l %%i in (1,1,2) do (
  git -C "%WT%" fetch -q origin main >> "%LOG%" 2>&1
  git -C "%WT%" reset -q --hard origin/main >> "%LOG%" 2>&1
  set "DATA_DIR=%WT%\backend\data"
  "%PY%" -m app.snapshot >> "%LOG%" 2>&1
  if errorlevel 1 (echo [!date! !time!] snapshot failed>> "%LOG%" & exit /b 1)
  set "DATA_DIR="
  git -C "%WT%" add backend/data/snapshot.db.gz
  git -C "%WT%" diff --cached --quiet && (echo [!date! !time!] snapshot unchanged>> "%LOG%" & exit /b 0)
  git -C "%WT%" commit -q -m "Price snapshot !date!" >> "%LOG%" 2>&1
  git -C "%WT%" push -q !DRY! origin HEAD:main >> "%LOG%" 2>&1 && (echo [!date! !time!] snapshot pushed to main !DRY!>> "%LOG%" & exit /b 0)
)
echo [!date! !time!] snapshot push failed>> "%LOG%"
exit /b 1
