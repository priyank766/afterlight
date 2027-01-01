@echo off
rem Starts Afterlight without a console window. Run setup.ps1 once before the first start.
cd /d "%~dp0"
start "" "%USERPROFILE%\.venvs\voice-agent\Scripts\pythonw.exe" -m afterlight --gpu %*
