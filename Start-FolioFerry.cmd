@echo off
setlocal
cd /d "%~dp0"
if "%~1"=="" (
  py -3 -m folioferry demo
) else (
  py -3 -m folioferry desk "%~f1"
)
if errorlevel 1 pause
